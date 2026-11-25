import csv
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs

import pytest

from qsltriage import fetch
from qsltriage.fetch import FetchError, fetch_and_save, parse_adif


class FakeResponse:
    def __init__(self, body: bytes, status: int = 200) -> None:
        self.body = body
        self.status = status

    def read(self, size: int = -1) -> bytes:
        return self.body if size < 0 else self.body[:size]

    def close(self) -> None:
        pass


def make_adif(
    *fields: tuple[str, bytes],
    station_header: bytes = b"Received eQSLs for JA1OWN\n",
) -> bytes:
    body = bytearray(b"ADIF Export\n")
    body.extend(station_header)
    body.extend(b"<EOH>\n")
    for name, value in fields:
        body.extend(f"<{name}:{len(value)}>".encode("ascii"))
        body.extend(value)
    body.extend(b"<EOR>\n")
    return bytes(body)


def test_post_fetches_and_saves_original_adif_and_csv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    adif = make_adif(
        ("call", b"JA2THEM"),
        ("qso_date", b"20261125"),
        ("time_on", b"123456"),
        ("band", b"20m"),
        ("mode", b"MFSK"),
        ("submode", b"FT4"),
        ("rst_sent", b"+05"),
        ("rst_rcvd", b"-08"),
        ("gridsquare", b"PM95"),
        ("app_eqsl_swl", b"N"),
        ("qslmsg", b"Hello"),
        ("qslmsg_intl", "日本語".encode("utf-8")),
        station_header=b"Received eQSLs for JA1OWN Home QTH\n",
    )
    requests = []

    def fake_open(request, timeout: float = 30):
        requests.append(request)
        if request.method == "POST":
            return FakeResponse(
                b'<a href="../downloadedfiles/secret123.adi">.ADI file</a>'
            )
        return FakeResponse(adif)

    monkeypatch.setattr(fetch, "_open_request", fake_open)
    monkeypatch.setattr(
        fetch,
        "_utc_now",
        lambda: datetime(2026, 11, 25, 13, 57, tzinfo=timezone.utc),
    )

    result = fetch_and_save(
        "JA1OWN",
        "private-password",
        qth_nickname="Home QTH",
        received_since="20261101",
        output_dir=tmp_path,
    )

    assert len(requests) == 2
    assert requests[0].method == "POST"
    assert requests[0].full_url == fetch.INBOX_URL
    assert requests[0].headers["Content-type"] == "application/x-www-form-urlencoded"
    form = parse_qs(requests[0].data.decode("ascii"))
    assert form == {
        "UserName": ["JA1OWN"],
        "Password": ["private-password"],
        "QTHNickname": ["Home QTH"],
        "RcvdSince": ["20261101"],
        "UnconfirmedOnly": ["1"],
        "Archive": ["0"],
    }
    assert "private-password" not in requests[0].full_url
    assert requests[1].method == "GET"
    assert requests[1].full_url == f"{fetch.DOWNLOAD_BASE_URL}secret123.adi"
    assert requests[1].data is None
    assert result.adif_path is not None
    assert result.csv_path is not None
    assert result.adif_path.read_bytes() == adif
    with result.csv_path.open(encoding="utf-8-sig", newline="") as csv_file:
        row = next(csv.DictReader(csv_file))
    assert row["CALL"] == "JA2THEM"
    assert row["MODE"] == "FT4"
    assert row["STATION_CALLSIGN"] == "JA1OWN"
    assert row["QSLMSG"] == "Hello"
    assert row["QSLMSG_INTL"] == "日本語"
    assert result.records == 1


def test_parse_adif_uses_only_username_from_received_header() -> None:
    parsed = parse_adif(
        make_adif(
            ("call", b"JA2THEM"),
            station_header=b"Received eQSLs for JM1NOE\n",
        )
    )

    assert parsed.station_callsign == "JM1NOE"
    assert parsed.rows[0]["STATION_CALLSIGN"] == "JM1NOE"


def test_parse_adif_does_not_read_next_line_when_username_is_missing() -> None:
    parsed = parse_adif(
        make_adif(
            ("call", b"JA2THEM"),
            station_header=b"Received eQSLs for\nPROGRAMID: AnotherTool\n",
        )
    )

    assert parsed.station_callsign == ""
    assert parsed.rows[0]["STATION_CALLSIGN"] == ""
    assert any(
        "STATION_CALLSIGN was not found" in warning for warning in parsed.warnings
    )


def test_empty_result_does_not_download_or_create_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    requests = []

    def fake_open(request, timeout: float = 30):
        requests.append(request)
        return FakeResponse(b"<p>You have no log entries</p>")

    monkeypatch.setattr(fetch, "_open_request", fake_open)

    result = fetch_and_save("JA1OWN", "secret", output_dir=tmp_path)

    assert result.empty
    assert result.records == 0
    assert result.adif_path is None
    assert result.csv_path is None
    assert len(requests) == 1
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "body",
    [
        b"No such Username/Password found",
        b"No such Callsign found",
    ],
)
def test_authentication_errors_are_sanitized(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: bytes
) -> None:
    monkeypatch.setattr(
        fetch, "_open_request", lambda request, timeout=30: FakeResponse(body)
    )

    with pytest.raises(FetchError) as error:
        fetch_and_save("JA1OWN", "very-secret", output_dir=tmp_path)

    assert "very-secret" not in str(error.value)
    assert "http" not in str(error.value).lower()
    assert list(tmp_path.iterdir()) == []


