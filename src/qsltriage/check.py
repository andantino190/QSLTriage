import base64
import hashlib
import json
import os
import re
import shlex
import stat
import subprocess
from bisect import bisect_left, bisect_right
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from qsltriage.alltxt import (
    CALL_TOKEN_RE,
    MAX_COMMUNICATION_LOG_SIZE,
    CommunicationLogError,
    CommunicationRecord,
    parse_communication_log,
    same_station,
)

MAX_ADIF_SIZE = 100 * 1024 * 1024
MAX_FIELD_LENGTH_DIGITS = 10
MAX_WARNINGS = 100
MAX_COMMUNICATION_EVIDENCE = 40
ADIF_NOT_FOUND = "ADIF_MATCH_NOT_FOUND"
RR73_WORDS = frozenset({"RR73", "RRR"})
DEFAULT_ACTIONS = {"ACCEPT": "CONFIRM", "REJECT": "REJECT", "HOLD": "REVIEW_LATER"}
SCHEMA_VERSION = 2
# Reply texts for SWL reports. Edit these to change the wording.
SWL_MESSAGE_QSO = "TNX for your SWL report. Confirmed QSO with {call}. 73"
SWL_MESSAGE_CQ = "TNX for your SWL report. Confirmed, I was calling CQ. 73"
END_OF_HEADER_RE = re.compile(rb"<EOH\s*>", re.IGNORECASE)
END_OF_RECORD_RE = re.compile(rb"<EOR\s*>", re.IGNORECASE)
FIELD_SPEC_RE = re.compile(rb"^([A-Za-z][A-Za-z0-9_]*)\s*:\s*([0-9]+)(?::[^>]*)?$")
RECEIVED_CALL_RE = re.compile(rb"Received eQSLs for[ \t]+([^\r\n]*)", re.IGNORECASE)
HOST_RE = re.compile(r"[A-Za-z0-9._-]+")
COMMUNICATION_FILENAME_RE = re.compile(r"(?:\d{6}_ALL\.TXT|\d{4}-\d{2}-ALL\.TXT)\Z")
INBOX_FIELDS = (
    "CALL",
    "STATION_CALLSIGN",
    "QSO_DATE",
    "TIME_ON",
    "BAND",
    "MODE",
    "SUBMODE",
    "QSLMSG",
    "QSLMSG_INTL",
    "APP_EQSL_SWL",
)
REMOTE_LIST_SCRIPT = """
import json, os, re, stat, sys
p = sys.argv[1]
s = os.lstat(p)
def kind(name):
    if name == 'wsjtx_log.adi':
        return 'ADIF'
    if name == 'ALL.TXT' or re.fullmatch(r'\\d{6}_ALL\\.TXT|\\d{4}-\\d{2}-ALL\\.TXT', name):
        return 'COMMUNICATION_LOG'
    return None
entries = []
if stat.S_ISLNK(s.st_mode):
    if os.path.basename(p) == 'wsjtx_log.adi':
        entries.append({'kind': 'SYMLINK', 'path': p})
        print(json.dumps(entries))
        raise SystemExit(0)
    raise SystemExit(2)
if stat.S_ISREG(s.st_mode):
    if os.path.basename(p) != 'wsjtx_log.adi':
        raise SystemExit(2)
    entries.append({'kind': 'ADIF', 'path': p})
elif stat.S_ISDIR(s.st_mode):
    for entry in sorted(os.scandir(p), key=lambda item: item.name):
        entry_kind = kind(entry.name)
        if entry_kind is None:
            continue
        if entry.is_symlink():
            entries.append({'kind': 'SYMLINK', 'path': entry.path})
        elif entry.is_file(follow_symlinks=False):
            entries.append({'kind': entry_kind, 'path': entry.path})
else:
    raise SystemExit(2)
print(json.dumps(entries))
"""
REMOTE_READ_SCRIPT = """
import os, stat, sys
p = sys.argv[1]
s = os.lstat(p)
if not stat.S_ISREG(s.st_mode):
    raise SystemExit(2)
fd = os.open(p, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
try:
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        raise SystemExit(2)
    with os.fdopen(fd, 'rb', closefd=False) as source:
        data = source.read(int(sys.argv[2]) + 1)
    if len(data) > int(sys.argv[2]):
        raise SystemExit(3)
    sys.stdout.buffer.write(data)
finally:
    os.close(fd)
"""


class CheckError(Exception):
    """An expected check or input validation failure safe to display to a user."""


@dataclass(frozen=True)
class AdifRecord:
    number: int
    fields: dict[str, str]
    raw: bytes


@dataclass(frozen=True)
class ParsedAdif:
    header_station_callsign: str | None
    records: tuple[AdifRecord, ...]
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class LogSource:
    path: str
    host: str | None


@dataclass(frozen=True)
class CheckResult:
    candidate_path: Path
    candidates: int
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class LogEntry:
    source_name: str
    source_location: str
    record: AdifRecord
    timestamp: datetime | None


@dataclass(frozen=True)
class CommunicationLogEntry:
    source_name: str
    source_location: str
    record: CommunicationRecord


def _add_warning(warnings: list[str], warning: str) -> None:
    if len(warnings) < MAX_WARNINGS:
        warnings.append(warning)
    elif len(warnings) == MAX_WARNINGS:
        warnings.append("Additional warnings were omitted.")


