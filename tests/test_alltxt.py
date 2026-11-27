from datetime import datetime, timedelta, timezone

import pytest

from qsltriage import alltxt
from qsltriage.alltxt import parse_communication_log


def test_parser_reads_wsjt_x_and_jtdx_rows_and_ignores_state_lines() -> None:
    data = b"\n".join(
        (
            b"260101_120000 14.074 Rx FT8 -10 0.1 1234 CQ JA2THEM FN42",
            b"260101_120001 14.074 Tx FT8 0 0.0 1234 JA2THEM RR73",
            b"20260101_120002.000(0) Transmitting 14.074 MHz + 1234Hz FT8: JA2THEM RR73",
            b"20260101_120003 -12 0.1 1234 ~ CQ JA2THEM FN42",
            b"20260101_120004 partial loss of data",
            b"20260101_120005 Rx FT8 malformed row",
            b"260101_120006 14.074 Rx FT8 -10 0.1 1234 JA2THEM RR73",
        )
    )

    parsed = parse_communication_log(data)

    assert len(parsed.records) == 5
    assert [entry.direction for entry in parsed.records] == [
        "RX",
        "TX",
        "TX",
        "RX",
        "RX",
    ]
    assert parsed.records[0].timestamp == datetime(
        2026, 1, 1, 12, 0, tzinfo=timezone.utc
    )
    assert parsed.records[0].mode == "FT8"
    assert parsed.records[0].frequency_mhz == "14.074"
    assert parsed.records[0].message == "CQ JA2THEM FN42"
    assert parsed.records[2].mode == "FT8"
    assert parsed.records[2].message == "JA2THEM RR73"
    assert parsed.records[3].mode is None
    assert parsed.records[3].message == "CQ JA2THEM FN42"
    assert parsed.records[0].raw_line.endswith("CQ JA2THEM FN42")
    assert parsed.records[-1].line_number == 7
    assert parsed.warnings == ("Communication log line 6 could not be parsed.",)


def test_parser_matches_complete_calls_and_utc_tolerance() -> None:
    parsed = parse_communication_log(
        b"260101_120000 14.074 Rx FT8 -10 0.1 1234 CQ JA2THEM FN42\n"
        b"260101_120005 14.074 Rx FT8 -10 0.1 1234 CQ JA2THEMOBILE FN42\n"
        b"260101_120005 14.074 Rx FT8 -10 0.1 1234 JA2THEM/P RR73\n"
    )
    target_time = datetime(2026, 1, 1, 12, 0, 10, tzinfo=timezone.utc)

    matches = [
        entry
        for entry in parsed.records
        if entry.contains_call("JA2THEM")
        and abs(entry.timestamp - target_time) <= timedelta(seconds=10)
    ]

    assert [entry.line_number for entry in matches] == [1]


def test_parser_matches_across_utc_date_boundary() -> None:
    parsed = parse_communication_log(
        b"261231_235955 14.074 Rx FT8 -10 0.1 1234 JA2THEM RR73\n"
        b"270101_000005 14.074 Rx FT8 -10 0.1 1234 JA2THEM RR73\n"
    )
    target_time = datetime(2027, 1, 1, 0, 0, tzinfo=timezone.utc)

    matches = [
        entry
        for entry in parsed.records
        if abs(entry.timestamp - target_time) <= timedelta(seconds=5)
    ]

    assert [entry.timestamp.year for entry in matches] == [2026, 2027]


def test_parser_warns_on_invalid_utf8_and_replaces_it() -> None:
    parsed = parse_communication_log(
        b"260101_120000 14.074 Rx FT8 -10 0.1 1234 CQ JA2THEM \xff\n"
    )

    assert len(parsed.records) == 1
    assert "\ufffd" in parsed.records[0].raw_line
    assert parsed.warnings == (
        "Communication log contains invalid UTF-8 bytes; replacement characters were used.",
    )


def test_parser_rejects_oversized_input(monkeypatch) -> None:
    monkeypatch.setattr(alltxt, "MAX_COMMUNICATION_LOG_SIZE", 1)

    with pytest.raises(alltxt.CommunicationLogError):
        parse_communication_log(b"too large")
