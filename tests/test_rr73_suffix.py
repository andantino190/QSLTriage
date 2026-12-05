"""Decision tables of SPEC_RR73_SUFFIX.md, using synthetic callsigns only."""

import json
from pathlib import Path

import pytest
from test_check import document, matching_record, write_config

from qsltriage.alltxt import base_call, parse_communication_log
from qsltriage.check import run_check

HEADER = b"Received eQSLs for JA1OWN\n"


def run(
    tmp_path: Path,
    inbox_records: tuple[bytes, ...],
    *,
    adif: tuple[bytes, ...] | None = (),
    alltxt: str | None = None,
    extra_dirs: dict[str, tuple[bytes, ...]] | None = None,
) -> tuple[dict, object]:
    inbox = tmp_path / "inbox.adi"
    inbox.write_bytes(document(*inbox_records, header=HEADER))
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    # An unrelated record keeps the ADIF source usable when nothing should match.
    (log_dir / "wsjtx_log.adi").write_bytes(
        document(*(adif or (matching_record(CALL="JA9NONE", QSO_DATE="20200101"),)))
    )
    if alltxt is not None:
        (log_dir / "ALL.TXT").write_text(alltxt, encoding="ascii")
    sources = [log_dir]
    for name, records in (extra_dirs or {}).items():
        extra = tmp_path / name
        extra.mkdir()
        (extra / "wsjtx_log.adi").write_bytes(document(*records))
        sources.append(extra)
    result = run_check(inbox, write_config(tmp_path, *sources), tmp_path / "output")
    payload = json.loads(result.candidate_path.read_text(encoding="utf-8"))
    return payload["candidates"][0], result


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        ("JA2THEM", "JA2THEM"),
        ("ja2them/p", "JA2THEM"),
        ("JA2THEM/QRP", "JA2THEM"),
        ("JA2THEM/1", "JA2THEM"),
        ("JA2THEM/1/P", "JA2THEM"),
        ("KH6/JA2THEM", None),
        ("JA2THEM/KH6", None),
    ],
)
def test_base_call_strips_only_trailing_suffixes(call: str, expected) -> None:
    assert base_call(call) == expected


def test_jtdx_retransmitting_row_without_space_is_parsed() -> None:
    parsed = parse_communication_log(
        b"20261125_123400.148(0)  Retransmitting 14.074 MHz +2450Hz  FT8:  "
        b"JA2THEM/QRP JA1OWN PM95\n"
    )

    assert len(parsed.records) == 1
    assert parsed.records[0].direction == "TX"
    assert parsed.records[0].audio_frequency_hz == "2450"
    assert parsed.records[0].message_tokens()[:2] == ("JA2THEM/QRP", "JA1OWN")


# --- ADIF side (5.1 / 5.2 / evaluation order) ------------------------------


@pytest.mark.parametrize("log_call", ["JA2THEM/P", "JA2THEM/1"])
def test_partner_suffix_difference_is_outbox_fix(tmp_path: Path, log_call) -> None:
    candidate, result = run(
        tmp_path, (matching_record(),), adif=(matching_record(CALL=log_call),)
    )

    assert candidate["classification"] == "HOLD"
    assert candidate["reason_code"] == "OUTBOX_FIX"
    assert candidate["proposed_action"] == "FIX_OUTBOX"
    assert candidate["notes"] == ["PARTNER_SUFFIX_DIFFERS"]
    assert candidate["evidence"][0]["fields"]["CALL"] == log_call
    assert candidate["adif_record"] is None
    assert candidate["review"]["export_adif"] is False


def test_card_with_suffix_and_plain_log_is_outbox_fix(tmp_path: Path) -> None:
    candidate, _ = run(
        tmp_path, (matching_record(CALL="JA2THEM/1"),), adif=(matching_record(),)
    )

    assert candidate["reason_code"] == "OUTBOX_FIX"