def _decode_value(name: str, raw_value: bytes, warnings: list[str], number: int) -> str:
    if name == "QSLMSG_INTL":
        try:
            return raw_value.decode("utf-8")
        except UnicodeDecodeError:
            try:
                return raw_value.decode("shift_jis")
            except UnicodeDecodeError:
                _add_warning(
                    warnings,
                    f"ADIF record {number} field {name} could not be decoded; "
                    "replacement characters were used.",
                )
                return raw_value.decode("utf-8", errors="replace")
    try:
        return raw_value.decode("utf-8")
    except UnicodeDecodeError:
        _add_warning(
            warnings,
            f"ADIF record {number} field {name} is not valid UTF-8; "
            "replacement characters were used.",
        )
        return raw_value.decode("utf-8", errors="replace")


def _recover_record(data: bytes, cursor: int) -> int:
    match = END_OF_RECORD_RE.search(data, cursor)
    return len(data) if match is None else match.end()


def parse_adif(data: bytes) -> ParsedAdif:
    if len(data) > MAX_ADIF_SIZE:
        raise CheckError("ADIF input exceeds the supported size limit.")
    header_match = END_OF_HEADER_RE.search(data)
    if header_match is None:
        raise CheckError("ADIF input does not contain an <EOH> header boundary.")

    warnings: list[str] = []
    station_callsign: str | None = None
    station_match = RECEIVED_CALL_RE.search(data[: header_match.start()])
    if station_match is not None:
        station_value = station_match.group(1).split(maxsplit=1)
        if station_value:
            station_callsign = station_value[0].decode("ascii", errors="replace")

    records: list[AdifRecord] = []
    cursor = header_match.end()
    number = 0
    while cursor < len(data):
        while cursor < len(data) and data[cursor] in b" \t\r\n\x00":
            cursor += 1
        if cursor >= len(data):
            break

        number += 1
        start = cursor
        fields: dict[str, str] = {}
        completed = False
        while cursor < len(data):
            while cursor < len(data) and data[cursor] in b" \t\r\n\x00":
                cursor += 1
            if cursor >= len(data):
                break
            if data[cursor : cursor + 1] != b"<":
                _add_warning(
                    warnings,
                    f"ADIF record {number} contains unexpected data; the record was skipped.",
                )
                cursor = _recover_record(data, cursor)
                completed = True
                break

            tag_end = data.find(b">", cursor + 1)
            if tag_end < 0:
                _add_warning(
                    warnings,
                    f"ADIF record {number} has an incomplete field tag; the record was skipped.",
                )
                cursor = len(data)
                completed = True
                break

            tag = data[cursor + 1 : tag_end].strip()
            if tag.upper() == b"EOR":
                records.append(AdifRecord(number, fields, data[start : tag_end + 1]))
                cursor = tag_end + 1
                completed = True
                break

            field_match = FIELD_SPEC_RE.fullmatch(tag)
            if field_match is None:
                _add_warning(
                    warnings,
                    f"ADIF record {number} has an invalid field specification; "
                    "the record was skipped.",
                )
                cursor = _recover_record(data, tag_end + 1)
                completed = True
                break

            length_text = field_match.group(2).lstrip(b"0") or b"0"
            if len(length_text) > MAX_FIELD_LENGTH_DIGITS:
                _add_warning(
                    warnings,
                    f"ADIF record {number} has an oversized field length; "
                    "the record was skipped.",
                )
                cursor = _recover_record(data, tag_end + 1)
                completed = True
                break

            field_name = field_match.group(1).decode("ascii").upper()
            value_start = tag_end + 1
            value_end = value_start + int(length_text)
            if value_end > len(data):
                _add_warning(
                    warnings,
                    f"ADIF record {number} has a truncated {field_name} value; "
                    "the record was skipped.",
                )
                cursor = _recover_record(data, value_start)
                completed = True
                break

            if field_name in fields:
                _add_warning(
                    warnings,
                    f"ADIF record {number} repeats field {field_name}; the last value was used.",
                )
            fields[field_name] = _decode_value(
                field_name, data[value_start:value_end], warnings, number
            )
            cursor = value_end

        if not completed:
            _add_warning(
                warnings,
                f"ADIF record {number} has no <EOR> boundary; the record was skipped.",
            )
            break

    return ParsedAdif(station_callsign, tuple(records), tuple(warnings))


def _load_config(path: Path) -> tuple[int, tuple[LogSource, ...]]:
    try:
        with path.open("r", encoding="utf-8") as source_file:
            config = yaml.safe_load(source_file)
    except OSError, UnicodeError, yaml.YAMLError:
        raise CheckError("Could not read the YAML check configuration.") from None

    if not isinstance(config, dict):
        raise CheckError("The YAML check configuration must be a mapping.")
    if set(config) - {"tolerance_minutes", "log_sources"}:
        raise CheckError("The YAML check configuration contains an unsupported key.")

    tolerance = config.get("tolerance_minutes", 10)
    if type(tolerance) is not int or not 0 <= tolerance <= 1440:
        raise CheckError("tolerance_minutes must be an integer from 0 to 1440.")

    raw_sources = config.get("log_sources")
    if not isinstance(raw_sources, list):
        raise CheckError("log_sources must be a list.")
    sources: list[LogSource] = []
    for raw_source in raw_sources:
        if not isinstance(raw_source, dict) or set(raw_source) - {"path", "host"}:
            raise CheckError("Each log_sources entry must contain only path and host.")
        source_path = raw_source.get("path")
        host = raw_source.get("host")
        if (
            not isinstance(source_path, str)
            or not source_path.strip()
            or any(character in source_path for character in "\x00\r\n")
        ):
            raise CheckError("Each log_sources path must be a non-empty string.")
        if host is not None and (
            not isinstance(host, str)
            or HOST_RE.fullmatch(host) is None
            or host.startswith("-")
        ):
            raise CheckError("Each log_sources host must be a valid SSH host alias.")
        if host is not None and not source_path.startswith("/"):
            raise CheckError("Remote log source paths must be absolute paths.")
        sources.append(LogSource(source_path, host))
    return tolerance, tuple(sources)


