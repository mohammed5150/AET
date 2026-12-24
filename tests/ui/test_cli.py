"""Tests for the CLI presentation boundary (SDS-002 §8.1, §12.4)."""

import json
from pathlib import Path

import pytest

from aet.core.errors import InfrastructureError
from aet.core.logging import AUDIT_LOG_FILE, DIAGNOSTIC_LOG_FILE
from aet.services.persistence import Repositories
from aet.services.sqlite import open_repositories
from aet.ui.cli import build_service, main, resolve_config


def test_run_command_writes_report_to_output(dxf_file: Path, capsys, monkeypatch):
    monkeypatch.chdir(dxf_file.parent)
    exit_code = main(["run", "--name", "Apron North", str(dxf_file)])
    captured = capsys.readouterr()
    assert exit_code == 0
    assert "Created project 'Apron North'" in captured.out
    assert "Stage interpretation: succeeded" in captured.out
    assert "Report written: " in captured.out
    written = dxf_file.parent / "output" / "apron-north" / "project-summary-v1.md"
    assert written.is_file()
    assert "# Project Report: Apron North" in written.read_text(encoding="utf-8")


def test_run_command_no_save_prints_report(dxf_file: Path, capsys):
    exit_code = main(["run", "--name", "Apron North", "--no-save", str(dxf_file)])
    captured = capsys.readouterr()
    assert exit_code == 0
    assert "# Project Report: Apron North" in captured.out
    assert "Report written:" not in captured.out


def test_run_command_fails_cleanly_on_unconvertible_dwg(tmp_path: Path, capsys):
    # Garbage DWG bytes: fails as INPUT_ERROR (no converter backend) or
    # PROCESSING_ERROR (backend rejects the corrupt file) per environment.
    drawing = tmp_path / "apron.dwg"
    drawing.write_bytes(b"binary dwg content")
    exit_code = main(["run", "--name", "Apron North", str(drawing)])
    captured = capsys.readouterr()
    assert exit_code == 1
    assert "error [" in captured.err


def test_run_command_translates_failures_for_users(tmp_path: Path, capsys):
    exit_code = main(["run", str(tmp_path / "missing.dwg")])
    captured = capsys.readouterr()
    assert exit_code == 1
    assert "error [INPUT_ERROR]" in captured.err
    assert "hint:" in captured.err


def test_version_command(capsys):
    assert main(["version"]) == 0
    assert capsys.readouterr().out.startswith("aet ")


def test_run_writes_diagnostic_and_audit_logs(dxf_file: Path, tmp_path: Path):
    log_dir = tmp_path / "run-logs"
    assert main(["--log-dir", str(log_dir), "run", str(dxf_file)]) == 0

    audit = [
        json.loads(line)
        for line in (log_dir / AUDIT_LOG_FILE).read_text(encoding="utf-8").splitlines()
        if line
    ]
    assert (log_dir / DIAGNOSTIC_LOG_FILE).exists()
    operations = {event.get("operation") for event in audit}
    assert "create-project" in operations
    assert "generate-report" in operations
    assert all(event["audit"] is True for event in audit)


def test_run_records_audit_events_in_the_audit_store(dxf_file: Path, capsys):
    service = build_service()
    project = service.create_project("Apron North").payload
    assert project is not None
    assert service.generate_report(project.project_id).success

    operations = {event.get("operation") for event in service.repositories.audit_events}
    assert "create-project" in operations
    assert "generate-report" in operations


def test_log_level_flag_overrides_the_environment(monkeypatch):
    monkeypatch.setenv("AET_LOG_LEVEL", "ERROR")
    args = _parse(["--log-level", "DEBUG", "version"])
    assert resolve_config(args).log_level == "DEBUG"


