---
name: debugging
title: Debugging
category: build
description: Find the real cause of a bug step by step instead of guessing. Use when something fails or behaves unexpectedly.
version: 1
---
# Debugging

1. Reproduce: get the exact error, input and environment. Write it down.
2. Read the actual error and stack trace; open the file at the reported line.
3. Form one hypothesis at a time and test it with the smallest check (a log, a unit test, a print of the value).
4. Change one thing, re-run, compare.
5. When fixed, add a test that fails without the fix.

## Rules
- Never repeat the same failed fix. If two attempts fail, step back and re-read the code path from the entry point.
- Distinguish what you verified from what you assume.
- Keep unrelated working code untouched.