def _read_local_file(
    path: Path, size_limit: int = MAX_ADIF_SIZE, file_kind: str = "ADIF"
) -> bytes:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(path, flags)
        with os.fdopen(descriptor, "rb") as source_file:
            if not stat.S_ISREG(os.fstat(source_file.fileno()).st_mode):
                raise CheckError(
                    f"A configured {file_kind} source is not a regular file."
                )
            data = source_file.read(size_limit + 1)
    except CheckError:
        raise
    except OSError:
        raise CheckError(f"Could not read a configured {file_kind} source.") from None
    if len(data) > size_limit:
        raise CheckError(
            f"A configured {file_kind} source exceeds the supported size limit."
        )
    return data


def _remote_command(
    host: str, script: str, path: str, *arguments: str
) -> subprocess.CompletedProcess:
    remote_command = " ".join(
        [
            "python3 -c",
            shlex.quote(script),
            shlex.quote(path),
            *(shlex.quote(argument) for argument in arguments),
        ]
    )
    try:
        return subprocess.run(
            ["ssh", "-T", host, remote_command],
            capture_output=True,
            check=False,
            timeout=120,
        )
    except OSError, subprocess.TimeoutExpired:
        raise CheckError(
            "Could not read a configured remote log source over SSH."
        ) from None


def _source_kind(name: str) -> str | None:
    if name == "wsjtx_log.adi":
        return "ADIF"
    if name == "ALL.TXT" or COMMUNICATION_FILENAME_RE.fullmatch(name):
        return "COMMUNICATION_LOG"
    return None


def _remote_source_files(
    source: LogSource, warnings: list[str]
) -> tuple[tuple[str, str, str, bytes], ...]:
    assert source.host is not None
    result = _remote_command(source.host, REMOTE_LIST_SCRIPT, source.path)
    if result.returncode != 0:
        raise CheckError("Could not inspect a configured remote log source over SSH.")
    try:
        entries = json.loads(result.stdout.decode("utf-8"))
    except UnicodeDecodeError, json.JSONDecodeError:
        raise CheckError(
            "The remote log source returned an invalid file list."
        ) from None

    if not isinstance(entries, list):
        raise CheckError("The remote log source returned an invalid file list.")
    files: list[tuple[str, str, str, bytes]] = []
    excluded_symlinks: set[str] = set()
    for entry in entries:
        if (
            not isinstance(entry, dict)
            or set(entry) != {"kind", "path"}
            or not isinstance(entry["kind"], str)
            or not isinstance(entry["path"], str)
        ):
            raise CheckError("The remote log source returned an invalid file list.")
        kind = entry["kind"]
        path = entry["path"]
        if kind == "SYMLINK":
            expected_kind = _source_kind(Path(path).name)
            if expected_kind is None:
                raise CheckError("The remote log source returned an invalid file list.")
            _add_warning(
                warnings,
                f"Excluded a symbolic link {Path(path).name} source at {source.host}:{path}.",
            )
            excluded_symlinks.add(expected_kind)
            continue

        expected_kind = _source_kind(Path(path).name)
        if kind not in {"ADIF", "COMMUNICATION_LOG"} or kind != expected_kind:
            raise CheckError("The remote log source returned an invalid file list.")
        size_limit = MAX_ADIF_SIZE if kind == "ADIF" else MAX_COMMUNICATION_LOG_SIZE
        source_location = f"{source.host}:{path}"
        data = _read_remote_file(source.host, path, size_limit, kind)
        files.append((kind, Path(path).name, source_location, data))

    regular_kinds = {file[0] for file in files}
    if "ADIF" not in regular_kinds and "ADIF" not in excluded_symlinks:
        _add_warning(
            warnings,
            f"No regular wsjtx_log.adi file was found in remote source {source.host}:{source.path}.",
        )
    if (
        "COMMUNICATION_LOG" not in regular_kinds
        and "COMMUNICATION_LOG" not in excluded_symlinks
    ):
        _add_warning(
            warnings,
            f"No regular ALL.TXT communication log was found in remote source "
            f"{source.host}:{source.path}.",
        )
    return tuple(files)


def _read_remote_file(
    host: str, path: str, size_limit: int = MAX_ADIF_SIZE, file_kind: str = "ADIF"
) -> bytes:
    result = _remote_command(host, REMOTE_READ_SCRIPT, path, str(size_limit))
    if result.returncode == 3:
        raise CheckError(
            f"A configured remote {file_kind} source exceeds the supported size limit."
        )
    if result.returncode != 0:
        raise CheckError(
            f"Could not read a configured remote {file_kind} source over SSH."
        )
    if len(result.stdout) > size_limit:
        raise CheckError(
            f"A configured remote {file_kind} source exceeds the supported size limit."
        )
    return result.stdout


