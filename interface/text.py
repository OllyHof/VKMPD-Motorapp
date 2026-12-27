"""Dutch number formatting for the screen."""
from __future__ import annotations

from app_logic import parse_number


def number(value, digits=1):
    """Format without trailing zeros, with a comma and a real minus sign."""
    text = f"{value:.{digits}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    if text == "-0":
        text = "0"
    return text.replace(".", ",").replace("-", "−")


def degrees(value):
    return f"{number(value)}°"


def field_text(value):
    """Format for an input field: a comma, but a minus sign that can be typed."""
    return f"{value:.6g}".replace(".", ",")


def read_number(text, name):
    """Read a number that may carry a degree sign, a plus-minus sign or a printed minus."""
    return parse_number(str(text).replace("°", "").replace("±", "").replace("−", "-"), name)


def dutch(text):
    """Turn a status text from app_logic into the style of this interface."""
    return text.replace(".", ",").replace(" · ", ", ")
