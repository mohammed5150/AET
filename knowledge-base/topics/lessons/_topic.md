# Lessons

Things earlier sessions learned the hard way, each with its evidence and the
rule that follows. Read the relevant ones before changing an area.

- [AGENTS.md drifted from the code](agents-md-drift.md) — which files govern layout and branching.
- [No engineering limit is shipped](no-shipped-limits.md) — never hardcode criteria.
- [Editable install is required](editable-install.md) — src/ layout needs `pip install -e`.
- [Reference documents are never committed](reference-documents.md) — record where a standard is, never the file.
- [dwg2dxf exits 0 on damaged drawings](dwg2dxf-exit-zero.md) — a converter's exit code does not prove the drawing is complete.
- [Unclosed databases only warn on Python 3.13](resource-warnings.md) — close stores, and open them in tests through `open_store`.