def _local_source_files(
    source: LogSource, warnings: list[str]
) -> tuple[tuple[str, str, str, bytes], ...]:
    path = Path(source.path).expanduser()
    try:
        metadata = path.lstat()
    except OSError:
        raise CheckError(
            "A configured local log source could not be inspected."
        ) from None
    if stat.S_ISLNK(metadata.st_mode):
        if path.name == "wsjtx_log.adi":
            _add_warning(
                warnings,
                f"Excluded a symbolic link wsjtx_log.adi source at {path}.",
            )
            return ()
        raise CheckError(
            "A configured local log directory must not be a symbolic link."
        )
    if stat.S_ISREG(metadata.st_mode):
        if path.name != "wsjtx_log.adi":
            raise CheckError("A configured ADIF file must be named wsjtx_log.adi.")
        return (("ADIF", path.name, str(path), _read_local_file(path)),)
    if not stat.S_ISDIR(metadata.st_mode):
        raise CheckError("A configured local log source is not a file or directory.")

    try:
        entries = sorted(path.iterdir(), key=lambda entry: entry.name)
    except OSError:
        raise CheckError(
            "Could not inspect a configured local log directory."
        ) from None
    results: list[tuple[str, str, str, bytes]] = []
    excluded_symlinks: set[str] = set()
    for entry in entries:
        kind = _source_kind(entry.name)
        if kind is None:
            continue
        try:
            entry_metadata = entry.lstat()
        except OSError:
            raise CheckError(f"Could not inspect a configured {kind} source.") from None
        if stat.S_ISLNK(entry_metadata.st_mode):
            _add_warning(
                warnings,
                f"Excluded a symbolic link {entry.name} source at {entry}.",
            )
            excluded_symlinks.add(kind)
        elif stat.S_ISREG(entry_metadata.st_mode):
            size_limit = MAX_ADIF_SIZE if kind == "ADIF" else MAX_COMMUNICATION_LOG_SIZE
            results.append(
                (
                    kind,
                    entry.name,
                    str(entry),
                    _read_local_file(entry, size_limit, kind),
                )
            )
    regular_kinds = {file[0] for file in results}
    if "ADIF" not in regular_kinds and "ADIF" not in excluded_symlinks:
        _add_warning(
            warnings,
            f"No regular wsjtx_log.adi file was found in local source {path}.",
        )
    if (
        "COMMUNICATION_LOG" not in regular_kinds
        and "COMMUNICATION_LOG" not in excluded_symlinks
    ):
        _add_warning(
            warnings,
            f"No regular ALL.TXT communication log was found in local source {path}.",
        )
    return tuple(results)


def _source_files(
    source: LogSource, warnings: list[str]
) -> tuple[tuple[str, str, str, bytes], ...]:
    if source.host is not None:
        return _remote_source_files(source, warnings)
    return _local_source_files(source, warnings)


def _parse_timestamp(fields: dict[str, str]) -> datetime | None:
    date_value = fields.get("QSO_DATE", "").strip()
    time_value = fields.get("TIME_ON", "").strip()
    if re.fullmatch(r"\d{8}", date_value) is None:
        return None
    if re.fullmatch(r"\d{4}(?:\d{2})?", time_value) is None:
        return None
    time_format = "%H%M%S" if len(time_value) == 6 else "%H%M"
    try:
        parsed_date = datetime.strptime(date_value, "%Y%m%d").date()
        parsed_time = datetime.strptime(time_value, time_format).time()
    except ValueError:
        return None
    return datetime.combine(parsed_date, parsed_time, tzinfo=timezone.utc)


def _normalized(fields: dict[str, str], name: str) -> str:
    return fields.get(name, "").strip().upper()


def _effective_mode(fields: dict[str, str]) -> str:
    return _normalized(fields, "SUBMODE") or _normalized(fields, "MODE")


def _inbox_fields(record: AdifRecord, header_station: str | None) -> dict[str, str]:
    fields = {name: record.fields.get(name, "") for name in INBOX_FIELDS}
    if not fields["STATION_CALLSIGN"]:
        fields["STATION_CALLSIGN"] = header_station or ""
    return fields


def _evidence(entry: LogEntry) -> dict[str, object]:
    return {
        "type": "ADIF",
        "file": entry.source_name,
        "location": entry.source_location,
        "record_number": entry.record.number,
        "fields": {
            name: entry.record.fields.get(name, "")
            for name in (
                "CALL",
                "STATION_CALLSIGN",
                "QSO_DATE",
                "TIME_ON",
                "BAND",
                "MODE",
                "SUBMODE",
            )
        },
    }


def _communication_evidence(
    entry: CommunicationLogEntry, *, exchange: bool, rr73: bool
) -> dict[str, object]:
    record = entry.record
    return {
        "type": "COMMUNICATION_LOG",
        "exchange": exchange,
        "rr73": rr73,
        "file": entry.source_name,
        "location": entry.source_location,
        "line_number": record.line_number,
        "timestamp": record.timestamp.isoformat().replace("+00:00", "Z"),
        "direction": record.direction,
        "mode": record.mode,
        "frequency_mhz": record.frequency_mhz,
        "snr": record.snr,
        "dt": record.dt,
        "audio_frequency_hz": record.audio_frequency_hz,
        "message": record.message,
        "raw_line": record.raw_line,
    }


@dataclass
class Decision:
    classification: str
    reason_code: str
    reason: str
    evidence: list[dict[str, object]]
    matched_entry: LogEntry | None = None
    proposed_action: str | None = None
    notes: tuple[str, ...] = ()
    swl_message: str | None = None


