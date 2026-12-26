"""One color per agent, and three for status. Mid tones, so they work on dark and light screens."""
import os
import sys

AGENTS = {"navigator": 39, "scout": 37, "critic": 170, "driver": 208, "totals": 245}   # blue, teal, pink, orange, gray
STATUS = {"ok": 35, "watch": 178, "problem": 196, "unknown": 178}                      # green, yellow, red, yellow
QUIET = 245


def paint(text, color=None, bold=False, stream=None):
    """Color the text if it goes to a screen. Set NO_COLOR to turn colors off."""
    if os.environ.get("NO_COLOR") or not (stream or sys.stdout).isatty():
        return text
    codes = (["1"] if bold else []) + ([f"38;5;{color}"] if color else [])
    return f"\033[{';'.join(codes)}m{text}\033[0m" if codes else text
