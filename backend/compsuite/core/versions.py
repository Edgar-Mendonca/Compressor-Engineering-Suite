"""Version numbers compared as numbers (0.7.6): 0.7.10 comes after 0.7.9, not before it as a string comparison would put it.

A version is "[v]MAJOR.MINOR.PATCH[-pre]" (any number of numeric parts); a pre-release ("0.7.10-rc1", "0.7.10b2") comes before
the release itself. Used by the update check (GitHub's latest release against the running app) and to order the changelog.
"""

from __future__ import annotations

import re

_V = re.compile(r"^\s*v?(\d+(?:\.\d+)*)\s*[-.+]?\s*(.*)$", re.I)


def vkey(v: str) -> tuple:
    """Sort key: the numeric parts (padded to three), then 1 for a release / 0 for a pre-release, then the pre-release tag
    (its numbers as numbers). Text that is no version sorts first."""
    m = _V.match(str(v or ""))
    if not m:
        return ((-1,), 0, ())
    nums = tuple(int(x) for x in m.group(1).split("."))
    nums = nums + (0,) * (3 - len(nums)) if len(nums) < 3 else nums
    pre = m.group(2).strip()
    tag = tuple(int(x) if x.isdigit() else x.lower() for x in re.findall(r"\d+|[a-z]+", pre, re.I))
    return (nums, 0 if pre else 1, tuple((0, x) if isinstance(x, int) else (1, x) for x in tag))


def newer(a: str, b: str) -> bool:
    """True when version a comes after version b."""
    return vkey(a) > vkey(b)


def newest_first(items: list, key=lambda x: x) -> list:
    """Items ordered by version, newest first (stable for equal versions)."""
    return sorted(items, key=lambda x: vkey(key(x)), reverse=True)