@dataclass(frozen=True)
class CommunicationIndex:
    """Communication-log rows sorted by time for fast window lookups."""

    entries: tuple[CommunicationLogEntry, ...]
    timestamps: tuple[datetime, ...]

    @classmethod
    def build(cls, entries: list[CommunicationLogEntry]) -> "CommunicationIndex":
        ordered = sorted(entries, key=lambda entry: entry.record.timestamp)
        return cls(tuple(ordered), tuple(e.record.timestamp for e in ordered))

    def around(
        self, moment: datetime, tolerance: timedelta
    ) -> tuple[CommunicationLogEntry, ...]:
        low = bisect_left(self.timestamps, moment - tolerance)
        high = bisect_right(self.timestamps, moment + tolerance)
        return self.entries[low:high]


def _hold(code: str, reason: str, evidence: list[dict[str, object]]) -> Decision:
    return Decision("HOLD", code, reason, evidence)


def _station_matches(entry: LogEntry, call: str) -> bool:
    return same_station(_normalized(entry.record.fields, "CALL"), call)


def _unique_entries(entries: list[LogEntry]) -> list[LogEntry]:
    """Drop copies of the same ADIF record found in another log location.

    The same record legitimately exists in several wsjtx_log.adi copies.
    Repeated records inside one file are kept, so they stay ambiguous.
    """
    first_location: dict[bytes, str] = {}
    unique: list[LogEntry] = []
    for entry in entries:
        location = first_location.setdefault(entry.record.raw, entry.source_location)
        if location == entry.source_location:
            unique.append(entry)
    return unique


def _classify(
    inbox: dict[str, str],
    inbox_time: datetime | None,
    logs: tuple[LogEntry, ...],
    tolerance: timedelta,
    logs_available: bool,
) -> Decision:
    evidence: list[dict[str, object]] = []
    if _normalized(inbox, "APP_EQSL_SWL") == "Y":
        return _hold(
            "SWL_REVIEW_REQUIRED", "SWL matching is not implemented yet.", evidence
        )
    if inbox.get("APP_EQSL_SWL", "").strip().upper() not in {"", "N", "Y"}:
        return _hold("UNKNOWN_SWL_FLAG", "The SWL flag is not recognized.", evidence)

    required = ("CALL", "STATION_CALLSIGN", "BAND")
    missing = [name for name in required if not _normalized(inbox, name)]
    if not _effective_mode(inbox):
        missing.append("MODE")
    if inbox_time is None:
        missing.extend(
            name for name in ("QSO_DATE", "TIME_ON") if not inbox.get(name, "")
        )
        if not missing:
            return _hold(
                "INVALID_INBOX_DATETIME", "The Inbox date/time is invalid.", evidence
            )
    if missing:
        return _hold(
            "INBOX_FIELDS_MISSING", "Required Inbox fields are missing.", evidence
        )

    if not logs_available:
        return _hold(
            "NO_ADIF_LOGS_AVAILABLE",
            "No usable ADIF log source was available.",
            evidence,
        )

    call = _normalized(inbox, "CALL")
    # Exact calls and calls that differ only by a trailing suffix are
    # gathered together so that both appear as candidates of one QSO.
    matches = _unique_entries(
        [
            entry
            for entry in logs
            if entry.timestamp is not None
            and abs(entry.timestamp - inbox_time) <= tolerance
            and _station_matches(entry, call)
        ]
    )
    if not matches:
        return _hold(
            ADIF_NOT_FOUND,
            "No matching ADIF record was found.",
            evidence,
        )
    if len(matches) > 1:
        evidence.extend(_evidence(entry) for entry in matches[:20])
        return _hold(
            "MULTIPLE_LOG_MATCHES", "More than one ADIF record matches.", evidence
        )

    entry = matches[0]
    evidence.append(_evidence(entry))
    local = entry.record.fields
    if not _normalized(local, "STATION_CALLSIGN"):
        return _hold(
            "LOG_STATION_CALLSIGN_MISSING",
            "The matching ADIF record has no station callsign.",
            evidence,
        )
    # The own callsign is decided first; nothing else matters once it differs.
    if _normalized(inbox, "STATION_CALLSIGN") != _normalized(local, "STATION_CALLSIGN"):
        return Decision(
            "REJECT",
            "MY_CALLSIGN_MISMATCH",
            "The card is addressed to a different own callsign than the one "
            "used in the QSO.",
            evidence,
        )
    if not _effective_mode(local):
        return _hold(
            "LOG_MODE_MISSING", "The matching ADIF record has no mode.", evidence
        )
    if not _normalized(local, "BAND"):
        return _hold(
            "LOG_BAND_MISSING", "The matching ADIF record has no band.", evidence
        )
    mode_differs = _effective_mode(inbox) != _effective_mode(local)
    band_differs = _normalized(inbox, "BAND") != _normalized(local, "BAND")
    if mode_differs and band_differs:
        return Decision(
            "REJECT",
            "MODE_AND_BAND_MISMATCH",
            "The recorded mode and band differ; a corrected card must be sent.",
            evidence,
        )
    if mode_differs:
        return Decision(
            "REJECT", "MODE_MISMATCH", "The recorded modes differ.", evidence
        )
    if band_differs:
        return Decision(
            "REJECT",
            "BAND_MISMATCH",
            "The recorded bands differ; a corrected card must be sent.",
            evidence,
        )
    if _normalized(local, "CALL") != call:
        return Decision(
            "HOLD",
            "OUTBOX_FIX",
            "The other station's callsign differs only by a suffix. Check how "
            "the station actually signed and fix the Outbox record if needed.",
            evidence,
            proposed_action="FIX_OUTBOX",
            notes=("PARTNER_SUFFIX_DIFFERS",),
        )
    return Decision(
        "ACCEPT",
        "ADIF_MATCH",
        "A unique ADIF record matches the Inbox item.",
        evidence,
        entry,
    )


