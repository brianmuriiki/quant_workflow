"""Parsed BRAIN operator catalogue and operator index.

Only operators present in the cached catalogue are known. Arithmetic/logical
symbols are treated as syntax aliases, not as additional catalogue operators.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OPERATORS_PATH = ROOT / "knowledge" / "metadata" / "operators.json"

QUOTE_TRANSLATION = str.maketrans(
    {"\u201c": '"', "\u201d": '"', "\u2018": "'", "\u2019": "'"}
)

SYMBOL_ALIASES = {
    "+": "add",
    "-": "subtract",
    "*": "multiply",
    "/": "divide",
    "==": "equal",
    "!=": "not_equal",
    "<": "less",
    "<=": "less_equal",
    ">": "greater",
    ">=": "greater_equal",
    "&&": "and",
    "||": "or",
}

ALL_FAMILIES = (
    "time_series",
    "cross_sectional",
    "group",
    "vector",
    "arithmetic",
    "logical",
    "transformations",
    "regression",
    "decay",
    "filtering",
    "reduce",
    "special",
)

CATEGORY_FAMILY = {
    "Time Series": "time_series",
    "Cross Sectional": "cross_sectional",
    "Group": "group",
    "Vector": "vector",
    "Arithmetic": "arithmetic",
    "Logical": "logical",
    "Transformational": "transformations",
    "Reduce": "reduce",
    "Special": "special",
}

INFERRED_FAMILIES = {
    "ts_regression": ("regression",),
    "ts_decay_linear": ("decay",),
    "ts_target_tvr_decay": ("decay",),
    "hump": ("decay",),
    "ts_target_tvr_hump": ("decay",),
    "trade_when": ("filtering",),
    "tail": ("filtering",),
    "bucket": ("filtering",),
    "ts_backfill": ("filtering",),
}

BINARY_SYMBOL_ARITY_OPERATORS = {
    "less",
    "less_equal",
    "greater",
    "greater_equal",
    "equal",
    "not_equal",
    "and",
    "or",
    "in",
}


def _split_params(text):
    """Split a signature parameter list respecting nested parens/quotes."""
    params = []
    current = []
    depth = 0
    quote = None

    for character in text:
        if quote:
            current.append(character)
            if character == quote:
                quote = None
            continue

        if character in ("'", '"'):
            quote = character
            current.append(character)
            continue

        if character == "(":
            depth += 1
        elif character == ")":
            depth -= 1

        if character == "," and depth == 0:
            params.append("".join(current).strip())
            current = []
        else:
            current.append(character)

    if current or text.strip():
        params.append("".join(current).strip())

    return [param for param in params if param]


def _extract_first_parenthesised(text, start):
    depth = 0
    quote = None

    for index in range(start, len(text)):
        character = text[index]

        if quote:
            if character == quote:
                quote = None
            continue

        if character in ("'", '"'):
            quote = character
            continue

        if character == "(":
            depth += 1
        elif character == ")":
            depth -= 1
            if depth == 0:
                return text[start + 1 : index]

    return None


def parse_definition(name, definition):
    """Parse operator definition into positional/named parameter metadata."""
    text = (definition or "").translate(QUOTE_TRANSLATION)
    pattern = re.compile(re.escape(name) + r"\s*\(", re.IGNORECASE)

    positional = []
    named = {}
    variadic = False
    parsed_any = False

    for match in pattern.finditer(text):
        open_index = text.find("(", match.start())
        inner = _extract_first_parenthesised(text, open_index)

        if inner is None:
            continue

        parsed_any = True

        for raw in _split_params(inner):
            parameter = raw.strip()

            if not parameter:
                continue

            if parameter in ("...", "..") or parameter.startswith("..."):
                variadic = True
                continue

            if "=" in parameter:
                key, default = parameter.split("=", 1)
                key = re.sub(r"\s+", "", key.strip()).lower()
                named[key] = default.strip()
            elif re.fullmatch(r"\.+", parameter):
                variadic = True
            else:
                key = re.sub(r"\s+", "", parameter).lower()
                if key and key not in positional:
                    positional.append(key)

    has_signature = parsed_any

    if not has_signature and name in BINARY_SYMBOL_ARITY_OPERATORS:
        positional = ["x", "y"]
        has_signature = True

    min_args = len(positional)
    max_args = None if variadic else len(positional) + len(named)
    allowed_named = set(named) | set(positional)

    return {
        "has_signature": has_signature,
        "positional_params": positional,
        "named_params": named,
        "variadic": variadic,
        "min_args": min_args,
        "max_args": max_args,
        "allowed_named": sorted(allowed_named),
    }


def operator_families(name, category):
    families = []

    primary = CATEGORY_FAMILY.get(category)

    if primary:
        families.append(primary)

    for inferred in INFERRED_FAMILIES.get(name, ()):
        if inferred not in families:
            families.append(inferred)

    return families


class OperatorIndex:
    """Index of catalogue operators with parsed signatures."""

    def __init__(self, operators):
        self.entries = {}
        self.duplicates = []

        for entry in operators:
            if not isinstance(entry, dict) or not entry.get("name"):
                continue

            name = str(entry["name"]).lower()

            if name in self.entries:
                self.duplicates.append(name)

            category = entry.get("category") or ""
            signature = parse_definition(name, entry.get("definition"))

            self.entries[name] = {
                "name": name,
                "category": category,
                "families": operator_families(name, category),
                "definition": entry.get("definition"),
                "description": entry.get("description"),
                "scope": entry.get("scope", []),
                "level": entry.get("level"),
                "signature": signature,
            }

    def has(self, name):
        return str(name).lower() in self.entries

    def get(self, name):
        return self.entries.get(str(name).lower())

    def names(self):
        return sorted(self.entries)

    def family_counts(self):
        counts = {}

        for entry in self.entries.values():
            for family in entry["families"]:
                counts[family] = counts.get(family, 0) + 1

        return dict(sorted(counts.items()))

    def category_counts(self):
        counts = {}

        for entry in self.entries.values():
            key = entry["category"] or "Unknown"
            counts[key] = counts.get(key, 0) + 1

        return dict(sorted(counts.items()))

    def summary(self):
        return {
            "operator_count": len(self.entries),
            "category_counts": self.category_counts(),
            "family_counts": self.family_counts(),
            "duplicate_names": sorted(set(self.duplicates)),
            "symbols_are_not_counted_as_operators": True,
        }


def load_operator_index(path=DEFAULT_OPERATORS_PATH):
    with Path(path).open(encoding="utf-8") as file:
        operators = json.load(file)

    if not isinstance(operators, list):
        raise ValueError("Operator catalogue must be a list.")

    return OperatorIndex(operators)
