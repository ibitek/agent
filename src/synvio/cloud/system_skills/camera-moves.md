---
name: camera-moves
title: Camera moves
category: motion
description: Cinematic camera language for 2D and three.js: dolly, orbit, parallax, push-in, rack focus. Use to avoid a static frame.
version: 1
---
# Camera moves

## Moves
| Move | Effect | three.js |
| --- | --- | --- |
| Slow push-in | Focus, importance | camera.position.z from 9 to 7.5 over the hero beat |
| Dolly sideways | Reveal, travel | camera.position.x with lookAt fixed |
| Orbit | Show form | position on a circle, lookAt the subject, 15–40° total |
| Parallax | Depth in 2D | layers move at 0.2×, 0.5×, 1× speed |
| Rack focus | Shift attention | blur the old subject while sharpening the new |

## Rules
- Move the camera slowly and continuously; stop only on the hero frame.
- Ease the camera with easeInOutSine or easeInOutCubic and long durations (2–6 s).
- Combine with subject motion in a different axis (subject rotates Y, camera dollies X).
- Keep the horizon level unless the tilt is intentional (max 8°).

## 2D parallax
Translate each layer by `cameraX * depth`, where depth is 0.1 for the far background and 1 for the foreground. Scale far layers slightly smaller.