def test_environment_supplies_defaults_for_unset_flags(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("AET_LOG_LEVEL", "WARNING")
    monkeypatch.setenv("AET_DATA_DIR", str(tmp_path / "artifacts"))
    config = resolve_config(_parse(["version"]))
    assert config.log_level == "WARNING"
    assert config.data_dir == tmp_path / "artifacts"


def test_invalid_log_level_is_reported_without_a_traceback(capsys):
    assert main(["--log-level", "CHATTY", "version"]) == 1
    captured = capsys.readouterr()
    assert "error [INFRASTRUCTURE_ERROR]" in captured.err
    assert "hint:" in captured.err
    assert captured.out == ""


def test_unwritable_log_dir_is_reported_without_a_traceback(tmp_path: Path, capsys):
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("blocking file", encoding="utf-8")
    assert main(["--log-dir", str(blocker), "version"]) == 1
    assert "error [INFRASTRUCTURE_ERROR]" in capsys.readouterr().err


def _parse(argv: list[str]):
    from aet.ui.cli import build_parser

    return build_parser().parse_args(argv)


# -- SDS-013 §9.9: the store is selected by configuration -------------------


def test_without_a_database_nothing_is_written(dxf_file: Path, tmp_path: Path):
    assert main(["--log-dir", str(tmp_path / "lg"), "run", str(dxf_file)]) == 0
    assert not list(tmp_path.glob("*.db"))


def test_the_database_flag_persists_state_for_a_later_process(
    dxf_file: Path, tmp_path: Path, open_store
):
    database = tmp_path / "aet.db"
    exit_code = main(
        [
            "--log-dir",
            str(tmp_path / "lg"),
            "--database",
            str(database),
            "run",
            "--name",
            "Persisted",
            str(dxf_file),
        ]
    )
    assert exit_code == 0
    assert database.exists()

    # A fresh bundle stands in for the next invocation.
    repositories = open_store(database)
    assert [p.name for p in repositories.projects.list()] == ["Persisted"]
    assert repositories.snapshots.list()
    assert repositories.reports.list()
    assert repositories.audit_events


def test_the_database_environment_variable_selects_the_store(
    dxf_file: Path, tmp_path: Path, monkeypatch
):
    database = tmp_path / "from-env.db"
    monkeypatch.setenv("AET_DATABASE", str(database))
    assert resolve_config(_parse(["version"])).database == database
    assert main(["--log-dir", str(tmp_path / "lg"), "run", str(dxf_file)]) == 0
    assert database.exists()


def test_an_unusable_database_path_is_reported_without_a_traceback(
    dxf_file: Path, tmp_path: Path, capsys
):
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory", encoding="utf-8")
    exit_code = main(
        [
            "--log-dir",
            str(tmp_path / "lg"),
            "--database",
            str(blocker / "x.db"),
            "run",
            str(dxf_file),
        ]
    )
    assert exit_code == 1
    captured = capsys.readouterr()
    assert "error [INFRASTRUCTURE_ERROR]" in captured.err
    assert "hint:" in captured.err
    assert "Traceback" not in captured.err


def test_a_command_needing_no_store_ignores_an_unusable_database(
    tmp_path: Path, capsys
):
    # Opening the store lazily is deliberate: `version` has no use for it, so
    # a bad path should not stop it reporting the version.
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory", encoding="utf-8")
    exit_code = main(
        [
            "--log-dir",
            str(tmp_path / "lg"),
            "--database",
            str(blocker / "x.db"),
            "version",
        ]
    )
    assert exit_code == 0
    assert capsys.readouterr().out.startswith("aet ")


# -- SDS-015: stateful subcommands ------------------------------------------


def _db(tmp_path: Path) -> list[str]:
    return ["--log-dir", str(tmp_path / "lg"), "--database", str(tmp_path / "aet.db")]


def _registry(path: Path) -> Path:
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "Assets"
    sheet.append(["name", "assetClass", "mainArea", "utmZone", "utmE", "utmN"])
    sheet.append(["TCC1-01/001", "ADB-BI-GG-S-INSET-8IN-2x40W", "ST", "40 N", 1.0, 2.0])
    workbook.save(path)
    return path


def test_the_whole_workflow_runs_across_separate_invocations(
    dxf_file: Path, tmp_path: Path, capsys
):
    # Each main() call is a fresh service reading only what the last one wrote.
    assert main([*_db(tmp_path), "project", "create", "Taxiway Kilo"]) == 0
    assert "Taxiway Kilo" in capsys.readouterr().out

    assert main([*_db(tmp_path), "import", "Taxiway Kilo", str(dxf_file)]) == 0
    assert "Imported drawing" in capsys.readouterr().out

    assert main([*_db(tmp_path), "process", "Taxiway Kilo"]) == 0
    assert "Stage interpretation: succeeded" in capsys.readouterr().out

    assert main([*_db(tmp_path), "project", "list"]) == 0
    assert "Taxiway Kilo" in capsys.readouterr().out

    assert main([*_db(tmp_path), "report", "Taxiway Kilo"]) == 0
    assert "# Project Report: Taxiway Kilo" in capsys.readouterr().out


def test_a_registry_workbook_is_not_interpreted_as_a_drawing(
    dxf_file: Path, tmp_path: Path, capsys
):
    """Regression: `aet run` imported the registry after processing, so this
    never surfaced until import and process became separate commands."""
    registry = _registry(tmp_path / "assets.xlsx")
    assert main([*_db(tmp_path), "project", "create", "Kilo"]) == 0
    assert (
        main(
            [
                *_db(tmp_path),
                "import",
                "Kilo",
                str(dxf_file),
                "--registry",
                str(registry),
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert main([*_db(tmp_path), "process", "Kilo"]) == 0
    captured = capsys.readouterr()
    assert "Stage interpretation: succeeded" in captured.out
    assert "xlsx" not in captured.err


def test_a_project_with_only_a_registry_has_no_drawings_to_process(
    tmp_path: Path, capsys
):
    registry = _registry(tmp_path / "assets.xlsx")
    assert main([*_db(tmp_path), "project", "create", "Kilo"]) == 0
    assert main([*_db(tmp_path), "import", "Kilo", "--registry", str(registry)]) == 0
    capsys.readouterr()
    assert main([*_db(tmp_path), "process", "Kilo"]) == 1
    assert "no registered drawings" in capsys.readouterr().err


# -- SDS-015 §4: a stateful command needs somewhere to keep state -----------


@pytest.mark.parametrize(
    "argv",
    [
        ["project", "create", "Kilo"],
        ["project", "list"],
        ["import", "Kilo", "a.dxf"],
        ["process", "Kilo"],
        ["validate", "Kilo"],
        ["report", "Kilo"],
    ],
)
def test_stateful_commands_refuse_to_run_without_a_database(
    argv: list[str], tmp_path: Path, capsys
):
    exit_code = main(["--log-dir", str(tmp_path / "lg"), *argv])
    assert exit_code == 1
    captured = capsys.readouterr()
    assert "needs a database" in captured.err
    assert "--database" in captured.err


def test_run_still_works_without_a_database(dxf_file: Path, tmp_path: Path):
    # The one-shot pipeline keeps nothing, and says so in the hint above.
    assert main(["--log-dir", str(tmp_path / "lg"), "run", str(dxf_file)]) == 0


# -- SDS-015 §5: naming a project -------------------------------------------


def test_a_project_is_addressable_by_identifier_or_name(
    dxf_file: Path, tmp_path: Path, capsys
):
    assert main([*_db(tmp_path), "project", "create", "Taxiway Kilo"]) == 0
    identifier = capsys.readouterr().out.split()[0]
    assert main([*_db(tmp_path), "import", identifier, str(dxf_file)]) == 0
    assert main([*_db(tmp_path), "import", "Taxiway Kilo", str(dxf_file)]) == 0


def test_an_unknown_project_is_reported_with_a_hint(tmp_path: Path, capsys):
    assert main([*_db(tmp_path), "process", "Nonexistent"]) == 1
    captured = capsys.readouterr()
    assert "No project matches 'Nonexistent'" in captured.err
    assert "aet project list" in captured.err


def test_an_ambiguous_name_is_reported_rather_than_resolved(tmp_path: Path, capsys):
    # Names are not unique, so picking the first would silently act on the
    # wrong project.
    assert main([*_db(tmp_path), "project", "create", "Duplicate"]) == 0
    assert main([*_db(tmp_path), "project", "create", "Duplicate"]) == 0
    capsys.readouterr()
    assert main([*_db(tmp_path), "process", "Duplicate"]) == 1
    captured = capsys.readouterr()
    assert "matches 2 projects" in captured.err
    assert "Use the project identifier" in captured.err


# -- SDS-015 §7: validate signals findings through its exit status ----------


def test_validate_exits_two_when_a_rule_fails(dxf_file: Path, tmp_path: Path, capsys):
    assert main([*_db(tmp_path), "project", "create", "Kilo"]) == 0
    assert main([*_db(tmp_path), "import", "Kilo", str(dxf_file)]) == 0
    assert main([*_db(tmp_path), "process", "Kilo"]) == 0
    capsys.readouterr()
    # The fixture drawing has an empty layer, so a rule fails.
    assert main([*_db(tmp_path), "validate", "Kilo"]) == 2
    assert "failed" in capsys.readouterr().out


def test_validate_exits_zero_when_every_rule_passes(tmp_path: Path, capsys):
    assert main([*_db(tmp_path), "project", "create", "Empty"]) == 0
    capsys.readouterr()
    assert main([*_db(tmp_path), "validate", "Empty"]) == 0


@pytest.mark.parametrize("fails", [False, True])
def test_a_command_releases_its_store(tmp_path: Path, monkeypatch, fails: bool):
    """The database is closed after a command, whether or not it succeeds."""
    opened: list[Repositories] = []

    def recording_open(database: Path) -> Repositories:
        opened.append(open_repositories(database))
        return opened[-1]

    monkeypatch.setattr("aet.ui.cli.open_repositories", recording_open)
    command = ["process", "absent"] if fails else ["project", "create", "Kilo"]
    options = ["--log-dir", str(tmp_path / "lg"), "--database", str(tmp_path / "a.db")]
    assert main([*options, *command]) == (1 if fails else 0)
    with pytest.raises(InfrastructureError):
        opened[0].projects.list()
