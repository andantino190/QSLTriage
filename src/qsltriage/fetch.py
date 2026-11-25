import csv
import io
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from unicodedata import category
from urllib.parse import urlsplit

INBOX_URL = "https://www.eQSL.cc/qslcard/DownloadInBox.cfm"
DOWNLOAD_BASE_URL = "https://www.eQSL.cc/downloadedfiles/"
REQUEST_TIMEOUT = 30
MAX_RESPONSE_SIZE = 100 * 1024 * 1024
CSV_FIELDS = (
    "CALL",
    "QSO_DATE",
    "TIME_ON",
    "BAND",
    "MODE",
    "RST_SENT",
    "RST_RCVD",
    "GRIDSQUARE",
    "STATION_CALLSIGN",
    "APP_EQSL_SWL",
    "QSLMSG",
    "QSLMSG_INTL",
)
KNOWN_FIELDS = frozenset(
    {
        *CSV_FIELDS,
        "SUBMODE",
        "ADIF_VER",
        "PROGRAMID",
        "EQSL_AG",
        "APP_EQSL_AG",
        "EQSL_QSO_DATE",
        "EQSL_TIME_ON",
        "QSL_SENT",
        "QSL_SENT_VIA",
        "EQSL_QSL_SENT",
        "EQSL_QSLRDATE",
        "EQSL_QSLSDATE",
        "LOTW_QSL_SENT",
        "LOTW_QSLRDATE",
        "LOTW_QSLSDATE",
        "DXCC",
        "COUNTRY",
        "CONT",
        "CQZ",
        "ITUZ",
        "STATE",
        "CNTY",
        "IOTA",
        "NAME",
        "QTH",
        "COMMENT",
        "FREQ",
        "FREQ_RX",
        "PROP_MODE",
        "SAT_NAME",
    }
)
FIELD_TAG_RE = re.compile(rb"<([^<>]*)>")
FIELD_SPEC_RE = re.compile(rb"^([A-Za-z][A-Za-z0-9_]*)\s*:\s*([0-9]+)(?::[^>]*)?$")
END_OF_HEADER_RE = re.compile(rb"<EOH\s*>", re.IGNORECASE)
END_OF_RECORD_RE = re.compile(rb"<EOR\s*>", re.IGNORECASE)
VALID_FILENAME_RE = re.compile(r"[A-Za-z0-9_-]+\.adi", re.IGNORECASE)
RECEIVED_CALL_RE = re.compile(rb"Received eQSLs for[ \t]+([^\r\n]*)", re.IGNORECASE)


class FetchError(Exception):
    """An expected fetch or input validation failure safe to display to a user."""


@dataclass(frozen=True)
class ParsedAdif:
    station_callsign: str
    rows: list[dict[str, str]]
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class FetchResult:
    empty: bool
    records: int
    warnings: tuple[str, ...]
    adif_path: Path | None = None
    csv_path: Path | None = None


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, new_url):
        return None


class _AdifLinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[str] = []
        self._active_href: str | None = None
        self._active_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "a":
            self._active_href = dict(attrs).get("href")
            self._active_text = []

    def handle_data(self, data: str) -> None:
        if self._active_href is not None:
            self._active_text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "a" and self._active_href is not None:
            if ".adi file" in "".join(self._active_text).casefold():
                self.links.append(self._active_href)
            self._active_href = None
            self._active_text = []


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _open_request(request: urllib.request.Request, timeout: float = REQUEST_TIMEOUT):
    opener = urllib.request.build_opener(_NoRedirectHandler())
    return opener.open(request, timeout=timeout)


def _request_body(request: urllib.request.Request) -> bytes:
    response = None
    try:
        response = _open_request(request, timeout=REQUEST_TIMEOUT)
        status = getattr(response, "status", 200)
        if not 200 <= status < 300:
            raise FetchError("eQSL returned an unsuccessful response.")
        body = response.read(MAX_RESPONSE_SIZE + 1)
        if len(body) > MAX_RESPONSE_SIZE:
            raise FetchError("eQSL returned a response that is too large.")
        return body
    except FetchError:
        raise
    except urllib.error.URLError, OSError, TimeoutError, ValueError:
        raise FetchError("eQSL request failed; URL details are hidden.") from None
    finally:
        if response is not None:
            response.close()


def _find_download_filename(html: bytes) -> str:
    parser = _AdifLinkParser()
    try:
        parser.feed(html.decode("utf-8", errors="replace"))
    except Exception:
        raise FetchError("Could not identify the ADIF download file.") from None

    for href in parser.links:
        try:
            resolved = urllib.parse.urljoin(INBOX_URL, href)
            candidate = urlsplit(resolved)
            origin = urlsplit(DOWNLOAD_BASE_URL)
        except ValueError:
            continue
        if (
            candidate.scheme.lower() != "https"
            or candidate.hostname != origin.hostname
            or candidate.port is not None
            or candidate.query
            or candidate.fragment
        ):
            continue
        prefix = "/downloadedfiles/"
        if not candidate.path.startswith(prefix):
            continue
        filename = candidate.path[len(prefix) :]
        if VALID_FILENAME_RE.fullmatch(filename):
            return filename
    raise FetchError("Could not identify a safe ADIF download file.")