def test_own_callsign_mismatch_wins_over_partner_suffix(tmp_path: Path) -> None:
    candidate, _ = run(
        tmp_path,
        (matching_record(),),
        adif=(matching_record(CALL="JA2THEM/QRP", STATION_CALLSIGN="JA1OWN/P"),),
    )

    assert candidate["classification"] == "REJECT"
    assert candidate["reason_code"] == "MY_CALLSIGN_MISMATCH"


def test_own_callsign_mismatch_wins_over_band_and_mode(tmp_path: Path) -> None:
    candidate, _ = run(
        tmp_path,
        (matching_record(),),
        adif=(matching_record(STATION_CALLSIGN="JA1OWN/P", BAND="40m", SUBMODE=""),),
    )

    assert candidate["reason_code"] == "MY_CALLSIGN_MISMATCH"


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"BAND": "15m"}, "BAND_MISMATCH"),
        ({"SUBMODE": "FT8"}, "MODE_MISMATCH"),
        ({"BAND": "15m", "SUBMODE": "FT8"}, "MODE_AND_BAND_MISMATCH"),
        ({"BAND": "15m", "CALL": "JA2THEM/P"}, "BAND_MISMATCH"),
    ],
)
def test_band_and_mode_differences_are_rejected(
    tmp_path: Path, overrides, code
) -> None:
    candidate, _ = run(
        tmp_path, (matching_record(),), adif=(matching_record(**overrides),)
    )

    assert candidate["classification"] == "REJECT"
    assert candidate["reason_code"] == code


def test_exact_and_suffix_candidates_are_bundled_as_ambiguous(tmp_path: Path) -> None:
    candidate, result = run(
        tmp_path,
        (matching_record(),),
        adif=(matching_record(), matching_record(CALL="JA2THEM/P", TIME_ON="123700")),
    )

    assert candidate["reason_code"] == "MULTIPLE_LOG_MATCHES"
    assert {item["fields"]["CALL"] for item in candidate["evidence"]} == {
        "JA2THEM",
        "JA2THEM/P",
    }
    assert candidate["adif_record"] is None
    assert candidate["review"]["export_adif"] is False


def test_prefix_form_is_not_treated_as_suffix_difference(tmp_path: Path) -> None:
    candidate, _ = run(
        tmp_path,
        (matching_record(),),
        adif=(matching_record(CALL="KH6/JA2THEM"),),
        alltxt="261125_120000 14.080 Rx FT4 -10 0.1 1234 CQ JA3ELSE PM95\n"
        "261125_130000 14.080 Rx FT4 -10 0.1 1234 CQ JA3ELSE PM95\n",
    )

    assert candidate["reason_code"] == "NO_LOG_RECORD"


def test_same_record_in_several_log_copies_is_accepted(tmp_path: Path) -> None:
    candidate, result = run(
        tmp_path,
        (matching_record(),),
        adif=(matching_record(),),
        extra_dirs={"copy": (matching_record(),)},
    )

    assert candidate["classification"] == "ACCEPT"
    assert candidate["adif_record"] is not None
    assert candidate["review"]["export_adif"] is True


# --- ALL.TXT side (section 4) -----------------------------------------------


def test_partner_rr73_to_own_suffix_call_prompts_registration(tmp_path: Path) -> None:
    card = matching_record(STATION_CALLSIGN="JA1OWN/P")
    candidate, result = run(
        tmp_path,
        (card,),
        alltxt=(
            "20261125_123300   2  0.0 1683 ~ JA1OWN/P JA2THEM -03\n"
            "20261125_123415.038(0)  Transmitting 14.080 MHz + 2700Hz  FT4:  "
            "JA2THEM JA1OWN/P R+02\n"
            "20261125_123500   0  0.0 1683 ~ JA1OWN/P JA2THEM RR73    ^\n"
        ),
    )

    assert candidate["classification"] == "HOLD"
    assert candidate["reason_code"] == "COMMUNICATION_LOG_RR73_CONFIRMED"
    assert candidate["proposed_action"] == "REGISTER_LOG"
    assert candidate["notes"] == []
    rows = [e for e in candidate["evidence"] if e["type"] == "COMMUNICATION_LOG"]
    assert [row["line_number"] for row in rows] == [1, 2, 3]
    assert all(row["exchange"] for row in rows)
    assert [row["rr73"] for row in rows] == [False, False, True]
    assert candidate["adif_record"] is None
    assert candidate["review"]["export_adif"] is False