def _exchange_pair(
    record: CommunicationRecord, my_call: str, call: str
) -> tuple[str, str, str | None] | None:
    """Return (my token, partner token, third word) for my exchange rows."""
    tokens = record.message_tokens()
    if len(tokens) < 2:
        return None
    first, second = tokens[0], tokens[1]
    third = tokens[2] if len(tokens) > 2 else None
    if same_station(first, my_call) and same_station(second, call):
        return first, second, third
    if same_station(first, call) and same_station(second, my_call):
        return second, first, third
    return None


def _classify_communication(
    inbox: dict[str, str],
    inbox_time: datetime | None,
    decision: Decision,
    communication_logs: CommunicationIndex,
    coverage: tuple[tuple[datetime, datetime], ...],
    tolerance: timedelta,
) -> Decision:
    """Add communication-log evidence and decide ADIF-less items.

    ALL.TXT rows are taken from the exchange between the own station and the
    other station (base calls on both sides, so suffix differences are seen).
    RR73 (or RRR) inside that exchange, in either direction, confirms the QSO.
    """
    if inbox_time is None:
        return decision
    call = _normalized(inbox, "CALL")
    my_call = _normalized(inbox, "STATION_CALLSIGN")
    if not call or not my_call:
        return decision
    rows: list[tuple[CommunicationLogEntry, tuple[str, str, str | None] | None]] = []
    for entry in communication_logs.around(inbox_time, tolerance):
        record = entry.record
        pair = _exchange_pair(record, my_call, call)
        if pair is not None or record.contains_station(call):
            rows.append((entry, pair))
    rows.sort(key=lambda item: item[0].record.timestamp)
    rr73_pairs = [
        pair for _, pair in rows if pair is not None and pair[2] in RR73_WORDS
    ]
    exchange_rows = [item for item in rows if item[1] is not None]
    other_rows = [item for item in rows if item[1] is None]
    for entry, pair in (exchange_rows + other_rows)[:MAX_COMMUNICATION_EVIDENCE]:
        decision.evidence.append(
            _communication_evidence(
                entry,
                exchange=pair is not None,
                rr73=pair is not None and pair[2] in RR73_WORDS,
            )
        )

    if decision.reason_code == "NO_ADIF_LOGS_AVAILABLE" and rows:
        return _hold(
            "COMMUNICATION_LOG_MATCH_NOT_CONFIRMED",
            "Communication-log rows match the Inbox call and time, but no ADIF "
            "log was available to rule out an existing record.",
            decision.evidence,
        )
    if decision.reason_code != ADIF_NOT_FOUND:
        return decision

    if rr73_pairs:
        my_tokens = {pair[0] for pair in rr73_pairs}
        partner_tokens = {pair[1] for pair in rr73_pairs}
        if my_call not in my_tokens:
            return Decision(
                "REJECT",
                "MY_CALLSIGN_MISMATCH",
                "RR73 was exchanged, but under a different own callsign than "
                "the card is addressed to.",
                decision.evidence,
            )
        notes: tuple[str, ...] = ()
        reason = (
            "No ADIF record exists, but the communication log shows RR73 in "
            "the exchange; create and register the ADIF record."
        )
        if call not in partner_tokens:
            notes = ("PARTNER_SUFFIX_DIFFERS",)
            reason += " The other station's suffix differs from the card."
        return Decision(
            "HOLD",
            "COMMUNICATION_LOG_RR73_CONFIRMED",
            reason,
            decision.evidence,
            proposed_action="REGISTER_LOG",
            notes=notes,
        )
    replied = any(
        same_station(entry.record.message_tokens()[0], my_call)
        for entry, _ in exchange_rows
    )
    if exchange_rows and not replied:
        # Only the own station called; the other station never answered.
        return Decision(
            "REJECT",
            "COMMUNICATION_LOG_NO_REPLY",
            "The own station called the other station, but no reply addressed "
            "to the own station was recorded.",
            decision.evidence,
        )
    if exchange_rows:
        # A partial exchange: whether reports were exchanged is for a human.
        return _hold(
            "COMMUNICATION_LOG_RR73_NOT_FOUND",
            "The communication log has an exchange with the own station, but "
            "no RR73/RRR in it; check whether reports were exchanged.",
            decision.evidence,
        )
    # Rows of the station with third parties (or its CQ) show that the log was
    # running, but without a single row of the own exchange there is no QSO.
    if other_rows or any(first <= inbox_time <= last for first, last in coverage):
        return Decision(
            "REJECT",
            "NO_LOG_RECORD",
            "Neither the ADIF logs nor the communication logs covering this "
            "time have an exchange with the own station.",
            decision.evidence,
        )
    return _hold(
        "COMMUNICATION_LOG_NOT_COVERED",
        "No ADIF record was found and no communication log covers this time.",
        decision.evidence,
    )


