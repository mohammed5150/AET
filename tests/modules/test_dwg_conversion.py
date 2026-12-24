"""Tests for SDS-006: DWG conversion adapter and interpreter."""

import shutil
import subprocess
from pathlib import Path

import ezdxf
import pytest

from aet.core.errors import InputError, ProcessingError
from aet.models.project import SourceInput
from aet.modules.drawing_engine import (
    DrawingEngine,
    DwgConversionInterpreter,
    DwgConverter,
    InterpreterRegistry,
    LibreDwgConverter,
    OdaFileConverter,
    default_registry,
)


class FakeConverter:
    """Produces a small real DXF, standing in for an external tool."""

    name = "fake"

    def __init__(self, available: bool = True):
        self._available = available
        self.calls = 0

    def available(self) -> bool:
        return self._available

    def convert(self, dwg_path: Path, output_dir: Path) -> Path:
        self.calls += 1
        produced = output_dir / f"{dwg_path.stem}.dxf"
        document = ezdxf.new("R2010")
        document.layers.add("AGL-EDGE")
        document.modelspace().add_line((0, 0), (5, 0), dxfattribs={"layer": "AGL-EDGE"})
        document.saveas(produced)
        return produced


class ExplodingConverter:
    name = "exploding"

    def available(self) -> bool:
        return True

    def convert(self, dwg_path: Path, output_dir: Path) -> Path:
        raise ProcessingError("converter crashed mid-run")


def _dwg_source(tmp_path: Path, name: str = "apron.dwg") -> SourceInput:
    path = tmp_path / name
    path.write_bytes(b"pretend dwg bytes")
    return SourceInput(
        project_id="p1",
        path=str(path),
        file_hash="dwg-hash",
        file_format="dwg",
    )


def test_conversion_delegates_and_restores_dwg_provenance(tmp_path: Path):
    source = _dwg_source(tmp_path)
    interpreter = DwgConversionInterpreter(converters=[FakeConverter()])
    snapshot = interpreter.interpret(source)
    assert len(snapshot.entities) == 1
    assert snapshot.entities[0].layer == "AGL-EDGE"
    assert snapshot.metadata["source_path"] == source.path
    assert snapshot.metadata["source_hash"] == "dwg-hash"
    assert snapshot.metadata["converter"] == "fake"
    assert snapshot.metadata["dxf_version"] == "AC1024"


def test_no_backend_fails_with_install_remediation(tmp_path: Path):
    interpreter = DwgConversionInterpreter(converters=[])
    with pytest.raises(InputError) as excinfo:
        interpreter.interpret(_dwg_source(tmp_path))
    assert "convert the file to DXF manually" in (excinfo.value.remediation or "")


def test_backend_chain_skips_unavailable(tmp_path: Path):
    unavailable = FakeConverter(available=False)
    fallback = FakeConverter()
    interpreter = DwgConversionInterpreter(converters=[unavailable, fallback])
    interpreter.interpret(_dwg_source(tmp_path))
    assert unavailable.calls == 0
    assert fallback.calls == 1


def test_converter_failure_becomes_processing_error_outcome(tmp_path: Path):
    registry = InterpreterRegistry()
    registry.register(
        "dwg", DwgConversionInterpreter(converters=[ExplodingConverter()])
    )
    engine = DrawingEngine(registry=registry)
    outcome = engine.normalize(_dwg_source(tmp_path), correlation_id="c1")
    assert not outcome.success
    assert outcome.error_code == "PROCESSING_ERROR"
    assert "converter crashed" in outcome.message


def test_default_registry_covers_dwg():
    assert default_registry().formats() == ["dwg", "dxf"]


def _stub(path: Path, body: str) -> Path:
    """An executable shell script standing in for a converter binary."""
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def _libredwg_stub(tmp_path: Path, dxf_file: Path, extra: str = "") -> Path:
    # Called as: dwg2dxf -o <out.dxf> <in.dwg>
    return _stub(tmp_path / "dwg2dxf", f'cp "{dxf_file}" "$2"\n{extra}')


def test_libredwg_warnings_do_not_reject_a_drawing(
    tmp_path: Path, dxf_file: Path, monkeypatch
):
    stub = _libredwg_stub(tmp_path, dxf_file, "echo 'Warning: Unknown HEADER' >&2")
    monkeypatch.setenv("DWG2DXF", str(stub))
    interpreter = DwgConversionInterpreter(converters=[LibreDwgConverter()])
    snapshot = interpreter.interpret(_dwg_source(tmp_path))
    assert len(snapshot.entities) == 1
    assert snapshot.metadata["converter"] == "libredwg"


def test_libredwg_errors_reject_the_drawing_despite_exit_zero(
    tmp_path: Path, dxf_file: Path, monkeypatch
):
    # 0xFF is not valid UTF-8: diagnostics may quote any legacy code page.
    extra = "printf 'ERROR: Invalid class 500\\nERROR: bad \\377 text\\n' >&2"
    stub = _libredwg_stub(tmp_path, dxf_file, extra)
    monkeypatch.setenv("DWG2DXF", str(stub))
    registry = InterpreterRegistry()
    registry.register("dwg", DwgConversionInterpreter(converters=[LibreDwgConverter()]))
    outcome = DrawingEngine(registry=registry).normalize(
        _dwg_source(tmp_path), correlation_id="c1"
    )
    assert not outcome.success
    assert outcome.error_code == "INPUT_ERROR"
    assert "2 error(s)" in outcome.message
    assert "Invalid class 500" in outcome.message
    assert "RECOVER" in (outcome.remediation or "")


