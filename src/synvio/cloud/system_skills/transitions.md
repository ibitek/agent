---
name: transitions
title: Transitions
category: motion
description: Transitions between scenes or states: cut, crossfade, wipe, match cut, morph, whip pan, zoom-through. Use when a piece has more than one scene.
version: 1
---
# Transitions

| Transition | When | How (from t) |
| --- | --- | --- |
| Cut | Energetic edits, on the beat | Switch scenes at an exact time |
| Crossfade | Calm, related scenes | Opacity A 1→0 and B 0→1 over 0.4–0.8 s, easeInOut |
| Wipe | Clear change of topic | Animated clip rect or mask, 0.4–0.6 s, easeInOutCubic |
| Match cut | Same shape in two scenes | Align the shape position and size exactly at the cut |
| Morph | Shape becomes another shape | Interpolate path points or scale/radius together |
| Whip pan | High energy | Camera x moves fast (0.25 s) with motion blur, cut in the blur |
| Zoom-through | Diving into detail | Scale up past the frame, next scene scales from 0.8 to 1 |

## Rules
- One transition style per piece, two at most. Mixing many looks amateur.
- The transition takes 5–10% of the scene length.
- Keep something constant across the transition (colour, position, a shape) so the eye has an anchor.

## Motion blur for fast moves
Render 4–8 sub-frames between t and t + 1/60 at low opacity and composite them, or stretch the object along its velocity.
