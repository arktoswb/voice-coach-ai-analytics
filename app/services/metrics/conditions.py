"""Conditions: the filters and slices of a view, written as text.

The format, one condition per string, or several joined by ";":

- field: as a filter, the field has a value. As a slice, one row or line per
  value of the field.
- field:in:a,b: the field's value is a or b.
- field:not_in:a,b: the field's value is neither, or it has none.
- field:range:min:max: min <= value <= max. Either bound may be empty.

A value that holds ":", "," or ";", such as a time, goes in parentheses:
created_at:range:(2026-12-01T00:00:00):. Values are compared as text, and
booleans as true or false. A range compares numbers as numbers when both
sides are numbers, and text otherwise, which orders ISO times correctly.

A dashboard view's conditions may hold parameters, written {name}, such as
latency_ms:range:{slow_latency_ms}:. fill() puts in their values before the
conditions are parsed.

A slice may also be a filter condition, such as status:in:succeeded: then
it splits the entries into those that match and those that do not.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from app.core.config import PARAMETER
from app.services.metrics.entry import Entry, Value, text


class Operator(StrEnum):
    PRESENT = "present"
    IN = "in"
    NOT_IN = "not_in"
    RANGE = "range"


@dataclass(frozen=True)
class Condition:
    field: str
    operator: Operator
    values: tuple[str, ...] = ()
    # The bounds of a range, None when open.
    low: str | None = None
    high: str | None = None

    def matches(self, value: Value | None) -> bool:
        found = text(value)
        if self.operator is Operator.PRESENT:
            return found is not None
        if self.operator is Operator.IN:
            return found in self.values
        if self.operator is Operator.NOT_IN:
            return found not in self.values
        if found is None:
            return False
        return (self.low is None or _compare(self.low, found) <= 0) and (
            self.high is None or _compare(found, self.high) <= 0
        )

    def slice_value(self, entry: Entry) -> Value | None:
        """The value a slice by this condition puts the entry under."""
        value = entry.value(self.field)
        if self.operator is Operator.PRESENT:
            return value
        return self.matches(value)

    @property
    def label(self) -> str:
        """The name of the slice: the field, or the condition as written."""
        if self.operator is Operator.PRESENT:
            return self.field
        return str(self)

    def __str__(self) -> str:
        if self.operator is Operator.PRESENT:
            return self.field
        if self.operator is Operator.RANGE:
            low, high = ("" if b is None else _quote(b) for b in (self.low, self.high))
            return f"{self.field}:range:{low}:{high}"
        return f"{self.field}:{self.operator}:{','.join(map(_quote, self.values))}"


def _number(value: str) -> float | None:
    try:
        return float(value)
    except ValueError:
        return None


def _compare(a: str, b: str) -> int:
    x, y = _number(a), _number(b)
    if x is not None and y is not None:
        return (x > y) - (x < y)
    return (a > b) - (a < b)


def _quote(value: str) -> str:
    """The value in parentheses when parsing it bare would change it: it
    holds a separator, is empty, has spaces around it, or is in parentheses
    itself."""
    needed = (
        any(c in value for c in ":,;")
        or not value
        or value != value.strip()
        or (value.startswith("(") and value.endswith(")"))
    )
    return f"({value})" if needed else value


def _split(text: str, separator: str) -> list[str]:
    """Split on separator outside parentheses."""
    parts: list[str] = []
    current = ""
    depth = 0
    for char in text:
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth < 0:
                raise ValueError(f"Unbalanced ) in {text!r}")
        if char == separator and depth == 0:
            parts.append(current)
            current = ""
        else:
            current += char
    if depth != 0:
        raise ValueError(f"Unbalanced ( in {text!r}")
    parts.append(current)
    return parts


def _unquote(value: str) -> str:
    value = value.strip()
    if value.startswith("(") and value.endswith(")"):
        return value[1:-1]
    return value


def fill(text: str, values: dict[str, float]) -> str:
    """The condition with each {name} replaced by the value of that name,
    such as a viewer's threshold. KeyError names a parameter without a
    value."""
    return PARAMETER.sub(lambda m: _quote(_number_text(values[m[1]])), text)


def _number_text(value: float) -> str:
    return str(int(value)) if value.is_integer() else str(value)


def parse_one(text: str) -> Condition:
    """One condition, or ValueError saying what is wrong with it."""
    parts = _split(text.strip(), ":")
    field = parts[0].strip()
    if not field:
        raise ValueError(f"Condition {text!r} names no field")
    if len(parts) == 1:
        return Condition(field, Operator.PRESENT)
    try:
        operator = Operator(parts[1].strip())
    except ValueError as error:
        raise ValueError(
            f"Condition {text!r}: unknown operator {parts[1]!r}, "
            f"use in, not_in or range"
        ) from error
    rest = ":".join(parts[2:])
    if operator is Operator.RANGE:
        bounds = _split(rest, ":")
        if len(bounds) != 2:
            raise ValueError(f"Condition {text!r}: a range is min:max")
        low, high = (_unquote(b) or None for b in bounds)
        return Condition(field, operator, low=low, high=high)
    if operator is Operator.PRESENT:
        raise ValueError(f"Condition {text!r}: write a bare field name instead")
    values = tuple(_unquote(v) for v in _split(rest, ",") if v.strip())
    if not values:
        raise ValueError(f"Condition {text!r}: {operator} needs values")
    return Condition(field, operator, values)


def parse(texts: Iterable[str]) -> list[Condition]:
    """Every condition of the texts, each of which may hold several joined
    by ;. ValueError on the first that is wrong."""
    return [
        parse_one(part) for text in texts for part in _split(text, ";") if part.strip()
    ]


def keep(entries: Iterable[Entry], filters: list[Condition]) -> list[Entry]:
    """The entries that match every filter."""
    return [e for e in entries if all(c.matches(e.value(c.field)) for c in filters)]
