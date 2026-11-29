"""Focused checks for interactive frontend changes."""
import re


def ui_animation_request(text):
    animation = re.search(r"\b(?:animat\w*|animacj\w*|animuj\w*|transitions?|przejsc\w*|pulsuj\w*)\b", text, re.I)
    interface = re.search(
        r"\b(?:ui|css|react|vite|jsx|page|website|landings?|app|interface|interfejs\w*|stron\w*|"
        r"aplikac\w*|buttons?|przycisk\w*|panel\w*|menu|nav\w*|hover|focus|fokus|tabs?|zakladk\w*|"
        r"dialog\w*|cards?|kart\w*|modal\w*|drawers?|sidebar\w*|scroll\w*|komponent\w*)\b",
        text,
        re.I,
    )
    return bool(animation and interface)


ANIMATION_GUIDANCE = (
    "Inspect the component, styles, and existing animation dependencies before editing. "
    "Use CSS opacity/transform for simple transitions and the installed motion library for complex layouts or springs. "
    "Preserve layout, keyboard interaction and focus. Respect prefers-reduced-motion. "
    "Verify opening, closing, rapid reversal and reduced motion in a browser when available. "
    "Review the final diff for unrelated changes and report only checks you actually ran."
)
