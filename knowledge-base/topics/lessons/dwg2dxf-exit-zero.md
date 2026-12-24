---
id: 20261224-dwg2dxf-exit-zero
title: dwg2dxf exits 0 on damaged drawings
tags: [lesson, engineering, tooling]
created: 2026-12-24
updated: 2026-12-24
related: [20261030-run-checks, 20261030-repo-map]
summary: LibreDWG can lose entities, print ERROR lines and still exit 0, so AET reports success; how to install it and what to check.
---

# dwg2dxf exits 0 on damaged drawings

> Summary: LibreDWG can lose entities, print ERROR lines and still exit 0, so AET reports success; how to install it and what to check.

## Context
`_run` in `src/aet/modules/drawing_engine/dwg.py` treats exit code 0 as a good
conversion and discards stderr. LibreDWG 0.15 does not always exit non-zero
when a drawing is damaged.

## Evidence
Synthetic 6-entity DWG (AC1032), 64 bytes overwritten with 0xFF at one offset
(percent of file length), then `DrawingEngine().normalize`, 2026-12-24:

| Offset | Exit | `ERROR` lines on stderr | AET outcome | Entities |
| --- | --- | --- | --- | --- |
| none | 0 | 0 | success | 6 of 6 |
| 20 % | 0 | 533 | success | 0 of 6 |
| 35 % | 0 | 487 | success | 0 of 6 |
| 50 % | 0 | 221 | success | 0 of 6 |
| 65 % | 0 | 27 | success | 5 of 6 |
| 80 % | 0 | 36 | success | 6 of 6 |

Garbage, empty and 25–90 % truncated files did fail with `PROCESSING_ERROR`.
The ODA backend was not tested.

## Rule
- Do not treat a successful DWG outcome as proof that every entity was read.
  Until `_run` inspects stderr, check the entity count against the drawing.
- Test converter changes against damaged files as well as a clean round trip.
- LibreDWG is not packaged for Ubuntu 24.04. Build the signed release from
  `https://ftp.gnu.org/gnu/libredwg/` (about 4 minutes on 4 cores) and put
  `dwg2dxf` and `dxf2dwg` on `PATH`; `test_real_libredwg_roundtrip` then runs.

## Related
- [Running the checks](../orientation/run-checks.md) — see-also: the test self-skips without LibreDWG, so CI does not run it.
- [Repository map](../orientation/repo-map.md) — background: where the drawing engine lives.