def test_own_rr73_with_following_73_prompts_registration(tmp_path: Path) -> None:
    candidate, _ = run(
        tmp_path,
        (matching_record(),),
        alltxt=(
            "261125_123300     14.080 Rx FT4     -4  0.2 1445 JA1OWN JA2THEM PM95\n"
            "261125_123330     14.080 Tx FT4      0  0.0 2800 JA2THEM JA1OWN -04\n"
            "261125_123400     14.080 Rx FT4     -1  0.1 1445 JA1OWN JA2THEM R-01\n"
            "261125_123430     14.080 Tx FT4      0  0.0 2800 JA2THEM JA1OWN RR73\n"
            "261125_123500     14.080 Rx FT4     -1  0.2 1445 JA1OWN JA2THEM 73\n"
        ),
    )

    assert candidate["proposed_action"] == "REGISTER_LOG"
    rows = [e for e in candidate["evidence"] if e["type"] == "COMMUNICATION_LOG"]
    assert rows[-1]["message"].endswith("73")
    assert len(rows) == 5


def test_rrr_counts_as_rr73(tmp_path: Path) -> None:
    candidate, _ = run(
        tmp_path,
        (matching_record(),),
        alltxt="261125_123500 14.080 Rx FT4 -1 0.2 1445 JA1OWN JA2THEM RRR\n",
    )

    assert candidate["reason_code"] == "COMMUNICATION_LOG_RR73_CONFIRMED"


def test_partner_suffix_in_alltxt_is_noted(tmp_path: Path) -> None:
    candidate, _ = run(
        tmp_path,
        (matching_record(),),
        alltxt=(
            "20261125_123300 -15  0.1 2778 ~ CQ JA2THEM/QRP\n"
            "20261125_123315.148(0)  Retransmitting 14.080 MHz +2450Hz  FT4:  "
            "JA2THEM/QRP JA1OWN PM95\n"
            "20261125_123400 -15  0.0 2778 ~ JA1OWN JA2THEM/QRP RR73\n"
        ),
    )

    assert candidate["proposed_action"] == "REGISTER_LOG"
    assert candidate["notes"] == ["PARTNER_SUFFIX_DIFFERS"]
    rows = [e for e in candidate["evidence"] if e["type"] == "COMMUNICATION_LOG"]
    # Exchange rows first, then other traces such as the CQ.
    assert [row["exchange"] for row in rows] == [True, True, False]


def test_rr73_under_other_own_callsign_is_rejected(tmp_path: Path) -> None:
    candidate, _ = run(
        tmp_path,
        (matching_record(),),
        alltxt="261125_123500 14.080 Rx FT4 -1 0.2 1445 JA1OWN/P JA2THEM RR73\n",
    )

    assert candidate["classification"] == "REJECT"
    assert candidate["reason_code"] == "MY_CALLSIGN_MISMATCH"


def test_only_third_party_traces_are_rejected(tmp_path: Path) -> None:
    # The station's CQ and third-party RR73 only; no row of the own exchange.
    candidate, _ = run(
        tmp_path,
        (matching_record(),),
        alltxt="261125_123300 14.080 Rx FT4 0 0.3 1439 CQ JA2THEM\n"
        "261125_123330 14.080 Rx FT4 0 0.0 1481 JA2THEM JA3ELSE R-04\n"
        "261125_123400 14.080 Rx FT4 0 0.0 1481 JA3ELSE JA2THEM RR73\n",
    )

    assert candidate["classification"] == "REJECT"
    assert candidate["reason_code"] == "NO_LOG_RECORD"
    rows = [e for e in candidate["evidence"] if e["type"] == "COMMUNICATION_LOG"]
    assert len(rows) == 3
    assert not any(row["exchange"] for row in rows)


