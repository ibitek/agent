---
name: logo-reveal
title: Logo reveal
category: motion
description: Reveal and animate a logo faithfully: build-up, lock-up, loop. Use whenever the user's logo or brand mark is the subject.
version: 1
---
# Logo reveal

## Faithfulness
- When an SVG is supplied, build the logo from it (SVGLoader in 3D, Path2D in 2D). Never redraw it by hand.
- Keep proportions, colours and spacing exactly. Do not add parts that are not in the logo.

## Structure (8–12 s)
1. Atmosphere first: background gradient, light sweep or particles (0–1 s).
2. Parts arrive in a logical order: container, main shape, details (1–4 s), staggered with easeOutBack.
3. Lock-up: everything settles, a light sweep crosses the logo (4–6 s).
4. Hero hold with subtle idle motion: breathing scale 1 → 1.015, slow 3D turn of ±10° (6–10 s).
5. Resolve or loop back.

## 3D logos
- Extrude with depth 4–8% of the logo width, bevel size 2–4%, bevelSegments ≥ 8, curveSegments ≥ 48.
- Soft studio light: RoomEnvironment reflections, one key light, a rim light from behind.
- Dark inset areas become glossy glass slightly sunk into the body; small features (eyes, dots) float in front as separate pieces.
- Tilt the logo 5–10° so it never looks flat to camera.
