import base64
import json
import subprocess
import sys
from pathlib import Path

import pytest

from qsltriage import check as check_module
from qsltriage.check import CheckError, parse_adif, run_check


def record(**fields: str) -> bytes:
    result = bytearray()
    for name, value in fields.items():
        encoded = value.encode("utf-8")
        result.extend(f"<{name}:{len(encoded)}>".encode("ascii"))
        result.extend(encoded)
    result.extend(b"<EOR>")
    return bytes(result)


def document(*records: bytes, header: bytes = b"") -> bytes:
    return b"ADIF Export\n" + header + b"<EOH>\r\n" + b"\r\n".join(records) + b"\r\n"


def matching_record(**overrides: str) -> bytes:
    fields = {
        "CALL": "JA2THEM",
        "STATION_CALLSIGN": "JA1OWN",
        "QSO_DATE": "20261125",
        "TIME_ON": "123456",
        "BAND": "20m",
        "MODE": "MFSK",
        "SUBMODE": "FT4",
        "RST_SENT": "+05",
        "RST_RCVD": "-08",
    }
    fields.update(overrides)
    return record(**fields)


def write_config(tmp_path: Path, *sources: Path) -> Path:
    config = tmp_path / "config.yaml"
    source_lines = "\n".join(f'  - path: "{source}"' for source in sources)
    config.write_text(
        f"tolerance_minutes: 10\nlog_sources:\n{source_lines}\n", encoding="utf-8"
    )
    return config


def test_parser_warns_and_continues_after_malformed_record() -> None:
    first = matching_record()
    second = matching_record(CALL="JA3NEXT", TIME_ON="124000")
    parsed = parse_adif(document(first, b"<CALL:not-a-length>broken<EOR>", second))

    assert len(parsed.records) == 2
    assert parsed.records[0].raw == first
    assert parsed.records[1].raw == second
    assert parsed.records[0].fields["CALL"] == "JA2THEM"
    assert any("record 2" in warning for warning in parsed.warnings)


def test_parser_preserves_fields_separated_by_newlines() -> None:
    raw = matching_record().replace(b"<STATION_CALLSIGN", b"\r\n<STATION_CALLSIGN")

    parsed = parse_adif(document(raw))

    assert parsed.records[0].raw == raw
    assert parsed.records[0].fields["STATION_CALLSIGN"] == "JA1OWN"
    assert parsed.warnings == ()


def test_check_writes_candidate_json_and_exact_matched_adif(
    tmp_path: Path,
) -> None:
    inbox_record = matching_record(QSLMSG="Thank you")
    inbox = tmp_path / "inbox.adi"
    inbox.write_bytes(document(inbox_record, header=b"Received eQSLs for JA1OWN\n"))
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    source_record = matching_record()
    source = log_dir / "wsjtx_log.adi"
    source.write_bytes(document(source_record, header=b"<ADIF_VER:5>3.1.4\n"))
    (log_dir / "ALL.TXT").write_text(
        "261125_123456 14.074 Rx FT4 -10 0.1 1234 JA2THEM RR73\n",
        encoding="ascii",
    )
    output_dir = tmp_path / "output"

    result = run_check(inbox, write_config(tmp_path, log_dir), output_dir)

    candidates = json.loads(result.candidate_path.read_text(encoding="utf-8"))
    assert candidates["schema_version"] == 2
    assert candidates["candidates"][0]["classification"] == "ACCEPT"
    assert candidates["candidates"][0]["inbox"]["QSLMSG"] == "Thank you"
    assert any(
        item["type"] == "COMMUNICATION_LOG"
        for item in candidates["candidates"][0]["evidence"]
    )
    candidate = candidates["candidates"][0]
    assert base64.b64decode(candidate["adif_record"]["base64"]) == source_record
    assert candidate["review"] == {
        "reviewed": False,
        "classification": "ACCEPT",
        "export_adif": True,
        "memo": "",
    }
    assert not list(output_dir.glob("*.adi"))
    assert source.read_bytes() == document(source_record, header=b"<ADIF_VER:5>3.1.4\n")


