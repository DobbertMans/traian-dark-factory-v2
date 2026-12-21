"""Version text and order of each ecosystem.

A parsed version keeps the text it was written as and compares by its key, so ``==``, ``<``
and hashing all mean "the same version" and "older" as the specification defines them, never
the same text. Versions of different ecosystems must not be compared.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

ECOSYSTEMS = ("plain", "wren", "heron", "crane")
DEFAULT_ECOSYSTEM = "plain"
MAX_VERSION_LENGTH = 64


class Version:
    __slots__ = ("text", "key")

    def __init__(self, text: str, key: tuple[Any, ...]) -> None:
        self.text = text
        self.key = key

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Version) and self.key == other.key

    def __hash__(self) -> int:
        return hash(self.key)

    def __lt__(self, other: Version) -> bool:
        return self.key < other.key

    def __le__(self, other: Version) -> bool:
        return self.key <= other.key

    def __gt__(self, other: Version) -> bool:
        return self.key > other.key

    def __ge__(self, other: Version) -> bool:
        return self.key >= other.key

    def __repr__(self) -> str:
        return f"Version({self.text!r})"


def parse_version(ecosystem: str, text: str) -> Version:
    """Parse a version of a known ecosystem; ValueError if the text is not one."""
    key = _KEYS[ecosystem](text) if len(text) <= MAX_VERSION_LENGTH else None
    if key is None:
        raise ValueError(f"not a version of ecosystem {ecosystem}")
    return Version(text, key)


_NUMBER = r"(?:0|[1-9][0-9]{0,8})"
_CORE = rf"({_NUMBER})\.({_NUMBER})\.({_NUMBER})"
_IDENTIFIERS = r"[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*"

_PLAIN = re.compile(_CORE)
_WREN = re.compile(rf"{_CORE}(?:-({_IDENTIFIERS}))?(?:\+{_IDENTIFIERS})?")
_HERON = re.compile(
    rf"(?:({_NUMBER})!)?({_NUMBER}(?:\.{_NUMBER}){{0,4}})(?:(a|b|rc|\.post|\.dev)({_NUMBER}))?"
)
_CRANE = re.compile(rf"(?:({_NUMBER}):)?([0-9][0-9A-Za-z.+~]*)(?:-([0-9A-Za-z.+~]+))?")
_NUMERIC = re.compile(r"[0-9]+")
_VALID_NUMBER = re.compile(_NUMBER)
_LONG_DIGIT_RUN = re.compile(r"[0-9]{10}")
_CRANE_RUNS = re.compile(r"([^0-9]*)([0-9]*)")


# plain


def _plain_key(text: str) -> tuple[Any, ...] | None:
    match = _PLAIN.fullmatch(text)
    return None if match is None else tuple(map(int, match.groups()))


# wren

_WREN_ALPHANUMERIC, _WREN_NUMERIC = 0, 1  # numeric identifiers are the newer ones
_WREN_PRE_RELEASE, _WREN_FINAL = 0, 1


def _wren_key(text: str) -> tuple[Any, ...] | None:
    match = _WREN.fullmatch(text)
    if match is None:
        return None
    major, minor, patch, pre_release = match.groups()
    core = (int(major), int(minor), int(patch))
    if pre_release is None:
        return *core, _WREN_FINAL
    identifiers = pre_release.split(".")
    if any(_NUMERIC.fullmatch(i) and not _VALID_NUMBER.fullmatch(i) for i in identifiers):
        return None
    return *core, _WREN_PRE_RELEASE, tuple(map(_wren_identifier_key, identifiers))


def _wren_identifier_key(identifier: str) -> tuple[int, int | str]:
    if _NUMERIC.fullmatch(identifier):
        return _WREN_NUMERIC, int(identifier)
    return _WREN_ALPHANUMERIC, identifier


# heron

_HERON_RELEASE_LENGTH = 5
_HERON_SUFFIX_RANK = {".dev": 0, "a": 1, "b": 2, "rc": 3, None: 4, ".post": 5}


def _heron_key(text: str) -> tuple[Any, ...] | None:
    match = _HERON.fullmatch(text)
    if match is None:
        return None
    epoch, release, suffix, number = match.groups()
    parts = [int(part) for part in release.split(".")]
    parts += [0] * (_HERON_RELEASE_LENGTH - len(parts))
    return int(epoch or 0), *parts, _HERON_SUFFIX_RANK[suffix], int(number or 0)


# crane

_CRANE_TILDE, _CRANE_END = 0, 1
_CRANE_AFTER_LETTERS = {".": 256, "+": 257}


def _crane_key(text: str) -> tuple[Any, ...] | None:
    match = _CRANE.fullmatch(text)
    if match is None or _LONG_DIGIT_RUN.search(text):
        return None
    epoch, upstream, revision = match.groups()
    return int(epoch or 0), _crane_part_key(upstream), _crane_part_key(revision or "0")


def _crane_part_key(part: str) -> tuple[Any, ...]:
    """Alternating non-digit and digit runs.

    A part that has ended goes on as empty runs. Every non-digit run after the first is not
    empty, so one empty run at the end settles any comparison with a longer part.
    """
    runs: list[Any] = []
    for others, digits in _CRANE_RUNS.findall(part):
        if others or digits:
            runs += (_crane_run_key(others), int(digits or 0))
    return *runs, _crane_run_key("")


def _crane_run_key(run: str) -> tuple[int, ...]:
    return *map(_crane_character_rank, run), _CRANE_END


def _crane_character_rank(character: str) -> int:
    if character == "~":
        return _CRANE_TILDE
    return _CRANE_AFTER_LETTERS.get(character, ord(character))


_KEYS: dict[str, Callable[[str], tuple[Any, ...] | None]] = {
    "plain": _plain_key,
    "wren": _wren_key,
    "heron": _heron_key,
    "crane": _crane_key,
}
