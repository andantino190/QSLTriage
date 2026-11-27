from pathlib import Path

import pytest

from qsltriage import check as check_module
from qsltriage import fetch as fetch_module
from qsltriage import main
from qsltriage.check import CheckError
from qsltriage.fetch import FetchError


def test_fetch_cli_prompts_for_password_without_argument(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    received = {}

    def fake_fetch(username, password, **kwargs):
        received.update(username=username, password=password, **kwargs)
        return fetch_module.FetchResult(empty=True, records=0, warnings=())

    monkeypatch.setattr("qsltriage.fetch.fetch_and_save", fake_fetch)
    monkeypatch.setattr("qsltriage.getpass.getpass", lambda prompt: "hidden-value")

    main(["fetch", "JA1OWN", "--output-dir", str(tmp_path)])

    output = capsys.readouterr().out
    assert "hidden-value" not in output
    assert received["username"] == "JA1OWN"
    assert received["password"] == "hidden-value"
    assert received["output_dir"] == tmp_path


def test_fetch_cli_does_not_print_exception_details(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail_fetch(*args, **kwargs):
        raise FetchError("request failed")

    monkeypatch.setattr("qsltriage.fetch.fetch_and_save", fail_fetch)
    monkeypatch.setattr("qsltriage.getpass.getpass", lambda prompt: "hidden-value")

    with pytest.raises(SystemExit) as error:
        main(["fetch", "JA1OWN"])

    assert error.value.code == 1
    output = capsys.readouterr().err
    assert "hidden-value" not in output
    assert "request failed" in output


def test_check_cli_passes_input_config_and_output_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    inbox = tmp_path / "inbox.adi"
    config = tmp_path / "config.yaml"
    output_dir = tmp_path / "output"
    candidate_path = output_dir / "candidates.json"
    adif_path = output_dir / "matched.adi"
    received = {}

    def fake_check(inbox_path, config_path, requested_output_dir):
        received.update(
            inbox=inbox_path,
            config=config_path,
            output_dir=requested_output_dir,
        )
        return check_module.CheckResult(candidate_path, adif_path, 3, ())

    monkeypatch.setattr("qsltriage.check.run_check", fake_check)

    main(
        ["check", str(inbox), "--config", str(config), "--output-dir", str(output_dir)]
    )

    assert received == {"inbox": inbox, "config": config, "output_dir": output_dir}
    output = capsys.readouterr().out
    assert str(candidate_path) in output
    assert str(adif_path) in output


def test_check_cli_prints_safe_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail_check(*args, **kwargs):
        raise CheckError("invalid configuration")

    monkeypatch.setattr("qsltriage.check.run_check", fail_check)

    with pytest.raises(SystemExit) as error:
        main(["check", str(tmp_path / "inbox.adi")])

    assert error.value.code == 1
    assert "invalid configuration" in capsys.readouterr().err