def test_check_searches_local_and_multiple_remote_sources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inbox_records = (
        matching_record(CALL="JA2LOCAL"),
        matching_record(CALL="JA2FIRST", TIME_ON="124000"),
        matching_record(CALL="JA2SECOND", TIME_ON="125000"),
    )
    inbox = tmp_path / "inbox.adi"
    inbox.write_bytes(document(*inbox_records, header=b"Received eQSLs for JA1OWN\n"))

    local_source = tmp_path / "local JTDX"
    local_source.mkdir()
    local_record = matching_record(CALL="JA2LOCAL")
    (local_source / "wsjtx_log.adi").write_bytes(document(local_record))

    remote_records = {
        ("mac-logs", "/remote/WSJT-X/wsjtx_log.adi"): matching_record(
            CALL="JA2FIRST", TIME_ON="124000"
        ),
        ("linux-logs", "/remote/JTDX with spaces/wsjtx_log.adi"): matching_record(
            CALL="JA2SECOND", TIME_ON="125000"
        ),
    }
    remote_directories = []

    def fake_remote_command(host, script, path, *arguments):
        if script == check_module.REMOTE_LIST_SCRIPT:
            remote_directories.append((host, path))
            source_path = f"{path}/wsjtx_log.adi"
            return subprocess.CompletedProcess(
                [], 0, json.dumps([{"kind": "ADIF", "path": source_path}]).encode(), b""
            )
        return subprocess.CompletedProcess(
            [], 0, document(remote_records[(host, path)]), b""
        )

    monkeypatch.setattr(check_module, "_remote_command", fake_remote_command)
    config = tmp_path / "config.yaml"
    config.write_text(
        "tolerance_minutes: 10\n"
        "log_sources:\n"
        f'  - path: "{local_source}"\n'
        '  - host: mac-logs\n    path: "/remote/WSJT-X"\n'
        '  - host: linux-logs\n    path: "/remote/JTDX with spaces"\n',
        encoding="utf-8",
    )

    result = run_check(inbox, config, tmp_path / "output")

    candidates = json.loads(result.candidate_path.read_text(encoding="utf-8"))
    assert [item["classification"] for item in candidates["candidates"]] == [
        "ACCEPT",
        "ACCEPT",
        "ACCEPT",
    ]
    assert remote_directories == [
        ("mac-logs", "/remote/WSJT-X"),
        ("linux-logs", "/remote/JTDX with spaces"),
    ]
    exported = [
        base64.b64decode(item["adif_record"]["base64"])
        for item in candidates["candidates"]
    ]
    assert exported == [
        local_record,
        remote_records[("mac-logs", "/remote/WSJT-X/wsjtx_log.adi")],
        remote_records[("linux-logs", "/remote/JTDX with spaces/wsjtx_log.adi")],
    ]