def _own_transmission_target(record: CommunicationRecord, my_call: str) -> str | None:
    """For an own transmitted row, return the called station or "CQ"."""
    if record.direction != "TX":
        return None
    tokens = record.message_tokens()
    if len(tokens) < 2:
        return None
    if tokens[0] == "CQ":
        # "CQ JA1OWN PM95" or "CQ DX JA1OWN PM95"
        if any(same_station(token, my_call) for token in tokens[1:3]):
            return "CQ"
        return None
    if same_station(tokens[1], my_call):
        return tokens[0]
    return None


def _classify_swl(
    inbox: dict[str, str],
    inbox_time: datetime | None,
    decision: Decision,
    communication_logs: CommunicationIndex,
    tolerance: timedelta,
) -> Decision:
    """Match an SWL report with own transmissions at the reported time.

    When the own station transmitted to a station (or called CQ) that the SWL
    listener wrote in the message, a reply text for the listener is made.
    """
    my_call = _normalized(inbox, "STATION_CALLSIGN")
    if inbox_time is None or not my_call:
        return decision
    own_rows: list[tuple[CommunicationLogEntry, str | None]] = []
    for entry in communication_logs.around(inbox_time, tolerance):
        record = entry.record
        target = _own_transmission_target(record, my_call)
        tokens = record.message_tokens()
        addressed_to_me = (
            record.direction == "RX"
            and bool(tokens)
            and same_station(tokens[0], my_call)
        )
        if target is not None or addressed_to_me:
            own_rows.append((entry, target))
    evidence = list(decision.evidence)
    evidence.extend(
        _communication_evidence(entry, exchange=True, rr73=False)
        for entry, _ in own_rows[:MAX_COMMUNICATION_EVIDENCE]
    )
    message = f"{inbox.get('QSLMSG', '')} {inbox.get('QSLMSG_INTL', '')}".upper()
    words = set(CALL_TOKEN_RE.findall(message))
    targets = {target for _, target in own_rows if target is not None}
    partners = sorted(
        target
        for target in targets
        if target != "CQ" and any(same_station(word, target) for word in words)
    )
    if len(partners) > 1:
        return _hold(
            "SWL_MULTIPLE_MATCHES",
            "The SWL message names more than one station the own station "
            "worked at this time.",
            evidence,
        )
    if partners or ("CQ" in targets and "CQ" in words):
        text = SWL_MESSAGE_QSO.format(call=partners[0]) if partners else SWL_MESSAGE_CQ
        return Decision(
            "ACCEPT",
            "SWL_MATCH",
            "The own station transmitted at the reported time to the station "
            "(or CQ) written in the SWL message.",
            evidence,
            proposed_action="CONFIRM_SWL",
            swl_message=text,
        )
    if not targets:
        return _hold(
            "SWL_NO_OWN_TRANSMISSION",
            "No own transmission was found at the reported time.",
            evidence,
        )
    return _hold(
        "SWL_NOT_MATCHED",
        "The own station transmitted at the reported time, but the SWL message "
        "does not name its partner or CQ.",
        evidence,
    )


def _adif_record_payload(entry: LogEntry) -> dict[str, object]:
    """The original ADIF record, byte for byte, for the review page."""
    return {
        "base64": base64.b64encode(entry.record.raw).decode("ascii"),
        "text": entry.record.raw.decode("utf-8", errors="replace"),
        "file": entry.source_name,
        "location": entry.source_location,
        "record_number": entry.record.number,
    }


def _candidate_id(inbox_name: str, record: AdifRecord) -> str:
    digest = hashlib.sha256()
    digest.update(inbox_name.encode("utf-8", errors="replace"))
    digest.update(b"\x00")
    digest.update(str(record.number).encode("ascii"))
    digest.update(b"\x00")
    digest.update(record.raw)
    return digest.hexdigest()


def _write_outputs(
    output_dir: Path, inbox_name: str, payload: dict[str, object]
) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    stem = f"check-{Path(inbox_name).stem}-{stamp}"
    json_data = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode(
        "utf-8"
    )
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        raise CheckError("Could not create the output directory.") from None

    for suffix in range(10000):
        numbered_stem = stem if suffix == 0 else f"{stem}-{suffix}"
        candidate_path = output_dir / f"{numbered_stem}.json"
        try:
            with candidate_path.open("xb") as candidate_file:
                candidate_file.write(json_data)
            return candidate_path
        except FileExistsError:
            continue
        except OSError:
            candidate_path.unlink(missing_ok=True)
            raise CheckError("Could not write new check output files.") from None
    raise CheckError("Could not find unused output filenames.")


