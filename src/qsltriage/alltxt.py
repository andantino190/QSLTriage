import io
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache

MAX_COMMUNICATION_LOG_SIZE = 100 * 1024 * 1024
MAX_COMMUNICATION_WARNINGS = 100
TIMESTAMP_PREFIX_RE = re.compile(r"^(\d{6}|\d{8})_\d{6}")
WSJT_X_ROW_RE = re.compile(
    r"^(?P<timestamp>\d{6}_\d{6})\s+"
    r"(?P<frequency>\d+(?:\.\d+)?)\s+"
    r"(?P<direction>Rx|Tx)\s+(?P<mode>\S+)\s+"
    r"(?P<snr>[+-]?\d+)\s+(?P<dt>[+-]?\d+(?:\.\d+)?)\s+"
    r"(?P<audio_frequency>\d+)\s+(?P<message>.+)$"
)
JTDX_TX_ROW_RE = re.compile(
    r"^(?P<timestamp>\d{8}_\d{6})(?:\.\d+)?(?:\(\d+\))?\s+"
    r"(?:Re)?Transmitting\s+(?P<frequency>\d+(?:\.\d+)?)\s+MHz\s+\+\s*"
    r"(?P<audio_frequency>\d+)Hz\s+(?P<mode>\S+):\s*(?P<message>.+)$",
    re.IGNORECASE,
)
JTDX_RX_ROW_RE = re.compile(
    r"^(?P<timestamp>\d{8}_\d{6})(?:\.\d+)?(?:\(\d+\))?\s+"
    r"(?P<snr>[+-]?\d+)\s+(?P<dt>[+-]?\d+(?:\.\d+)?)\s+"
    r"(?P<audio_frequency>\d+)\s+~\s+(?P<message>.+)$"
)
CALL_TOKEN_RE = re.compile(r"(?<![A-Z0-9/])[A-Z0-9]+(?:/[A-Z0-9]+)*(?![A-Z0-9/])")
SUFFIX_SEGMENTS = frozenset({"P", "QRP", "M", "MM", "AM"})
AREA_SUFFIX_RE = re.compile(r"\d")


@lru_cache(maxsize=65536)
def base_call(callsign: str) -> str | None:
    """Return the callsign without trailing suffixes such as /P, /QRP or /1.

    Prefix forms such as KH6/JA1XXX and unknown suffixes return None, so
    callers keep using exact callsign comparison for them.
    """
    parts = callsign.strip().upper().split("/")
    while len(parts) > 1 and (
        parts[-1] in SUFFIX_SEGMENTS or AREA_SUFFIX_RE.fullmatch(parts[-1])
    ):
        parts.pop()
    if len(parts) != 1 or not parts[0]:
        return None
    return parts[0]


def same_station(token: str, callsign: str) -> bool:
    """True when the calls are equal or differ only by a trailing suffix."""
    token = token.strip().upper()
    callsign = callsign.strip().upper()
    if token == callsign:
        return True
    token_base = base_call(token)
    return token_base is not None and token_base == base_call(callsign)


class CommunicationLogError(Exception):
    """An invalid communication-log input that cannot be searched safely."""


@dataclass(frozen=True)
class CommunicationRecord:
    timestamp: datetime
    direction: str
    mode: str | None
    frequency_mhz: str | None
    snr: str | None
    dt: str | None
    audio_frequency_hz: str | None
    message: str
    line_number: int
    raw_line: str

    def contains_call(self, callsign: str) -> bool:
        normalized_call = callsign.strip().upper()
        return normalized_call in CALL_TOKEN_RE.findall(self.message.upper())

    def message_tokens(self) -> tuple[str, ...]:
        """Whitespace-separated message words, upper-cased, hash brackets removed."""
        return tuple(
            word.strip("<>")
            for word in self.message.upper().split()
            if word.strip("<>")
        )

    def contains_station(self, callsign: str) -> bool:
        return any(
            same_station(token, callsign)
            for token in CALL_TOKEN_RE.findall(self.message.upper())
        )


@dataclass(frozen=True)
class ParsedCommunicationLog:
    records: tuple[CommunicationRecord, ...]
    warnings: tuple[str, ...]
    first_timestamp: datetime | None = None
    last_timestamp: datetime | None = None


def _parse_timestamp(value: str) -> datetime | None:
    try:
        if len(value) == 13:
            year = 2000 + int(value[:2])
            timestamp = datetime.strptime(f"{year:04d}{value[2:]}", "%Y%m%d_%H%M%S")
        else:
            timestamp = datetime.strptime(value, "%Y%m%d_%H%M%S")
        return timestamp.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _add_warning(warnings: list[str], warning: str) -> None:
    if len(warnings) < MAX_COMMUNICATION_WARNINGS:
        warnings.append(warning)
    elif len(warnings) == MAX_COMMUNICATION_WARNINGS:
        warnings.append("Additional communication-log warnings were omitted.")