def test_check_searches_alltxt_filenames_locally_and_remotely(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inbox = tmp_path / "inbox.adi"
    inbox.write_bytes(
        document(
            matching_record(QSO_DATE="20260101", TIME_ON="120000"),
            header=b"Received eQSLs for JA1OWN\n",
        )
    )

    local_source = tmp_path / "local logs"
    local_source.mkdir()
    (local_source / "wsjtx_log.adi").write_bytes(
        document(matching_record(CALL="JA2OTHER"))
    )
    (local_source / "ALL.TXT").write_text(
        "260101_120000 14.074 Rx FT8 -10 0.1 1234 CQ JA2THEM FN42\n",
        encoding="ascii",
    )
    (local_source / "202601_ALL.TXT").write_text(
        "20260101_120005 -12 0.1 1234 ~ CQ JA2THEM FN42\n",
        encoding="ascii",
    )
    (local_source / "2026-01-ALL.TXT").write_text(
        "260101_120001 14.074 Tx FT8 0 0.0 1234 JA2THEM RR73\n",
        encoding="ascii",
    )
    (local_source / "20260101_ALL.TXT").write_text(
        "260101_120000 14.074 Rx FT8 -10 0.1 1234 CQ JA2THEM FN42\n",
        encoding="ascii",
    )

    symlink_source = tmp_path / "symlink logs"
    symlink_source.mkdir()
    target = tmp_path / "target.txt"
    target.write_text(
        "260101_120000 14.074 Rx FT8 -10 0.1 1234 CQ JA2THEM FN42\n",
        encoding="ascii",
    )
    (symlink_source / "ALL.TXT").symlink_to(target)

    remote_data = (
        b"20260101_120008.000(0) Transmitting 14.074 MHz + 1234Hz FT8: JA2THEM RR73\n"
    )
    remote_calls = []

    def fake_remote_command(host, script, path, *arguments):
        remote_calls.append((host, script, path))
        if script == check_module.REMOTE_LIST_SCRIPT:
            return subprocess.CompletedProcess(
                [],
                0,
                json.dumps(
                    [{"kind": "COMMUNICATION_LOG", "path": f"{path}/ALL.TXT"}]
                ).encode(),
                b"",
            )
        return subprocess.CompletedProcess([], 0, remote_data, b"")

    monkeypatch.setattr(check_module, "_remote_command", fake_remote_command)
    config = tmp_path / "config.yaml"
    config.write_text(
        "tolerance_minutes: 10\n"
        "log_sources:\n"
        f'  - path: "{local_source}"\n'
        f'  - path: "{symlink_source}"\n'
        '  - host: mac-logs\n    path: "/remote/JTDX"\n',
        encoding="utf-8",
    )

    result = run_check(inbox, config, tmp_path / "output")

    candidate = json.loads(result.candidate_path.read_text(encoding="utf-8"))[
        "candidates"
    ][0]
    communication_evidence = [
        item for item in candidate["evidence"] if item["type"] == "COMMUNICATION_LOG"
    ]
    # Only the station's CQ and RR73 to someone else: no own exchange.
    assert candidate["classification"] == "REJECT"
    assert candidate["reason_code"] == "NO_LOG_RECORD"
    assert {item["file"] for item in communication_evidence} == {
        "ALL.TXT",
        "202601_ALL.TXT",
        "2026-01-ALL.TXT",
    }
    assert len(communication_evidence) == 4
    assert all(item["line_number"] == 1 for item in communication_evidence)
    assert any("symbolic link" in warning for warning in result.warnings)
    assert [call[0] for call in remote_calls] == ["mac-logs", "mac-logs"]


def test_config_example_lists_local_and_all_specified_remote_sources() -> None:
    config_path = Path(__file__).parents[1] / "config.yaml.example"

    tolerance, sources = check_module._load_config(config_path)

    assert tolerance == 10
    assert [(source.host, source.path) for source in sources] == [
        (None, "~/Library/Application Support/JTDX"),
        ("mac-logs", "/Users/your-mac-user/Library/Application Support/WSJT-X"),
        ("mac-logs", "/Users/your-mac-user/Library/Application Support/WS"),
        ("mac-logs", "/Users/your-mac-user/Library/Application Support/JTDX"),
        (
            "mac-logs",
            "/Users/your-mac-user/Library/Application Support/JTDX - profile-a",
        ),
        (
            "mac-logs",
            "/Users/your-mac-user/Library/Application Support/JTDX - profile-b",
        ),
        (
            "mac-logs",
            "/Users/your-mac-user/Library/Application Support/JTDX - profile-c",
        ),
        ("linux-logs", "/home/your-linux-user/.local/share/JTDX"),
        ("linux-logs", "/home/your-linux-user/.local/share/WSJT-X"),
    ]


def test_remote_list_script_finds_supported_files_and_skips_links(
    tmp_path: Path,
) -> None:
    remote_source = tmp_path / "remote logs"
    remote_source.mkdir()
    for name in (
        "wsjtx_log.adi",
        "ALL.TXT",
        "202601_ALL.TXT",
        "2026-01-ALL.TXT",
        "20260101_ALL.TXT",
    ):
        (remote_source / name).write_bytes(b"")
    target = tmp_path / "target.txt"
    target.write_bytes(b"")
    (remote_source / "202602_ALL.TXT").symlink_to(target)

    result = subprocess.run(
        [sys.executable, "-c", check_module.REMOTE_LIST_SCRIPT, str(remote_source)],
        capture_output=True,
        check=False,
        timeout=30,
    )

    entries = json.loads(result.stdout)
    assert result.returncode == 0
    assert {(entry["kind"], Path(entry["path"]).name) for entry in entries} == {
        ("ADIF", "wsjtx_log.adi"),
        ("COMMUNICATION_LOG", "ALL.TXT"),
        ("COMMUNICATION_LOG", "202601_ALL.TXT"),
        ("COMMUNICATION_LOG", "2026-01-ALL.TXT"),
        ("SYMLINK", "202602_ALL.TXT"),
    }


def test_remote_communication_read_failure_does_not_write_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inbox = tmp_path / "inbox.adi"
    inbox.write_bytes(
        document(matching_record(), header=b"Received eQSLs for JA1OWN\n")
    )
    config = tmp_path / "config.yaml"
    config.write_text(
        'log_sources:\n  - host: mac-logs\n    path: "/remote/logs"\n',
        encoding="utf-8",
    )
    output_dir = tmp_path / "output"

    def fail_remote_read(host, script, path, *arguments):
        if script == check_module.REMOTE_LIST_SCRIPT:
            return subprocess.CompletedProcess(
                [],
                0,
                json.dumps(
                    [{"kind": "COMMUNICATION_LOG", "path": f"{path}/ALL.TXT"}]
                ).encode(),
                b"",
            )
        return subprocess.CompletedProcess([], 255, b"", b"private detail")

    monkeypatch.setattr(check_module, "_remote_command", fail_remote_read)

    with pytest.raises(CheckError, match="mac-logs:/remote/logs") as error:
        run_check(inbox, config, output_dir)

    assert "private detail" not in str(error.value)
    assert not output_dir.exists()


def test_later_source_failure_does_not_write_partial_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inbox = tmp_path / "inbox.adi"
    inbox.write_bytes(
        document(matching_record(), header=b"Received eQSLs for JA1OWN\n")
    )
    local_source = tmp_path / "logs"
    local_source.mkdir()
    (local_source / "wsjtx_log.adi").write_bytes(document(matching_record()))
    config = tmp_path / "config.yaml"
    config.write_text(
        "log_sources:\n"
        f'  - path: "{local_source}"\n'
        '  - host: mac-logs\n    path: "/offline"\n',
        encoding="utf-8",
    )
    output_dir = tmp_path / "output"

    def fail_remote_command(*arguments, **kwargs):
        return subprocess.CompletedProcess(arguments, 255, b"", b"private detail")

    monkeypatch.setattr(check_module, "_remote_command", fail_remote_command)

    with pytest.raises(CheckError, match="mac-logs:/offline") as error:
        run_check(inbox, config, output_dir)

    assert "private detail" not in str(error.value)
    assert not output_dir.exists()


def test_ambiguous_match_is_hold_and_does_not_export_adif(tmp_path: Path) -> None:
    inbox = tmp_path / "inbox.adi"
    inbox.write_bytes(
        document(matching_record(), header=b"Received eQSLs for JA1OWN\n")
    )
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    (log_dir / "wsjtx_log.adi").write_bytes(
        document(matching_record(), matching_record(), header=b"<ADIF_VER:5>3.1.4\n")
    )

    result = run_check(inbox, write_config(tmp_path, log_dir), tmp_path / "output")

    candidates = json.loads(result.candidate_path.read_text(encoding="utf-8"))
    assert candidates["candidates"][0]["classification"] == "HOLD"
    assert candidates["candidates"][0]["reason_code"] == "MULTIPLE_LOG_MATCHES"
    assert all(c["adif_record"] is None for c in candidates["candidates"])


def test_multiple_inbox_items_do_not_duplicate_one_log_record(
    tmp_path: Path,
) -> None:
    inbox = tmp_path / "inbox.adi"
    inbox.write_bytes(
        document(
            matching_record(), matching_record(), header=b"Received eQSLs for JA1OWN\n"
        )
    )
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    (log_dir / "wsjtx_log.adi").write_bytes(document(matching_record()))

    result = run_check(inbox, write_config(tmp_path, log_dir), tmp_path / "output")

    candidates = json.loads(result.candidate_path.read_text(encoding="utf-8"))
    assert [candidate["classification"] for candidate in candidates["candidates"]] == [
        "HOLD",
        "HOLD",
    ]
    assert all(
        candidate["reason_code"] == "LOG_RECORD_REUSED"
        for candidate in candidates["candidates"]
    )
    assert all(c["adif_record"] is None for c in candidates["candidates"])


def test_symlinked_adif_is_not_followed(tmp_path: Path) -> None:
    inbox = tmp_path / "inbox.adi"
    inbox.write_bytes(
        document(matching_record(), header=b"Received eQSLs for JA1OWN\n")
    )
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    target = tmp_path / "target.adi"
    target.write_bytes(document(matching_record()))
    (log_dir / "wsjtx_log.adi").symlink_to(target)

    result = run_check(inbox, write_config(tmp_path, log_dir), tmp_path / "output")

    candidates = json.loads(result.candidate_path.read_text(encoding="utf-8"))
    assert candidates["candidates"][0]["classification"] == "HOLD"
    assert all(c["adif_record"] is None for c in candidates["candidates"])
    assert any("symbolic link" in warning for warning in result.warnings)


def test_invalid_config_fails_with_safe_error(tmp_path: Path) -> None:
    config = tmp_path / "config.yaml"
    config.write_text("tolerance_minutes: true\nlog_sources: []\n", encoding="utf-8")

    with pytest.raises(CheckError, match="tolerance_minutes"):
        run_check(tmp_path / "inbox.adi", config, tmp_path / "output")


def test_missing_log_station_callsign_stays_on_hold(tmp_path: Path) -> None:
    inbox = tmp_path / "inbox.adi"
    inbox.write_bytes(
        document(matching_record(), header=b"Received eQSLs for JA1OWN\n")
    )
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    (log_dir / "wsjtx_log.adi").write_bytes(
        document(matching_record(STATION_CALLSIGN=""))
    )

    result = run_check(inbox, write_config(tmp_path, log_dir), tmp_path / "output")

    candidates = json.loads(result.candidate_path.read_text(encoding="utf-8"))
    assert candidates["candidates"][0]["classification"] == "HOLD"
    assert candidates["candidates"][0]["reason_code"] == "LOG_STATION_CALLSIGN_MISSING"
    assert all(c["adif_record"] is None for c in candidates["candidates"])


def test_yaml_python_object_tags_are_rejected_safely(tmp_path: Path) -> None:
    config = tmp_path / "config.yaml"
    config.write_text(
        "log_sources: !!python/object/apply:os.system ['false']\n", encoding="utf-8"
    )
    inbox = tmp_path / "inbox.adi"
    inbox.write_bytes(document(matching_record()))

    with pytest.raises(CheckError, match="YAML check configuration"):
        run_check(inbox, config, tmp_path / "output")


def test_remote_ssh_failure_does_not_expose_details(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = {}

    def fake_run(arguments, **kwargs):
        captured["arguments"] = arguments
        return subprocess.CompletedProcess(
            arguments, 255, b"", b"private remote detail"
        )

    monkeypatch.setattr(check_module.subprocess, "run", fake_run)

    with pytest.raises(CheckError, match="remote ADIF source over SSH") as error:
        check_module._read_remote_file("mac-logs", "/path/with space/wsjtx_log.adi")

    assert "private remote detail" not in str(error.value)
    assert "'/path/with space/wsjtx_log.adi'" in captured["arguments"][-1]