def run_check(inbox_path: Path, config_path: Path, output_dir: Path) -> CheckResult:
    tolerance_minutes, sources = _load_config(config_path)
    try:
        metadata = inbox_path.lstat()
    except OSError:
        raise CheckError("Could not inspect the Inbox ADIF input.") from None
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
        raise CheckError("The Inbox ADIF input must be a regular, non-symlink file.")
    inbox_data = _read_local_file(inbox_path)
    inbox_document = parse_adif(inbox_data)

    warnings = list(inbox_document.warnings)
    log_entries: list[LogEntry] = []
    communication_entries: list[CommunicationLogEntry] = []
    communication_coverage: list[tuple[datetime, datetime]] = []
    usable_source_count = 0
    wanted_calls = frozenset(
        _normalized(
            _inbox_fields(record, inbox_document.header_station_callsign), "CALL"
        )
        for record in inbox_document.records
        if _normalized(
            _inbox_fields(record, inbox_document.header_station_callsign), "CALL"
        )
    )
    # SWL reports are matched with own transmissions, so keep own rows too.
    inbox_fields = [
        _inbox_fields(record, inbox_document.header_station_callsign)
        for record in inbox_document.records
    ]
    if any(_normalized(fields, "APP_EQSL_SWL") == "Y" for fields in inbox_fields):
        wanted_calls = wanted_calls | frozenset(
            _normalized(fields, "STATION_CALLSIGN")
            for fields in inbox_fields
            if _normalized(fields, "STATION_CALLSIGN")
        )
    for source in sources:
        source_location = (
            f"{source.host}:{source.path}" if source.host is not None else source.path
        )
        try:
            source_files = _source_files(source, warnings)
        except CheckError:
            raise CheckError(
                f"Could not inspect or read configured log source {source_location}."
            ) from None
        for file_kind, source_name, file_location, source_data in source_files:
            if file_kind == "ADIF":
                try:
                    parsed_source = parse_adif(source_data)
                except CheckError:
                    _add_warning(
                        warnings,
                        f"Ignored invalid ADIF source {file_location}; its records were not searched.",
                    )
                    continue
                for warning in parsed_source.warnings:
                    _add_warning(warnings, f"{file_location}: {warning}")
                if parsed_source.records:
                    usable_source_count += 1
                for record in parsed_source.records:
                    timestamp = _parse_timestamp(record.fields)
                    if timestamp is None:
                        _add_warning(
                            warnings,
                            f"ADIF source {source_name} record {record.number} has invalid date/time.",
                        )
                    log_entries.append(
                        LogEntry(source_name, file_location, record, timestamp)
                    )
                continue

            try:
                parsed_communication = parse_communication_log(
                    source_data, wanted_calls
                )
            except CommunicationLogError:
                raise CheckError(
                    f"Could not search configured communication log {file_location}."
                ) from None
            for warning in parsed_communication.warnings:
                _add_warning(warnings, f"{file_location}: {warning}")
            if (
                parsed_communication.first_timestamp is not None
                and parsed_communication.last_timestamp is not None
            ):
                communication_coverage.append(
                    (
                        parsed_communication.first_timestamp,
                        parsed_communication.last_timestamp,
                    )
                )
            communication_entries.extend(
                CommunicationLogEntry(source_name, file_location, record)
                for record in parsed_communication.records
            )
    logs = tuple(log_entries)
    communication_logs = CommunicationIndex.build(communication_entries)
    tolerance = timedelta(minutes=tolerance_minutes)

    coverage = tuple(communication_coverage)

    candidates: list[dict[str, object]] = []
    evaluated: list[tuple[AdifRecord, dict[str, str], Decision]] = []
    matched_counts: Counter[tuple[str, int]] = Counter()
    for inbox_record in inbox_document.records:
        inbox = _inbox_fields(inbox_record, inbox_document.header_station_callsign)
        inbox_time = _parse_timestamp(inbox)
        decision = _classify(
            inbox, inbox_time, logs, tolerance, usable_source_count > 0
        )
        if decision.reason_code == "SWL_REVIEW_REQUIRED":
            decision = _classify_swl(
                inbox, inbox_time, decision, communication_logs, tolerance
            )
        else:
            decision = _classify_communication(
                inbox, inbox_time, decision, communication_logs, coverage, tolerance
            )
        evaluated.append((inbox_record, inbox, decision))
        if decision.matched_entry is not None:
            matched_counts[
                (
                    decision.matched_entry.source_location,
                    decision.matched_entry.record.number,
                )
            ] += 1

    for inbox_record, inbox, decision in evaluated:
        matched_entry = decision.matched_entry
        if (
            matched_entry is not None
            and matched_counts[
                (matched_entry.source_location, matched_entry.record.number)
            ]
            > 1
        ):
            decision = _hold(
                "LOG_RECORD_REUSED",
                "Multiple Inbox items map to the same ADIF record.",
                decision.evidence,
            )
            matched_entry = None
        candidate = {
            "id": _candidate_id(inbox_path.name, inbox_record),
            "inbox": inbox,
            "classification": decision.classification,
            "proposed_action": decision.proposed_action
            or DEFAULT_ACTIONS[decision.classification],
            "reason_code": decision.reason_code,
            "reason": decision.reason,
            "notes": list(decision.notes),
            "swl_message": decision.swl_message,
            "evidence": decision.evidence,
            # The original record for the registration ADIF (ACCEPT only).
            "adif_record": _adif_record_payload(matched_entry)
            if matched_entry is not None
            else None,
            # Filled in by the review page (review/review.html).
            "review": {
                "reviewed": False,
                "classification": decision.classification,
                "export_adif": matched_entry is not None,
                "memo": "",
            },
        }
        candidates.append(candidate)

    if not inbox_document.records:
        _add_warning(
            warnings, "No complete Inbox ADIF records were available for checking."
        )
    if usable_source_count == 0:
        _add_warning(
            warnings,
            "No usable ADIF log files were found; ADIF matches could not be evaluated.",
        )

    payload: dict[str, object] = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "input_file": inbox_path.name,
        "analysis_scope": (
            "ADIF_AND_SUPPORTED_COMMUNICATION_LOGS; RR73/RRR in the exchange "
            "suggests registering a missing ADIF record but never confirms "
            "on its own"
        ),
        "warnings": list(dict.fromkeys(warnings)),
        "candidates": candidates,
    }
    candidate_path = _write_outputs(output_dir, inbox_path.name, payload)
    return CheckResult(candidate_path, len(candidates), tuple(dict.fromkeys(warnings)))
