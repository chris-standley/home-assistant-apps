"""Tidying what guests type."""

from __future__ import annotations

import re
import unicodedata

NAME_LENGTH = 40

_MAC = re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")


def clean_mac(value: str) -> str | None:
    mac = (value or "").strip().lower().replace("-", ":")
    return mac if _MAC.match(mac) else None


def clean_name(value: str) -> str:
    """Reduce typed text to a plain name.

    Names end up in notifications and on dashboards, where Markdown and links
    would be live, so only letters, digits, spaces, hyphens, apostrophes and
    full stops after initials are kept.
    """
    out = []
    for ch in unicodedata.normalize("NFC", value or ""):
        kind = unicodedata.category(ch)
        if kind[0] in "LM" or kind == "Nd" or ch in "'’-.":
            out.append(ch)
        elif kind == "Zs" or ch in "\t\r\n":
            out.append(" ")
    text = re.sub(r"\.(?=\S)", "", "".join(out))
    text = re.sub(r"\s+", " ", text).strip(" -.'’")
    text = text[:NAME_LENGTH].strip()
    return text if any(unicodedata.category(c)[0] == "L" for c in text) else ""
