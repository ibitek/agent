---
name: choreography-stagger
title: Choreography and stagger
category: motion
description: Animate groups of elements as one coordinated system: stagger, cascade, follow-through, secondary motion. Use for lists, letters, particles and multi-part logos.
version: 1
---
# Choreography and stagger

## Stagger
```js
const delay = (index, count, total = 0.6) => (index / Math.max(1, count - 1)) * total
const local = progress(t, start + delay(i, n), start + delay(i, n) + 0.5)
```
- Total stagger 0.3–0.8 s regardless of count; more items means smaller steps.
- Order matters: left to right for reading, centre-out for reveals, random (seeded) for organic scatter.

## Follow-through and overlap
- Parts of an object stop at different times: the body lands, then the antenna wobbles for 0.3 s.
- Secondary elements move 10–20% later and settle with smaller amplitude.

## Secondary motion
Add one or two subtle background motions: drifting particles, a slow light sweep, a gradient that breathes. They should be at most a third of the hero motion amplitude.

## Seeded randomness
```js
function rng(seed) { return () => (seed = (seed * 16807) % 2147483647) / 2147483647 }
```
Create it in setup and pre-compute random values; never call Math.random in render.
