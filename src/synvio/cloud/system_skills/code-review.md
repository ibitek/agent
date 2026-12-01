---
name: code-review
title: Code review
category: build
description: Review changes for correctness first, then security, then clarity. Use when asked to review code or before finishing a change.
version: 1
---
# Code review

## Order
1. **Correctness:** does it do what was asked? Edge cases: empty, null, very large, concurrent, retried.
2. **Security:** input validation, authorisation on every endpoint, secrets never logged, injection (SQL, shell, HTML).
3. **Data safety:** migrations reversible, no silent data loss, idempotent writes.
4. **Tests:** a failing test for each bug fixed; tests assert behaviour, not implementation.
5. **Clarity:** names, small functions, comments that say why.

## Reporting
For each finding: file and line, what goes wrong with a concrete input, and the smallest fix. Separate real bugs from style suggestions. Say what you did not check.
