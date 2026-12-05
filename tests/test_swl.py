"""SWL report matching with own transmissions (synthetic callsigns only)."""

import pytest
from test_check import matching_record
from test_rr73_suffix import run

from qsltriage.check import SWL_MESSAGE_CQ, SWL_MESSAGE_QSO


def swl_card(message: str, **overrides: str) -> bytes:
    fields = {
        "CALL": "XX-01-234",
        "APP_EQSL_SWL": "Y",
        "QSLMSG": message,
        "TIME_ON": "1234",
        "SUBMODE": "",
        "MODE": "FT8",
    }
    fields.update(overrides)
    return matching_record(**fields)


OWN_QSO = (
    "261125_123100 14.074 Tx FT8 0 0.0 2696 JA2THEM JA1OWN PM95\n"
    "261125_123115 14.074 Rx FT8 -5 0.5 1855 JA1OWN JA2THEM -14\n"
    "261125_123130 14.074 Tx FT8 0 0.0 2696 JA2THEM JA1OWN R-05\n"
    "261125_123145 14.074 Rx FT8 -7 0.5 1855 JA1OWN JA2THEM RR73\n"
)


def test_swl_naming_the_own_partner_gets_a_reply_text(tmp_path) -> None:
    candidate, _ = run(tmp_path, (swl_card("ja2them"),), alltxt=OWN_QSO)

    assert candidate["classification"] == "ACCEPT"
    assert candidate["reason_code"] == "SWL_MATCH"
    assert candidate["proposed_action"] == "CONFIRM_SWL"
    assert candidate["swl_message"] == SWL_MESSAGE_QSO.format(call="JA2THEM")
    assert candidate["swl_message"] == (
        "TNX for your SWL report. Confirmed QSO with JA2THEM. 73"
    )
    assert candidate["adif_record"] is None
    rows = [e for e in candidate["evidence"] if e["type"] == "COMMUNICATION_LOG"]
    assert len(rows) == 4


def test_swl_partner_with_suffix_difference_still_matches(tmp_path) -> None:
    candidate, _ = run(tmp_path, (swl_card("heard JA2THEM/P tnx"),), alltxt=OWN_QSO)

    assert candidate["swl_message"] == SWL_MESSAGE_QSO.format(call="JA2THEM")


def test_swl_naming_cq_while_calling_cq_gets_cq_text(tmp_path) -> None:
    candidate, _ = run(
        tmp_path,
        (swl_card("CQ"),),
        alltxt="20261125_123300.045(0)  Transmitting 14.074 MHz + 2601Hz  FT8:  "
        "CQ JA1OWN PM95\n",
    )

    assert candidate["proposed_action"] == "CONFIRM_SWL"
    assert candidate["swl_message"] == SWL_MESSAGE_CQ


@pytest.mark.parametrize(
    ("message", "alltxt", "code"),
    [
        ("JA3ELSE", OWN_QSO, "SWL_NOT_MATCHED"),
        ("CQ", OWN_QSO, "SWL_NOT_MATCHED"),
        (
            "JA2THEM JA3ELSE",
            OWN_QSO + "261125_123300 14.074 Tx FT8 0 0.0 2696 JA3ELSE JA1OWN PM95\n",
            "SWL_MULTIPLE_MATCHES",
        ),
        (
            "JA2THEM",
            "261125_123100 14.074 Rx FT8 -5 0.5 1855 JA2THEM JA3ELSE -14\n",
            "SWL_NO_OWN_TRANSMISSION",
        ),
        (
            "JA2THEM",
            "261125_130000 14.074 Tx FT8 0 0.0 2696 JA2THEM JA1OWN PM95\n",
            "SWL_NO_OWN_TRANSMISSION",
        ),
    ],
)
def test_unmatched_swl_reports_are_held(tmp_path, message, alltxt, code) -> None:
    candidate, _ = run(tmp_path, (swl_card(message),), alltxt=alltxt)

    assert candidate["classification"] == "HOLD"
    assert candidate["reason_code"] == code
    assert candidate["swl_message"] is None


def test_regular_cards_have_no_swl_message(tmp_path) -> None:
    candidate, _ = run(tmp_path, (matching_record(),), alltxt=OWN_QSO)

    assert candidate["swl_message"] is None
