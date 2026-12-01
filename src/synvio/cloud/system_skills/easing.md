---
name: easing
title: Easing curves
category: motion
description: Which easing to use for entrances, exits, loops and physical motion, with ready-to-paste functions. Use for every animated property.
version: 1
---
# Easing curves

Linear motion looks mechanical. Use linear only for constant rotation, scrolling textures and progress bars.

## Pick by intent
| Intent | Curve |
| --- | --- |
| Entering, arriving | easeOutCubic, easeOutExpo |
| Leaving | easeInCubic |
| Moving between two states | easeInOutCubic |
| Playful arrival with overshoot | easeOutBack (overshoot 1.2–1.7) |
| Elastic, springy logo pop | spring with damping 10–14 |
| Breathing, idle loops | sine (0.5 - 0.5*cos) |

## Functions
```js
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x))
const progress = (t, start, end) => clamp((t - start) / (end - start))
const easeOutCubic = x => 1 - Math.pow(1 - x, 3)
const easeInCubic = x => x * x * x
const easeInOutCubic = x => x < .5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2
const easeOutExpo = x => x === 1 ? 1 : 1 - Math.pow(2, -10 * x)
const easeOutBack = (x, s = 1.70158) => 1 + (s + 1) * Math.pow(x - 1, 3) + s * Math.pow(x - 1, 2)
const spring = (x, damping = 12, freq = 4.5) => 1 - Math.exp(-damping * x / 2) * Math.cos(freq * Math.PI * x)
const lerp = (a, b, x) => a + (b - a) * x
```
Usage: `const y = lerp(80, 0, easeOutCubic(progress(t, 0.4, 1.1)))`.

## Rules
- Ease every property that changes: position, scale, rotation, opacity, colour, blur.
- Opacity can lead: fade in over the first 60% of a move.
- Do not overshoot text that must stay readable; overshoot shapes and logos instead.
