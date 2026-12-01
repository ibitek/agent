---
name: kinetic-typography
title: Kinetic typography
category: motion
description: Animated text that stays legible: word and letter reveals, masks, rhythm, safe areas. Use for titles, slogans and captions.
version: 1
---
# Kinetic typography

## Legibility first
- Each word must be readable for at least 0.4 s + 0.05 s per letter.
- Keep text inside a 10% safe margin on every side. Measure with ctx.measureText and scale to fit.
- Contrast at least 4.5:1 against the background behind it; add a soft shadow or panel if needed.

## Reveals
- **Mask up:** clip each line, translate text from +100% line height to 0 with easeOutExpo, 0.5 s, stagger lines 0.12 s.
- **Letter cascade:** per-letter opacity and y offset, stagger 20–35 ms per letter.
- **Scale punch:** word scales 1.15 → 1 with easeOutBack on the beat.
- **Track in:** letter spacing from 0.4em to 0 while fading in.

## Hierarchy
One headline, at most one supporting line. Headline weight 700–800, supporting text 400–500 at 40–55% of the size.

## Canvas text
Use system-ui or a generic sans-serif (no external fonts). Set ctx.textBaseline = 'alphabetic' and compute positions from metrics, not guesses.
