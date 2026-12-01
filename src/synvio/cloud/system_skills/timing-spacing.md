---
name: timing-spacing
title: Timing and spacing
category: motion
description: How long motions should take and how to space them so they feel deliberate. Use whenever choosing durations, delays or speeds.
version: 1
---
# Timing and spacing

## Durations that feel right
| Motion | Duration |
| --- | --- |
| Small UI element, icon pop | 150–250 ms |
| Element entering the frame | 400–700 ms |
| Large object or camera move | 0.8–2 s |
| Slow ambient drift | 4–12 s per cycle |

Bigger and heavier things move slower. Distance matters more than size: crossing the whole frame needs at least 0.8 s.

## Spacing
- Overlap motions by 30–50%: the next one starts before the previous one ends.
- Leave a 0.2–0.4 s hold after an important arrival so the eye can land.
- Use a rhythm: pick a base unit (e.g. 0.12 s) and make delays multiples of it.

## Frame-rate independence
Always compute positions from `t` (seconds), never from frame counts or accumulated deltas. Render must be deterministic: the same `t` gives the same frame.

## Checks
- Pause at 25%, 50% and 75% of the duration. Each frame should be readable on its own.
- If two things arrive at the same moment, delay the less important one by one rhythm unit.
