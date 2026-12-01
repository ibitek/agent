---
name: seamless-loops
title: Seamless loops
category: motion
description: Make animations loop with no visible jump. Use whenever loop = true.
version: 1
---
# Seamless loops

## The rule
Every animated value must be identical at t = 0 and t = duration, including its velocity.

## Techniques
- Drive cyclic motion with `const a = (t / duration) * Math.PI * 2` and use sin/cos of a (or of integer multiples of a).
- Rotations: rotate a whole number of turns per loop (2π·k).
- Noise: sample noise on a circle: `noise(cos(a) * r + x, sin(a) * r + y)`.
- Particles: position = (start + speed * t) mod span, with speed * duration a whole multiple of span.
- Entrances in a loop: animate in during the first part and out during the last part so the start and end frames match.

## Check
Render t = 0 and t = duration - 1/60 next to each other: they must look like consecutive frames.
