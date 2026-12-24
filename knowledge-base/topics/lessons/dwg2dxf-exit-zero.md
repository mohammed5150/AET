---
id: 20261224-dwg2dxf-exit-zero
title: dwg2dxf exits 0 on damaged drawings
tags: [lesson, engineering, tooling]
created: 2026-12-24
updated: 2026-12-24
related: [20261030-run-checks, 20261030-repo-map]
summary: LibreDWG can lose entities, print ERROR lines and still exit 0; AET now rejects such drawings, and how to install and test it.
---

# dwg2dxf exits 0 on damaged drawings

> Summary: LibreDWG can lose entities, print ERROR lines and still exit 0; AET now rejects such drawings, and how to install and test it.

## Context
LibreDWG 0.15 does not always exit non-zero when a drawing is damaged. AET
used to trust exit code 0 and discard stderr. Since 2026-12-24
`LibreDwgConverter` in `src/aet/modules/drawing_engine/dwg.py` rejects any
conversion with `ERROR` lines on stderr (SDS-006 §3.2).

## Evidence
Synthetic 6-entity DWG (AC1032), 64 bytes overwritten with 0xFF at one offset
(percent of file length), then `DrawingEngine().normalize`, before the fix:

| Offset | Exit | `ERROR` lines on stderr | AET outcome | Entities |
| --- | --- | --- | --- | --- |
| none | 0 | 0 | success | 6 of 6 |
| 20 % | 0 | 533 | success | 0 of 6 |
| 35 % | 0 | 487 | success | 0 of 6 |
| 50 % | 0 | 221 | success | 0 of 6 |
| 65 % | 0 | 27 | success | 5 of 6 |
| 80 % | 0 | 36 | success | 6 of 6 |

Garbage, empty and 25–90 % truncated files did fail with `PROCESSING_ERROR`.
After the fix all five damaged files fail with `INPUT_ERROR`.

Of the 142 sample drawings in the LibreDWG 0.15 source, 137 import and 5 are
rejected.

The first version of the rule also rejected a sound real project drawing, over
errors about its preview thumbnail only. Those errors are now ignored.

ODA File Converter 27.11 also exits 0 on damaged files, but writes no DXF and
puts the reason in `<name>.dxf.err`. It rejected the same five damaged files.
A file name with brackets made it hang, so AET stages the input under a fixed
name. On the samples the two converters gave the same entity counts except for
drawings in R13 format or older.

## Rule
- Never trust a converter's exit code alone; read its diagnostics.
- Try a rejection rule on real project drawings before trusting it; synthetic
  files did not show the thumbnail case.
- Compare both converters on the same drawing when a result is in doubt.
- ODA needs a display; see SDS-006 §3.1 for running it on a server.
- Test converter changes against damaged files as well as a clean round trip.
- LibreDWG is not packaged for Ubuntu 24.04. Run
  `scripts/install_libredwg.sh PREFIX` (a few minutes) and put `PREFIX/bin` on
  `PATH`; the `test_real_libredwg_*` tests then run instead of skipping.

## Related
- [Running the checks](../orientation/run-checks.md) — see-also: the real-converter tests self-skip without LibreDWG; a separate CI job runs them.
- [Repository map](../orientation/repo-map.md) — background: where the drawing engine lives.