@pytest.mark.parametrize(
    "alltxt",
    [
        # Exchange stopped before RR73.
        "261125_123300 14.080 Rx FT4 -18 0.2 1785 JA1OWN JA2THEM 529 0001\n"
        "261125_123330 14.080 Tx FT4 0 0.0 2850 JA2THEM JA1OWN -18\n",
        # The station called the own station once.
        "261125_123330 14.080 Rx FT4 -5 0.0 2850 JA1OWN JA2THEM PM95\n",
    ],
)
def test_traces_without_rr73_are_held(tmp_path: Path, alltxt: str) -> None:
    candidate, _ = run(tmp_path, (matching_record(),), alltxt=alltxt)

    assert candidate["classification"] == "HOLD"
    assert candidate["reason_code"] == "COMMUNICATION_LOG_RR73_NOT_FOUND"
    assert candidate["proposed_action"] == "REVIEW_LATER"


def test_rr73_outside_tolerance_is_not_counted(tmp_path: Path) -> None:
    candidate, _ = run(
        tmp_path,
        (matching_record(),),
        alltxt="261125_125000 14.080 Rx FT4 -1 0.2 1445 JA1OWN JA2THEM RR73\n"
        "261125_123000 14.080 Rx FT4 -1 0.2 1445 CQ JA3ELSE PM95\n",
    )

    assert candidate["reason_code"] == "NO_LOG_RECORD"


def test_no_trace_in_covering_alltxt_is_rejected(tmp_path: Path) -> None:
    candidate, _ = run(
        tmp_path,
        (matching_record(),),
        alltxt="261125_120000 14.080 Rx FT4 -10 0.1 1234 CQ JA3ELSE PM95\n"
        "261125_130000 14.080 Rx FT4 -10 0.1 1234 JA1OWN JA3ELSE -10\n",
    )

    assert candidate["classification"] == "REJECT"
    assert candidate["reason_code"] == "NO_LOG_RECORD"
    assert candidate["proposed_action"] == "REJECT"


@pytest.mark.parametrize(
    "alltxt",
    [None, "261126_120000 14.080 Rx FT4 -10 0.1 1234 CQ JA3ELSE PM95\n"],
)
def test_no_trace_without_covering_alltxt_is_held(tmp_path: Path, alltxt) -> None:
    candidate, _ = run(tmp_path, (matching_record(),), alltxt=alltxt)

    assert candidate["classification"] == "HOLD"
    assert candidate["reason_code"] == "COMMUNICATION_LOG_NOT_COVERED"


def test_adif_match_is_not_overridden_by_rr73(tmp_path: Path) -> None:
    candidate, _ = run(
        tmp_path,
        (matching_record(),),
        adif=(matching_record(BAND="40m"),),
        alltxt="261125_123500 14.080 Rx FT4 -1 0.2 1445 JA1OWN JA2THEM RR73\n",
    )

    assert candidate["reason_code"] == "BAND_MISMATCH"
    assert any(e["type"] == "COMMUNICATION_LOG" for e in candidate["evidence"])


def test_own_calls_without_any_reply_are_rejected(tmp_path: Path) -> None:
    candidate, _ = run(
        tmp_path,
        (matching_record(),),
        alltxt="261125_123300 14.080 Tx FT4 0 0.0 2850 JA2THEM JA1OWN PM95\n"
        "20261125_123330.045(0)  Transmitting 14.080 MHz + 2601Hz  FT4:  "
        "JA2THEM JA1OWN PM95\n"
        "261125_123400 14.080 Rx FT4 0 0.0 1481 JA2THEM JA3ELSE R-04\n",
    )

    assert candidate["classification"] == "REJECT"
    assert candidate["reason_code"] == "COMMUNICATION_LOG_NO_REPLY"
    rows = [e for e in candidate["evidence"] if e["type"] == "COMMUNICATION_LOG"]
    assert [row["exchange"] for row in rows] == [True, True, False]