def _record_from_match(
    match: re.Match[str], line_number: int, raw_line: str, *, kind: str
) -> CommunicationRecord | None:
    timestamp = _parse_timestamp(match.group("timestamp"))
    if timestamp is None:
        return None
    if kind == "wsjt_x":
        return CommunicationRecord(
            timestamp=timestamp,
            direction="RX" if match.group("direction") == "Rx" else "TX",
            mode=match.group("mode"),
            frequency_mhz=match.group("frequency"),
            snr=match.group("snr"),
            dt=match.group("dt"),
            audio_frequency_hz=match.group("audio_frequency"),
            message=match.group("message"),
            line_number=line_number,
            raw_line=raw_line,
        )
    if kind == "jtdx_tx":
        return CommunicationRecord(
            timestamp=timestamp,
            direction="TX",
            mode=match.group("mode"),
            frequency_mhz=match.group("frequency"),
            snr=None,
            dt=None,
            audio_frequency_hz=match.group("audio_frequency"),
            message=match.group("message"),
            line_number=line_number,
            raw_line=raw_line,
        )
    return CommunicationRecord(
        timestamp=timestamp,
        direction="RX",
        mode=None,
        frequency_mhz=None,
        snr=match.group("snr"),
        dt=match.group("dt"),
        audio_frequency_hz=match.group("audio_frequency"),
        message=match.group("message"),
        line_number=line_number,
        raw_line=raw_line,
    )


def _is_malformed_data_row(line: str) -> bool:
    if TIMESTAMP_PREFIX_RE.match(line) is None:
        return False
    return (
        re.search(r"\b(?:Rx|Tx)\b", line) is not None
        or "Transmitting" in line
        or "~" in line
    )


def _mentions_any(
    record: CommunicationRecord,
    wanted_calls: frozenset[str],
    wanted_bases: frozenset[str],
) -> bool:
    for token in CALL_TOKEN_RE.findall(record.message.upper()):
        if token in wanted_calls or base_call(token) in wanted_bases:
            return True
    return False


def parse_communication_log(
    data: bytes, callsigns: frozenset[str] | None = None
) -> ParsedCommunicationLog:
    """Parse rows, keeping those that mention one of ``callsigns``.

    A row is kept when one of its call tokens equals a wanted call or shares
    its base call (suffix differences are kept so they can be reported).
    The first/last timestamps cover every parsed row, not only kept ones.
    """
    if len(data) > MAX_COMMUNICATION_LOG_SIZE:
        raise CommunicationLogError(
            "Communication log exceeds the supported size limit."
        )

    warnings: list[str] = []
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("utf-8", errors="replace")
        _add_warning(
            warnings,
            "Communication log contains invalid UTF-8 bytes; replacement characters were used.",
        )
    wanted_calls = frozenset(call.strip().upper() for call in callsigns or ())
    wanted_bases = frozenset(
        base for base in (base_call(call) for call in wanted_calls) if base
    )
    records: list[CommunicationRecord] = []
    first_timestamp: datetime | None = None
    last_timestamp: datetime | None = None
    for line_number, raw_line in enumerate(io.StringIO(text), start=1):
        raw_line = raw_line.rstrip("\r\n")
        line = raw_line.strip()
        if not line:
            continue

        parsed: CommunicationRecord | None = None
        for pattern, kind in (
            (WSJT_X_ROW_RE, "wsjt_x"),
            (JTDX_TX_ROW_RE, "jtdx_tx"),
            (JTDX_RX_ROW_RE, "jtdx_rx"),
        ):
            match = pattern.fullmatch(line)
            if match is not None:
                parsed = _record_from_match(match, line_number, raw_line, kind=kind)
                break

        if parsed is None:
            if _is_malformed_data_row(line):
                _add_warning(
                    warnings,
                    f"Communication log line {line_number} could not be parsed.",
                )
            continue

        if first_timestamp is None or parsed.timestamp < first_timestamp:
            first_timestamp = parsed.timestamp
        if last_timestamp is None or parsed.timestamp > last_timestamp:
            last_timestamp = parsed.timestamp
        if callsigns is None or _mentions_any(parsed, wanted_calls, wanted_bases):
            records.append(parsed)

    return ParsedCommunicationLog(
        tuple(records), tuple(warnings), first_timestamp, last_timestamp
    )
