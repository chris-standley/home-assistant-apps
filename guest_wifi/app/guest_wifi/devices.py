"""Working out what kind of device a guest has.

The browser's description comes from the guest, so it is only ever matched
against this list and its text is never passed on.
"""

from __future__ import annotations

KINDS = {
    "iphone": "iPhone",
    "ipad": "iPad",
    "mac_laptop": "Mac laptop",
    "mac": "Mac",
    "mac_or_ipad": "Mac or iPad",
    "samsung": "Samsung phone or tablet",
    "pixel": "Google Pixel",
    "android": "Android device",
    "windows": "Windows PC",
    "chromebook": "Chromebook",
    "linux": "Linux computer",
    "unknown": "unrecognised device",
}


def from_browser(agent: str) -> str:
    a = agent.lower()
    for word, kind in (
        ("iphone", "iphone"),
        ("ipad", "ipad"),
        ("windows", "windows"),
        ("cros", "chromebook"),
        ("samsung", "samsung"),
        ("; sm-", "samsung"),
        ("pixel", "pixel"),
        ("android", "android"),
        ("macintosh", "mac_or_ipad"),  # iPads can describe themselves as Macs
        ("linux", "linux"),
    ):
        if word in a:
            return kind
    return "unknown"


def refine(kind: str, network_name: str) -> str:
    """Use the name the device gave UniFi where the browser was vague."""
    n = network_name.lower().replace(" ", "-")
    if kind in ("mac_or_ipad", "unknown"):
        for word, better in (
            ("ipad", "ipad"), ("macbook", "mac_laptop"), ("mbp", "mac_laptop"), ("imac", "mac"), ("mac", "mac"),
        ):
            if word in n:
                return better
    if kind == "unknown" and "iphone" in n:
        return "iphone"
    if kind == "android":
        if "pixel" in n:
            return "pixel"
        if "galaxy" in n or "samsung" in n:
            return "samsung"
    return kind


def with_article(kind: str) -> str:
    text = KINDS[kind]
    return ("an " if text[0] in "aeiouAEIOU" else "a ") + text
