"""How long guests can ask for.

The options are lengths ("3 hours"), days ("today", "friday") or "choose date".
A day means until midnight at the end of it. On the page and between the two
processes a choice is written `for:180` (minutes) or `until:2027-01-01`, so a
page left open past midnight can't quietly come to mean a different day.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

UNITS = {"minute": 1, "hour": 60, "day": 1440, "week": 10080}
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
DEFAULT = ["today", "tomorrow", "friday", "monday", "choose date"]
SOON = 15 * 60  # don't offer today when it's nearly over


def parse_option(text: str) -> str | tuple[str, int]:
    """'Friday' -> 'friday'; '3 hours' -> ('3 hours', 180)"""
    word = " ".join(text.lower().split())
    if word in ("today", "tomorrow", "choose date", *DAYS):
        return word
    m = re.fullmatch(r"(\d+) ?(minute|hour|day|week)s?", word)
    minutes = int(m[1]) * UNITS[m[2]] if m else 0
    if not 1 <= minutes <= 1_000_000:
        raise ValueError(f"Can't read the duration {text!r}; use today, tomorrow, a weekday, 'choose date' or '3 hours'")
    return " ".join(text.split()), minutes


def end_of(day: date) -> float:
    """Midnight at the end of a day, in local time."""
    return datetime.combine(day + timedelta(days=1), datetime.min.time()).timestamp()


def short(day: date) -> str:
    return f"{day:%a} {day.day} {day:%b}"


class Durations:
    def __init__(self, options: list[str], furthest_days: int):
        self.options = [parse_option(o) for o in options]
        self.furthest = furthest_days

    def offer(self, now: float) -> dict:
        """What to show: [{value, label, note}], and the dates to choose from."""
        today = datetime.fromtimestamp(now).date()
        lengths, days = [], {}
        for option in self.options:
            if isinstance(option, tuple):
                lengths.append({"value": f"for:{option[1]}", "label": option[0], "note": ""})
            elif option == "today":
                if end_of(today) - now > SOON:
                    days[today] = "End of today"
            elif option == "tomorrow":
                days[today + timedelta(days=1)] = "End of tomorrow"
            elif option in DAYS:
                ahead = (DAYS.index(option) - today.weekday()) % 7
                # Today and tomorrow have clearer names when they're offered.
                if not (ahead == 0 and "today" in self.options or ahead == 1 and "tomorrow" in self.options):
                    days[today + timedelta(days=ahead)] = f"Until {option.capitalize()}"
        choices = lengths + [
            {"value": f"until:{d.isoformat()}", "label": label, "note": short(d)} for d, label in sorted(days.items())
        ]
        dates = []
        if "choose date" in self.options:
            dates = [
                {"value": d.isoformat(), "label": short(d)}
                for d in (today + timedelta(days=n) for n in range(self.furthest + 1))
                if end_of(d) - now > SOON
            ]
        return {"choices": choices, "dates": dates}

    def accepts(self, choice: str, now: float) -> bool:
        """Whether this was really on offer. Choices come from the guest's side."""
        offer = self.offer(now)
        return choice in [c["value"] for c in offer["choices"]] or choice in [f"until:{d['value']}" for d in offer["dates"]]

    def minutes(self, choice: str, now: float) -> int:
        """Minutes of access if it starts now. Zero or less means it's over."""
        kind, _, value = choice.partition(":")
        if kind == "for":
            return int(value)
        return -int((now - end_of(date.fromisoformat(value))) // 60)

    def describe(self, choice: str, now: float) -> str:
        """'for 3 hours', 'until the end of today', 'until the end of Fri 1 Jan'"""
        kind, _, value = choice.partition(":")
        if kind == "for":
            minutes = int(value)
            return "for " + next(
                (o[0] for o in self.options if isinstance(o, tuple) and o[1] == minutes), f"{minutes} minutes"
            )
        day, today = date.fromisoformat(value), datetime.fromtimestamp(now).date()
        name = {today: "today", today + timedelta(days=1): "tomorrow"}.get(day, short(day))
        return f"until the end of {name}"