def _decode_value(value: bytes, warnings: list[str], field: str) -> str:
    decoded = value.decode("utf-8", errors="replace")
    if "\ufffd" in decoded:
        warnings.append(
            f"Invalid UTF-8; a replacement character was inserted in {field}."
        )
    return decoded


def _decode_qslmsg_intl(value: bytes, warnings: list[str], record_number: int) -> str:
    decode_failed = False
    try:
        decoded = value.decode("utf-8")
    except UnicodeDecodeError:
        try:
            decoded = value.decode("shift_jis")
        except UnicodeDecodeError:
            decoded = value.decode("utf-8", errors="replace")
            decode_failed = True
            warnings.append(
                f"Could not decode ADIF record {record_number} field QSLMSG_INTL "
                "as UTF-8 or Shift_JIS; replacement characters were inserted."
            )

    if "\ufffd" in decoded and not decode_failed:
        warnings.append(
            f"ADIF record {record_number} field QSLMSG_INTL contains a "
            "replacement character."
        )
    if any(
        category(character).startswith("C") and character not in "\r\n\t\ufffd"
        for character in decoded
    ):
        warnings.append(
            f"ADIF record {record_number} field QSLMSG_INTL contains "
            "non-printable characters."
        )
    return decoded


def _validate_adif(data: bytes) -> None:
    if END_OF_HEADER_RE.search(data) is None:
        raise FetchError("Downloaded data does not contain an ADIF header.")
    if re.search(rb"(?:<EOR\s*>|<EOH\s*>)\s*$", data, re.IGNORECASE) is None:
        raise FetchError("Downloaded ADIF does not end with <EOH> or <EOR>.")


def parse_adif(data: bytes) -> ParsedAdif:
    _validate_adif(data)
    warnings: list[str] = []
    header_match = END_OF_HEADER_RE.search(data)
    assert header_match is not None
    header = data[: header_match.start()]
    station_match = RECEIVED_CALL_RE.search(header)
    station_callsign = ""
    if station_match is None:
        warnings.append("STATION_CALLSIGN was not found in the ADIF header.")
    else:
        username = station_match.group(1).split(maxsplit=1)
        if not username:
            warnings.append("STATION_CALLSIGN was not found in the ADIF header.")
        else:
            station_callsign = _decode_value(username[0], warnings, "STATION_CALLSIGN")

    records: list[dict[str, str]] = []
    current: dict[str, str] = {}
    cursor = header_match.end()
    while True:
        tag_match = FIELD_TAG_RE.search(data, cursor)
        if tag_match is None:
            break
        tag = tag_match.group(1).strip()
        if END_OF_RECORD_RE.fullmatch(b"<" + tag + b">"):
            if current:
                records.append(current)
                current = {}
            cursor = tag_match.end()
            continue
        if tag.upper() == b"EOH":
            cursor = tag_match.end()
            continue

        field_match = FIELD_SPEC_RE.fullmatch(tag)
        if field_match is None:
            if b":" in tag:
                warnings.append("An unrecognized ADIF field specifier was skipped.")
            cursor = tag_match.end()
            continue

        name = field_match.group(1).decode("ascii").upper()
        length_text = field_match.group(2).lstrip(b"0") or b"0"
        value_start = tag_match.end()
        if len(length_text) > 10:
            warnings.append("An oversized ADIF field length was skipped.")
            break
        length = int(length_text)
        value_end = value_start + length
        if value_end > len(data):
            warnings.append(f"Truncated ADIF value for {name} was skipped.")
            break
        raw_value = data[value_start:value_end]
        if name == "QSLMSG_INTL":
            value = _decode_qslmsg_intl(raw_value, warnings, len(records) + 1)
        else:
            value = _decode_value(raw_value, warnings, name)
        current[name] = value
        cursor = value_end

    if current:
        warnings.append("An ADIF record without <EOR> was skipped.")

    unknown_fields = sorted(
        {name for record in records for name in record if name not in KNOWN_FIELDS}
    )
    if unknown_fields:
        warnings.append("Unrecognized ADIF fields: " + ", ".join(unknown_fields) + ".")

    rows: list[dict[str, str]] = []
    missing_fields: set[str] = set()
    for record in records:
        row: dict[str, str] = {}
        for field in CSV_FIELDS:
            if field == "STATION_CALLSIGN":
                value = station_callsign
            elif field == "MODE":
                value = record.get("SUBMODE") or record.get("MODE", "")
            else:
                value = record.get(field, "")
            if not value:
                missing_fields.add(field)
            row[field] = value
        rows.append(row)
    if missing_fields:
        warnings.append(
            "Missing CSV fields in one or more records: "
            + ", ".join(sorted(missing_fields))
            + "."
        )
    return ParsedAdif(station_callsign, rows, tuple(dict.fromkeys(warnings)))