def test_http_redirect_is_not_followed_or_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    requests = []

    def fake_open(request, timeout: float = 30):
        requests.append(request)
        raise HTTPError(
            request.full_url,
            302,
            "Found",
            {"Location": "https://attacker.example/collect"},
            None,
        )

    monkeypatch.setattr(fetch, "_open_request", fake_open)

    with pytest.raises(FetchError) as error:
        fetch_and_save("JA1OWN", "secret-password", output_dir=tmp_path)

    assert len(requests) == 1
    assert "secret-password" not in str(error.value)
    assert "attacker.example" not in str(error.value)
    assert list(tmp_path.iterdir()) == []


def test_invalid_received_since_is_rejected_before_network(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        fetch,
        "_open_request",
        lambda request, timeout=30: pytest.fail("network must not be used"),
    )

    with pytest.raises(FetchError, match="YYYYMMDD"):
        fetch_and_save(
            "JA1OWN", "secret", received_since="20260230", output_dir=tmp_path
        )

    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "href",
    [
        "https://attacker.example/downloadedfiles/secret.adi",
        "../downloadedfiles/../../secret.adi",
        "../downloadedfiles/file.txt",
    ],
)
def test_rejects_untrusted_or_invalid_download_links(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, href: str
) -> None:
    requests = []

    def fake_open(request, timeout: float = 30):
        requests.append(request)
        return FakeResponse(f'<a href="{href}">.ADI file</a>'.encode())

    monkeypatch.setattr(fetch, "_open_request", fake_open)

    with pytest.raises(FetchError):
        fetch_and_save("JA1OWN", "secret", output_dir=tmp_path)

    assert len(requests) == 1
    assert list(tmp_path.iterdir()) == []


def test_parse_adif_handles_case_lengths_unicode_noise_and_unknown_fields() -> None:
    raw = make_adif(
        ("cAlL", b"JA2THEM"),
        ("qso_date", b"20261125"),
        ("time_on", b"123456"),
        ("band", b"20m"),
        ("mode", b"MFSK"),
        ("submode", b"FT4"),
        ("qslmsg", b"Hi \xff"),
        ("mystery_tag", b"value"),
    )

    parsed = parse_adif(raw)

    assert parsed.station_callsign == "JA1OWN"
    assert parsed.rows[0]["CALL"] == "JA2THEM"
    assert parsed.rows[0]["MODE"] == "FT4"
    assert parsed.rows[0]["QSLMSG"] == "Hi �"
    assert any("MYSTERY_TAG" in warning for warning in parsed.warnings)
    assert any("replacement" in warning.lower() for warning in parsed.warnings)
    assert any("GRIDSQUARE" in warning for warning in parsed.warnings)


def test_qslmsg_intl_prefers_utf8_when_both_decodings_are_valid() -> None:
    value = "ࠡ".encode("utf-8")
    assert value.decode("shift_jis") != value.decode("utf-8")

    parsed = parse_adif(make_adif(("qslmsg_intl", value)))

    assert parsed.rows[0]["QSLMSG_INTL"] == value.decode("utf-8")


def test_qslmsg_intl_falls_back_to_shift_jis() -> None:
    value = "日本語".encode("shift_jis")

    parsed = parse_adif(make_adif(("qslmsg_intl", value)))

    assert parsed.rows[0]["QSLMSG_INTL"] == "日本語"
    assert not any("QSLMSG_INTL" in warning for warning in parsed.warnings)


def test_qslmsg_intl_warns_with_record_number_when_no_encoding_is_readable() -> None:
    parsed = parse_adif(make_adif(("qslmsg_intl", b"\xff")))

    assert parsed.rows[0]["QSLMSG_INTL"] == "�"
    assert any(
        "record 1" in warning.lower() and "QSLMSG_INTL" in warning
        for warning in parsed.warnings
    )


def test_qslmsg_intl_warns_for_non_printable_characters() -> None:
    parsed = parse_adif(make_adif(("qslmsg_intl", b"hello\x01world")))

    assert parsed.rows[0]["QSLMSG_INTL"] == "hello\x01world"
    assert any(
        "record 1" in warning.lower() and "QSLMSG_INTL" in warning
        for warning in parsed.warnings
    )


@pytest.mark.parametrize(
    "body",
    [
        b"Received eQSLs for JA1OWN\n<CALL:4>TEST<EOR>",
        b"Received eQSLs for JA1OWN\n<EOH><CALL:4>TEST<INVALID>",
    ],
)
def test_invalid_adif_is_not_saved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: bytes
) -> None:
    monkeypatch.setattr(
        fetch,
        "_open_request",
        lambda request, timeout=30: FakeResponse(
            b'<a href="../downloadedfiles/valid.adi">.ADI file</a>'
            if request.method == "POST"
            else body
        ),
    )

    with pytest.raises(FetchError):
        fetch_and_save("JA1OWN", "secret", output_dir=tmp_path)

    assert list(tmp_path.iterdir()) == []


def test_existing_outputs_are_never_overwritten(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    adif = make_adif(("call", b"JA2THEM"))

    def fake_open(request, timeout: float = 30):
        return FakeResponse(
            b'<a href="../downloadedfiles/safe.adi">.ADI file</a>'
            if request.method == "POST"
            else adif
        )

    monkeypatch.setattr(fetch, "_open_request", fake_open)
    monkeypatch.setattr(
        fetch,
        "_utc_now",
        lambda: datetime(2026, 11, 25, 13, 57, tzinfo=timezone.utc),
    )

    first = fetch_and_save("JA1OWN", "secret", output_dir=tmp_path)
    assert first.adif_path is not None and first.csv_path is not None
    first.adif_path.write_bytes(b"keep this original")

    second = fetch_and_save("JA1OWN", "secret", output_dir=tmp_path)

    assert second.adif_path is not None and second.csv_path is not None
    assert second.adif_path != first.adif_path
    assert first.adif_path.read_bytes() == b"keep this original"
    assert second.adif_path.read_bytes() == adif
