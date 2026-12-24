# Worklog

One entry per working session, newest first. Keep each entry short:
what changed, how it was verified, and what is left open.

Entry format:

```
## YYYY-MM-DD — <short title>
- Changed: …
- Verified: <command> → <result>
- Open: … (or "none")
- Lessons: <note ids added or updated> (or "none")
```

## 2026-12-24 — DWG error handling and resource leaks fixed
- Changed: a DWG is rejected when `dwg2dxf` or ODA reports errors despite exit
  code 0 (SDS-006 §3, §6), except errors about the preview image only; ODA
  input is staged under a fixed name; converter output that is not UTF-8 no
  longer crashes the import; CLI commands close their database; the registry
  reader closes a rejected workbook; unclosed resources now fail the tests;
  added `scripts/install_libredwg.sh` and a CI job for the real converter.
- Verified: `scripts/check.sh` with LibreDWG 0.15 on 3.12 and the test suite on
  3.13 → 450 passed, 0 skipped, no warnings. Five damaged files are rejected by
  both LibreDWG and ODA File Converter 27.11. One real project drawing
  (26,494 entities) gives identical entities through both converters and runs
  through the whole pipeline.
- Open: asset counts from that drawing are not usable yet. It has 3,191 circles
  on AGL lighting layers, and derivation reads block references only
  (SDS-010), so none became assets. Signs look counted twice (foundation and
  coordinate blocks), some blanking plates count as light fittings, and manhole
  blocks are unclassified. The owner must confirm the drawing conventions. Drawings over 10 MB
  are untested. The Mapbox MCP server rejects its token (HTTP 401).
  `claude/lux-grid-improvements-yr935b` holds only work merged in #26; owner to
  delete it. `develop` is already gone from the remote.
- Lessons: 20261224-dwg2dxf-exit-zero, 20261224-resource-warnings.

## 2026-10-30 — Agent knowledge base set up
- Changed: corrected AGENTS.md (src/aet layout, no requirements file, no
  develop branch, mypy in the gate); added CLAUDE.md, `scripts/check.sh`,
  this knowledge base and `tests/test_knowledge_base.py`.
- Verified: baseline before changes `scripts/check.sh` equivalent → ruff,
  black, mypy clean; pytest 416 passed, 1 skipped; `aet version` → aet 0.1.0.
  After changes: `scripts/check.sh` → all steps pass, pytest 429 passed,
  1 skipped (13 new knowledge-base tests).
- Open: under `--cov`, pytest reports 39 `ResourceWarning: unclosed database`
  (sqlite3 connections not closed); present before this change, cause not yet
  traced. The remote still has a stale `develop` branch (CONTRIBUTING says it is
  unused) and an unmerged `claude/lux-grid-improvements-yr935b` branch; owner
  to decide whether to delete them.
- Lessons: 20261030-agents-md-drift, 20261030-no-shipped-limits,
  20261030-editable-install, 20261030-reference-documents.