def _csv_bytes(parsed: ParsedAdif) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=CSV_FIELDS, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(parsed.rows)
    return output.getvalue().encode("utf-8-sig")


def _safe_username(username: str) -> str:
    value = re.sub(r"[^A-Za-z0-9_-]+", "_", username).strip("_")
    return value or "user"


def _write_exclusive_pair(
    output_dir: Path, username: str, adif_data: bytes, csv_data: bytes
) -> tuple[Path, Path]:
    stamp = _utc_now().strftime("%Y%m%dT%H%M%SZ")
    stem = f"eqsl-inbox-{_safe_username(username)}-{stamp}"
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        raise FetchError("Could not create the output directory.") from None
    for suffix in range(10000):
        numbered_stem = stem if suffix == 0 else f"{stem}-{suffix}"
        adif_path = output_dir / f"{numbered_stem}.adi"
        csv_path = output_dir / f"{numbered_stem}.csv"
        created_fds: list[int] = []
        created_paths: list[Path] = []
        try:
            adif_fd = os.open(adif_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            created_fds.append(adif_fd)
            created_paths.append(adif_path)
            csv_fd = os.open(csv_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            created_fds.append(csv_fd)
            created_paths.append(csv_path)
        except FileExistsError:
            for fd in created_fds:
                os.close(fd)
            for path in created_paths:
                path.unlink(missing_ok=True)
            continue
        except OSError:
            for fd in created_fds:
                os.close(fd)
            for path in created_paths:
                path.unlink(missing_ok=True)
            raise FetchError(
                "Could not create new files in the output directory."
            ) from None

        try:
            for fd, content in zip(created_fds, (adif_data, csv_data), strict=True):
                remaining = memoryview(content)
                while remaining:
                    written = os.write(fd, remaining)
                    if written == 0:
                        raise OSError("write made no progress")
                    remaining = remaining[written:]
            return adif_path, csv_path
        except OSError:
            for path in created_paths:
                path.unlink(missing_ok=True)
            raise FetchError(
                "Could not write fetched files to the output directory."
            ) from None
        finally:
            for fd in created_fds:
                try:
                    os.close(fd)
                except OSError:
                    pass
    raise FetchError("Could not find unused output filenames.")


def _validate_received_since(received_since: str | None) -> None:
    if received_since is None:
        return
    if not re.fullmatch(r"\d{8}", received_since):
        raise FetchError("RcvdSince must be a valid date in YYYYMMDD format.")
    try:
        datetime.strptime(received_since, "%Y%m%d")
    except ValueError:
        raise FetchError("RcvdSince must be a valid date in YYYYMMDD format.") from None


def fetch_and_save(
    username: str,
    password: str,
    *,
    qth_nickname: str | None = None,
    received_since: str | None = None,
    output_dir: Path = Path("output"),
) -> FetchResult:
    if not username.strip():
        raise FetchError("eQSL username must not be empty.")
    if not password:
        raise FetchError("eQSL password must not be empty.")
    _validate_received_since(received_since)

    form = {
        "UserName": username,
        "Password": password,
        "UnconfirmedOnly": "1",
        "Archive": "0",
    }
    if qth_nickname:
        form["QTHNickname"] = qth_nickname
    if received_since:
        form["RcvdSince"] = received_since
    request = urllib.request.Request(
        INBOX_URL,
        data=urllib.parse.urlencode(form).encode("ascii"),
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "text/html",
        },
        method="POST",
    )
    html = _request_body(request)
    page = html.decode("utf-8", errors="replace")
    lowered_page = page.casefold()
    if "no such username/password found" in lowered_page:
        raise FetchError("eQSL rejected the username or password.")
    if "no such callsign found" in lowered_page:
        raise FetchError("eQSL could not find the supplied callsign.")
    if "you have no log entries" in lowered_page:
        return FetchResult(empty=True, records=0, warnings=())

    filename = _find_download_filename(html)
    download_url = DOWNLOAD_BASE_URL + filename
    adif_request = urllib.request.Request(
        download_url,
        headers={"Accept": "application/octet-stream, text/plain"},
        method="GET",
    )
    adif_data = _request_body(adif_request)
    parsed = parse_adif(adif_data)
    adif_path, csv_path = _write_exclusive_pair(
        Path(output_dir), username, adif_data, _csv_bytes(parsed)
    )
    return FetchResult(
        empty=False,
        records=len(parsed.rows),
        warnings=parsed.warnings,
        adif_path=adif_path,
        csv_path=csv_path,
    )
