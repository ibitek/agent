---
name: storyboard-structure
title: Storyboard and structure
category: motion
description: Plan an animation as beats over its whole duration: hook, build, hero moment, resolve. Use before writing any motion piece longer than a few seconds.
version: 1
---
# Storyboard and structure

A motion piece reads as a story, even when it is ten seconds of a logo.

## Beats
1. **Hook (0–10% of the duration).** Something moves in the first 300 ms. Never open on a static frame.
2. **Build (10–55%).** Introduce elements one by one. Each new element answers the previous one.
3. **Hero moment (55–80%).** The single strongest frame: the logo locks, the product turns to camera, the headline lands. Hold it for at least 0.8 s.
4. **Resolve (80–100%).** Settle, breathe, end on a clean frame. For loops, return to the first frame.

## Timing budget
- 5 s: hook 0.4 s, build 2 s, hero 1.6 s, resolve 1 s.
- 10 s: hook 0.8 s, build 4.5 s, hero 2.5 s, resolve 2.2 s.
- 20 s+: split the build into two or three sub-beats with a change of camera or colour between them.

## Write the plan before the code
For every beat note: what is on screen, what moves, the camera, and the exact start and end time in seconds. Drive everything from `t` with these times as constants at the top of the module.

## Avoid
- Everything starting at t = 0.
- A hero moment shorter than the motions leading into it.
- Ending mid-motion unless the piece loops.
