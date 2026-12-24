---
id: 20261224-resource-warnings
title: Unclosed databases only warn on Python 3.13
tags: [lesson, tooling, architecture]
created: 2026-12-24
updated: 2026-12-24
related: [20261030-run-checks]
summary: sqlite3 reports an unclosed connection from 3.13 on; how stores are closed and how tests must open them.
---

# Unclosed databases only warn on Python 3.13

> Summary: sqlite3 reports an unclosed connection from 3.13 on; how stores are closed and how tests must open them.

## Context
The 2026-10-30 session left 39 `ResourceWarning: unclosed database` warnings
untraced. They looked fixed on Python 3.12, because `sqlite3` issues that
warning only from 3.13.

## Evidence
At commit `5000eeb` the same suite gave 39 warnings on 3.13 and none of that
kind on 3.12. Causes: no CLI command closed the store it opened, and the tests
did not close theirs. Turning the warning into an error also exposed
`XlsxAssetRegistryReader` keeping a rejected workbook open.

## Rule
- Open a store with `open_repositories(path)` and release it with
  `Repositories.close()`. CLI commands get this from `_with_service`.
- In tests, use the `open_store` fixture; it closes what it opens.
- `pyproject.toml` turns `ResourceWarning` into a test failure. Fix the leak;
  do not filter the warning.
- Check resource handling on 3.13, not only 3.12.

## Related
- [Running the checks](../orientation/run-checks.md) — see-also: the suite that enforces this.
