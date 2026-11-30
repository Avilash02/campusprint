"""Parsing and validation of page ranges like "1-3, 5, 8-10".

All functions return sorted, non-overlapping (start, end) tuples (1-based, inclusive).
"""
import re

from django.core.exceptions import ValidationError

_TOKEN = re.compile(r"^(\d+)(?:\s*[-–]\s*(\d+))?$")


def _fmt(s, e):
    return str(s) if s == e else f"{s}–{e}"


def parse_ranges(text: str, page_count: int, *, label="Page range", allow_blank_all=True):
    text = (text or "").strip()
    if not text:
        if allow_blank_all:
            return [(1, page_count)]
        return []
    ranges = []
    for raw in text.split(","):
        token = raw.strip()
        if not token:
            continue
        m = _TOKEN.match(token)
        if not m:
            raise ValidationError(f"{label}: “{token}” is not valid. Use numbers like 1-3, 5, 8-10.")
        start = int(m.group(1))
        end = int(m.group(2) or start)
        if start < 1 or end < 1:
            raise ValidationError(f"{label}: page numbers start at 1.")
        if start > end:
            raise ValidationError(f"{label}: “{token}” runs backwards. Write it as {end}-{start}.")
        if end > page_count:
            raise ValidationError(f"{label}: this document only has {page_count} page{'s' if page_count != 1 else ''}.")
        ranges.append((start, end))
    if not ranges:
        if allow_blank_all:
            return [(1, page_count)]
        return []
    ranges.sort()
    for (s1, e1), (s2, e2) in zip(ranges, ranges[1:]):
        if s2 <= e1:
            raise ValidationError(f"{label}: pages {_fmt(s2, min(e1, e2))} are listed more than once.")
    return _merge_adjacent(ranges)


def _merge_adjacent(ranges):
    merged = []
    for s, e in ranges:
        if merged and s == merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], e)
        else:
            merged.append((s, e))
    return merged


def _pages(ranges):
    for s, e in ranges:
        yield from range(s, e + 1)


def build_instructions(page_count, page_range, colour_mode, colour_pages):
    """Resolve settings into [(start, end, is_colour)] covering exactly the selected pages."""
    selected = parse_ranges(page_range, page_count)
    if colour_mode == "colour":
        return [(s, e, True) for s, e in selected]
    if colour_mode == "bw":
        return [(s, e, False) for s, e in selected]

    colour = parse_ranges(colour_pages, page_count, label="Colour pages", allow_blank_all=False)
    if not colour:
        raise ValidationError("Colour pages: list which pages should be printed in colour, e.g. 1, 4-6.")
    selected_set = set(_pages(selected))
    colour_set = set(_pages(colour))
    outside = sorted(colour_set - selected_set)
    if outside:
        raise ValidationError(f"Colour pages: page {outside[0]} is not in the pages you chose to print.")

    result = []
    for p in sorted(selected_set):
        is_c = p in colour_set
        if result and result[-1][1] == p - 1 and result[-1][2] == is_c:
            result[-1] = (result[-1][0], p, is_c)
        else:
            result.append((p, p, is_c))
    return result


def describe(instructions):
    return ", ".join(f"{_fmt(s, e)}: {'Colour' if c else 'B&W'}" for s, e, c in instructions)
