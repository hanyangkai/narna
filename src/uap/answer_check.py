"""Check the arithmetic an answer shows. Models write the right formula and then the wrong result."""

from __future__ import annotations

import math
import re

from .file_maker import _number

_UNITS = {"k": 1e3, "nghìn": 1e3, "ngàn": 1e3, "tr": 1e6, "triệu": 1e6, "tỷ": 1e9, "tỉ": 1e9}
_NUM = r"\d[\d.,]*\d|\d"
_TOKEN = re.compile(rf"(?P<num>{_NUM})\s*(?P<unit>k|nghìn|ngàn|triệu|tr|tỷ|tỉ|%|vnđ|vnd|đồng|đ)?(?!\w|[.,]\d)|(?P<op>[+\-−–×*/÷=≈]|\bx\b)", re.I)


def _show(value: float) -> str:
    text = f"{value:,.2f}".rstrip("0").rstrip(".") if value != int(value) else f"{value:,.0f}"
    return text.replace(",", " ").replace(".", ",").replace(" ", ".")


def _tokens(text: str) -> list[tuple[str, float | str]]:
    out: list[tuple[str, float | str]] = []
    for match in _TOKEN.finditer(text):
        if match["op"]:
            op = {"−": "-", "–": "-", "×": "*", "x": "*", "X": "*", "÷": "/", "≈": "="}.get(match["op"], match["op"])
            out.append(("op", op))
            continue
        number = _number(match["num"])
        if number is None:
            return []
        unit = (match["unit"] or "").lower()
        out.append(("num", number / 100 if unit == "%" else number * _UNITS.get(unit, 1)))
    return out


def _compute(tokens: list[tuple[str, float | str]]) -> float | None:
    """Value of number, operator, number... None when it is not a plain calculation."""
    if len(tokens) < 3 or len(tokens) % 2 == 0:
        return None
    if any((kind == "num") != (index % 2 == 0) for index, (kind, _value) in enumerate(tokens)):
        return None
    terms = [float(tokens[0][1])]
    for index in range(1, len(tokens), 2):
        op, value = tokens[index][1], float(tokens[index + 1][1])
        if op == "*":
            terms[-1] *= value
        elif op == "/":
            if not value:
                return None
            terms[-1] /= value
        elif op in {"+", "-"}:
            terms.append(value if op == "+" else -value)
        else:
            return None
    return sum(terms)


def math_errors(answer: str) -> list[str]:
    """Each wrong calculation in the answer, with the correct result."""
    found: list[str] = []
    for line in re.sub(r"```.*?```", "", str(answer or ""), flags=re.S).splitlines():
        text = line.replace("\\times", "×").replace("\\%", "%").replace("$", "").replace("**", "")
        # A note in brackets names the number before it. Brackets with a calculation inside are left to people.
        text = re.sub(r"\([^()\d]*\)", " ", text)
        if "(" not in text or not re.search(r"\([^)]*[-+×*/x][^)]*\)[^=≈]*[=≈]", text):
            for part in re.split(r"[;:|]|[.,]\s", text):
                sides = re.split(r"[=≈]", part)
                for left, right in zip(sides, sides[1:]):
                    value, given = _compute(_tokens(left)), _tokens(right)
                    if value is None or not given or given[0][0] != "num" or (len(given) > 1 and given[1][0] == "op"):
                        continue
                    shown = float(given[0][1])
                    loose = max(abs(value) * 0.015, 0.011 if shown != int(shown) else 0.999 if value != int(value) else 0.0)
                    exact = value == int(value) and shown == int(shown) and "≈" not in part and abs(value) < 1e6
                    if abs(value - shown) > (0.0 if exact else loose):
                        found.append(f"{left.strip(' -•')} = {_show(value)}, not {_show(shown)}")
        for match in re.finditer(rf"({_NUM})(?:[^\d\n]{{0,40}})làm tròn( lên)?[^\d\n]{{0,25}}({_NUM})", text, re.I):
            exact_value, rounded = _number(match[1]), _number(match[3])
            if not isinstance(exact_value, float) or rounded is None or abs(rounded - exact_value) > 5:
                continue
            allowed = {math.ceil(exact_value)} if match[2] else {math.floor(exact_value), math.ceil(exact_value), round(exact_value, 1)}
            if rounded not in allowed:
                found.append(f"{match[1]} rounded{' up' if match[2] else ''} is {math.ceil(exact_value) if match[2] else round(exact_value)}, not {match[3]}")
    return list(dict.fromkeys(found))[:6]