@pytest.mark.parametrize(
    ("variable", "converter"),
    [("DWG2DXF", LibreDwgConverter()), ("ODA_FILE_CONVERTER", OdaFileConverter())],
)
@pytest.mark.parametrize(
    ("body", "expected"),
    [("echo broken >&2; exit 3", "exit 3"), ("exit 0", "produced no DXF")],
)
def test_backend_execution_failures_are_processing_errors(
    tmp_path: Path,
    monkeypatch,
    variable: str,
    converter: DwgConverter,
    body: str,
    expected: str,
):
    monkeypatch.setenv(variable, str(_stub(tmp_path / "tool", body)))
    with pytest.raises(ProcessingError, match=expected):
        converter.convert(Path(_dwg_source(tmp_path).path), tmp_path / "out")


def test_libredwg_preview_errors_do_not_reject_a_drawing(
    tmp_path: Path, dxf_file: Path, monkeypatch
):
    """An unreadable thumbnail is not a damaged drawing."""
    extra = """cat >&2 <<'END'
ERROR: Skip section AcDb:Preview with max decompression size 0x81c0 > 0x7fff
ERROR: Invalid section AcDb:Preview count or max decompression size. Sections: 1
ERROR: Failed to read uncompressed Preview section
END"""
    monkeypatch.setenv("DWG2DXF", str(_libredwg_stub(tmp_path, dxf_file, extra)))
    interpreter = DwgConversionInterpreter(converters=[LibreDwgConverter()])
    assert len(interpreter.interpret(_dwg_source(tmp_path)).entities) == 1


@pytest.mark.parametrize("writes_dxf", [False, True])
def test_oda_error_report_rejects_the_drawing_despite_exit_zero(
    tmp_path: Path, dxf_file: Path, monkeypatch, writes_dxf: bool
):
    body = 'echo "OdError: .dwg file needs recovery" > "$2/drawing.dxf.err"'
    if writes_dxf:
        body += f'\ncp "{dxf_file}" "$2/drawing.dxf"'
    monkeypatch.setenv("ODA_FILE_CONVERTER", str(_stub(tmp_path / "oda", body)))
    interpreter = DwgConversionInterpreter(converters=[OdaFileConverter()])
    with pytest.raises(InputError, match="needs recovery") as excinfo:
        interpreter.interpret(_dwg_source(tmp_path))
    assert "RECOVER" in (excinfo.value.remediation or "")


@pytest.mark.parametrize("name", ["apron.dwg", "PLAN [REV-A].dwg", "A;B.DWG"])
def test_oda_backend_stages_the_input_and_returns_the_dxf(
    tmp_path: Path, dxf_file: Path, monkeypatch, name: str
):
    """The filter argument must match whatever the drawing is called."""
    # Called as: ODAFileConverter <in> <out> <version> DXF 0 1 <filter>
    body = (
        '[ "$7" = drawing.dwg ] && [ -f "$1/$7" ] || exit 9\n'
        '[ "$3 $4 $5 $6" = "ACAD2018 DXF 0 1" ] || exit 9\n'
        f'cp "{dxf_file}" "$2/drawing.dxf"'
    )
    monkeypatch.setenv("ODA_FILE_CONVERTER", str(_stub(tmp_path / "oda", body)))
    interpreter = DwgConversionInterpreter(converters=[OdaFileConverter()])
    source = _dwg_source(tmp_path, name)
    snapshot = interpreter.interpret(source)
    assert len(snapshot.entities) == 1
    assert snapshot.metadata["converter"] == "oda"
    assert snapshot.metadata["source_path"] == source.path


needs_libredwg = pytest.mark.skipif(
    shutil.which("dxf2dwg") is None or not LibreDwgConverter().available(),
    reason="GNU LibreDWG not installed",
)


def _real_dwg(dwg: Path, dxf_file: Path) -> SourceInput:
    executable = shutil.which("dxf2dwg")
    assert executable is not None  # guaranteed by needs_libredwg
    # Absolute path, fixed argv, no shell: nothing here comes from test input.
    subprocess.run(  # noqa: S603 - resolved executable, fixed argv, no shell
        [executable, "-o", str(dwg), str(dxf_file)],
        check=True,
        capture_output=True,
    )
    return SourceInput(project_id="p1", path=str(dwg), file_hash="h", file_format="dwg")


def _libredwg_engine() -> DrawingEngine:
    registry = InterpreterRegistry()
    registry.register("dwg", DwgConversionInterpreter(converters=[LibreDwgConverter()]))
    return DrawingEngine(registry=registry)


@needs_libredwg
def test_real_libredwg_roundtrip(tmp_path: Path, dxf_file: Path):
    dwg = tmp_path / "roundtrip.dwg"
    source = _real_dwg(dwg, dxf_file)
    outcome = _libredwg_engine().normalize(source, correlation_id="c-real")
    assert outcome.success
    assert outcome.payload is not None
    assert outcome.payload.metadata["converter"] == "libredwg"
    assert outcome.payload.metadata["source_path"] == str(dwg)
    [line] = outcome.payload.entities
    assert line.entity_type == "line"
    assert line.geometry == {"points": [[0.0, 0.0], [1.0, 1.0]]}


@needs_libredwg
def test_real_libredwg_rejects_a_damaged_drawing(tmp_path: Path, dxf_file: Path):
    dwg = tmp_path / "damaged.dwg"
    source = _real_dwg(dwg, dxf_file)
    content = bytearray(dwg.read_bytes())
    middle = len(content) // 2
    content[middle : middle + 64] = b"\xff" * 64
    dwg.write_bytes(content)
    outcome = _libredwg_engine().normalize(source, correlation_id="c-damaged")
    assert not outcome.success
