---
name: accessibility
title: Accessibility
category: build
description: Make interfaces usable by everyone: semantics, keyboard, focus, contrast, motion. Use when building or reviewing UI.
version: 1
---
# Accessibility

- Use real elements: button for actions, a for navigation, label for every input, headings in order.
- Everything works with the keyboard; focus is always visible (2px outline, 3:1 contrast).
- Text contrast 4.5:1, large text and icons 3:1.
- Images have alt text; decorative icons have aria-hidden.
- Respect prefers-reduced-motion: disable non-essential animation.
- Announce async results with role="status" or aria-live="polite"; errors with role="alert".
- Disabled buttons explain why (tooltip or nearby text).
- Dialogs trap focus and close with Escape.
