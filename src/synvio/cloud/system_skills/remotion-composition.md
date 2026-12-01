---
name: remotion-composition
title: Remotion compositions
category: motion
description: Build a Remotion composition that looks edited, not generated: scenes in a TransitionSeries, springs, staggered type, layered backgrounds. Use whenever the engine is Remotion.
version: 1
---
# Remotion compositions

## Skeleton
```jsx
import React from 'react'
import { AbsoluteFill, Sequence, useCurrentFrame, useVideoConfig, interpolate, spring, Easing } from 'remotion'
import { TransitionSeries, linearTiming, springTiming } from '@remotion/transitions'
import { fade } from '@remotion/transitions/fade'
import { slide } from '@remotion/transitions/slide'

export const composition = { durationInFrames: 30 * 12, fps: 30 }

export default function Video({ image, svg }) {
  return <AbsoluteFill style={{ background: '#0c0c0e' }}>
    <Backdrop />
    <TransitionSeries>
      <TransitionSeries.Sequence durationInFrames={120}><Intro /></TransitionSeries.Sequence>
      <TransitionSeries.Transition presentation={fade()} timing={linearTiming({ durationInFrames: 15 })} />
      <TransitionSeries.Sequence durationInFrames={150}><Hero svg={svg} /></TransitionSeries.Sequence>
      <TransitionSeries.Transition presentation={slide({ direction: 'from-right' })} timing={springTiming({ config: { damping: 200 } })} />
      <TransitionSeries.Sequence durationInFrames={120}><Outro /></TransitionSeries.Sequence>
    </TransitionSeries>
  </AbsoluteFill>
}
```
A TransitionSeries overlaps scenes during each transition, so the total is the sum of scenes minus transitions.

## Motion
- `const s = spring({ frame, fps, config: { damping: 14 } })` for arrivals; damping 200 for smooth, no-bounce moves.
- `interpolate(frame, [0, 20], [40, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.out(Easing.cubic) })`.
- Inside a Sequence, `useCurrentFrame()` starts at 0 for that scene: write each scene as if it starts at frame 0.
- Stagger words: `spring({ frame: frame - index * 4, fps })`.

## Look
- A Backdrop component that is always on: gradient plus a slowly drifting blurred blob (`noise2D` from @remotion/noise for organic drift).
- Text sizes from `useVideoConfig().height` (headline 0.09–0.13 × height) so 16:9, 9:16 and 1:1 all work.
- Logos: `<div style={{ width, height }} dangerouslySetInnerHTML={{ __html: svg }} />`, the SVG scaled with CSS (`& svg { width: 100% }` is not available inline, so wrap and set width/height on the wrapper and use `viewBox`).
- Avoid: state, effects, timers, Math.random, external fonts or images.
