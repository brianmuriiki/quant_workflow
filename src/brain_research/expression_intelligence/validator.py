"""Fast Expression syntax validation and fingerprinting.

The validator never rewrites the user's expression. It reports structured
errors and warnings and computes a deterministic fingerprint.
"""

from __future__ import annotations

import hashlib
import re

from brain_research.expression_intelligence.operators import SYMBOL_ALIASES

ALLOWED_PLATFORM_IDENTIFIERS = {
    "industry",
    "sector",
    "subindustry",
    "market",
    "country",
    "exchange",
    "currency",
    "universe",
}

CONSTANTS = {"true", "false", "nan", "inf"}

TWO_CHAR_OPERATORS = ("<=", ">=", "==", "!=", "&&", "||")
ONE_CHAR_OPERATORS = set("+-*/<>!()?,:=")


class ExpressionSyntaxError(Exception):
    def __init__(self, message, position):
        super().__init__(message)
        self.message = message
        self.position = position


def tokenize(expression):
    tokens = []
    index = 0
    length = len(expression)

    while index < length:
        character = expression[index]

        if character.isspace():
            index += 1
            continue

        if character.isdigit() or (
            character == "."
            and index + 1 < length
            and expression[index + 1].isdigit()
        ):
            start = index
            while index < length and (
                expression[index].isdigit() or expression[index] == "."
            ):
                index += 1
            if index < length and expression[index] in "eE":
                index += 1
                if index < length and expression[index] in "+-":
                    index += 1
                while index < length and expression[index].isdigit():
                    index += 1
            tokens.append(("NUMBER", expression[start:index], start))
            continue

        if character.isalpha() or character == "_":
            start = index
            while index < length and (
                expression[index].isalnum() or expression[index] == "_"
            ):
                index += 1
            tokens.append(("IDENT", expression[start:index], start))
            continue

        if character in ("'", '"'):
            quote = character
            start = index
            index += 1
            value = []
            while index < length and expression[index] != quote:
                if expression[index] == "\\" and index + 1 < length:
                    index += 1
                value.append(expression[index])
                index += 1
            if index >= length:
                raise ExpressionSyntaxError(
                    "Unterminated string literal.", start
                )
            index += 1
            tokens.append(("STRING", "".join(value), start))
            continue

        two = expression[index : index + 2]
        if two in TWO_CHAR_OPERATORS:
            tokens.append(("OP", two, index))
            index += 2
            continue

        if character in ONE_CHAR_OPERATORS:
            tokens.append(("OP", character, index))
            index += 1
            continue

        raise ExpressionSyntaxError(
            f"Unexpected character {character!r}.", index
        )

    tokens.append(("EOF", None, length))
    return tokens


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.index = 0

    def peek(self, offset=0):
        position = min(self.index + offset, len(self.tokens) - 1)
        return self.tokens[position]

    def advance(self):
        token = self.peek()
        self.index += 1
        return token

    def expect(self, value):
        kind, token_value, position = self.peek()

        if token_value != value:
            raise ExpressionSyntaxError(
                f"Expected {value!r}, found {token_value!r}.", position
            )

        self.index += 1
        return token_value

    def parse(self):
        node = self.parse_expression()

        if self.peek()[0] != "EOF":
            _, value, position = self.peek()
            raise ExpressionSyntaxError(
                f"Unexpected token {value!r}.", position
            )

        return node

    def parse_expression(self):
        condition = self.parse_or()

        if self.peek()[1] == "?":
            self.advance()
            when_true = self.parse_expression()
            self.expect(":")
            when_false = self.parse_expression()
            return ("ternary", condition, when_true, when_false)

        return condition

    def _binary_level(self, next_method, operators):
        node = next_method()

        while True:
            kind, value, _ = self.peek()

            if kind == "OP" and value in operators:
                self.advance()
                right = next_method()
                node = ("bin", value, node, right)
            else:
                return node

    def parse_or(self):
        return self._binary_level(self.parse_and, {"||"})

    def parse_and(self):
        return self._binary_level(self.parse_equality, {"&&"})

    def parse_equality(self):
        return self._binary_level(
            self.parse_comparison, {"==", "!="}
        )

    def parse_comparison(self):
        return self._binary_level(
            self.parse_additive, {"<", "<=", ">", ">="}
        )

    def parse_additive(self):
        return self._binary_level(self.parse_multiplicative, {"+", "-"})

    def parse_multiplicative(self):
        return self._binary_level(self.parse_unary, {"*", "/"})

    def parse_unary(self):
        kind, value, position = self.peek()

        if kind == "OP" and value in {"!", "-", "+"}:
            self.advance()
            operand = self.parse_unary()
            return ("unary", value, operand, position)

        return self.parse_primary()

    def parse_primary(self):
        kind, value, position = self.advance()

        if kind == "NUMBER":
            try:
                number = float(value)
            except ValueError as exc:
                raise ExpressionSyntaxError(
                    f"Invalid number {value!r}.", position
                ) from exc
            return ("number", number)

        if kind == "STRING":
            return ("string", value)

        if kind == "IDENT":
            if self.peek()[1] == "(":
                self.advance()
                arguments = []

                if self.peek()[1] == ")":
                    self.advance()
                    return ("call", value, arguments, position)

                while True:
                    argument_name = None
                    if (
                        self.peek()[0] == "IDENT"
                        and self.peek(1)[1] == "="
                    ):
                        argument_name = self.peek()[1].lower()
                        self.advance()
                        self.advance()

                    argument_node = self.parse_expression()
                    arguments.append((argument_name, argument_node))

                    if self.peek()[1] == ",":
                        self.advance()
                        continue

                    self.expect(")")
                    break

                return ("call", value, arguments, position)

            lowered = value.lower()

            if lowered in CONSTANTS:
                return ("constant", lowered)

            return ("ident", value, position)

        if kind == "OP" and value == "(":
            node = self.parse_expression()
            self.expect(")")
            return node

        raise ExpressionSyntaxError(
            f"Unexpected token {value!r}.", position
        )


def expression_fingerprint(expression):
    """Deterministic fingerprint of an expression (whitespace normalized)."""
    normalized = re.sub(r"\s+", "", expression or "")
    raw = f"expression:{normalized}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _canonical_ast(node):
    """Canonicalize an AST node for structural equivalence checks.

    Commutative binary/call ops sort child representations so
    ``add(a, b)`` and ``add(b, a)`` share the same canonical AST fingerprint.
    """
    kind = node[0]
    if kind == "number":
        return ("num", round(float(node[1]), 10))
    if kind == "string":
        return ("str", node[1])
    if kind == "constant":
        return ("const", node[1])
    if kind == "ident":
        return ("id", node[1])
    if kind == "unary":
        return ("un", node[1], _canonical_ast(node[2]))
    if kind == "bin":
        op = node[1]
        left = _canonical_ast(node[2])
        right = _canonical_ast(node[3])
        if op in {"+", "*", "==", "!=", "&&", "||"}:
            ordered = tuple(sorted((left, right), key=repr))
            return ("bin", op, ordered[0], ordered[1])
        return ("bin", op, left, right)
    if kind == "ternary":
        return ("tern", _canonical_ast(node[1]), _canonical_ast(node[2]), _canonical_ast(node[3]))
    if kind == "call":
        name = node[1].lower()
        pos = []
        named = []
        for arg_name, arg_node in node[2]:
            canon = _canonical_ast(arg_node)
            if arg_name is None:
                pos.append(canon)
            else:
                named.append((arg_name.lower(), canon))
        if name in {"add", "multiply", "max", "min", "and", "or", "equal", "not_equal"} and not named:
            pos = sorted(pos, key=repr)
        named = sorted(named, key=lambda pair: (pair[0], repr(pair[1])))
        return ("call", name, tuple(pos), tuple(named))
    return (kind,)


def canonical_ast_fingerprint(expression):
    """Return a SHA-256 fingerprint of the canonicalized expression AST."""
    if not isinstance(expression, str) or not expression.strip():
        return hashlib.sha256(b"ast:empty").hexdigest()
    try:
        ast = Parser(tokenize(expression)).parse()
    except ExpressionSyntaxError:
        return expression_fingerprint(expression)
    payload = repr(_canonical_ast(ast)).encode("utf-8")
    return hashlib.sha256(b"ast:" + payload).hexdigest()


def ast_operator_sequence(expression):
    """Return ordered list of function call operator names in an expression."""
    if not isinstance(expression, str) or not expression.strip():
        return []
    try:
        ast = Parser(tokenize(expression)).parse()
    except ExpressionSyntaxError:
        return []
    calls = []

    def _collect(node):
        if node[0] == "call":
            calls.append(node[1].lower())

    _walk(ast, _collect)
    return calls


def _walk(node, callback):
    callback(node)
    kind = node[0]

    if kind == "call":
        for _, argument in node[2]:
            _walk(argument, callback)
    elif kind == "bin":
        _walk(node[2], callback)
        _walk(node[3], callback)
    elif kind == "unary":
        _walk(node[2], callback)
    elif kind == "ternary":
        _walk(node[1], callback)
        _walk(node[2], callback)
        _walk(node[3], callback)


def _unreduced_fields(node, vector_field_ids, operator_index):
    """Return VECTOR fields used anywhere outside a ``vec_*`` operator call."""
    kind = node[0]
    if kind == "ident":
        return {node[1]} & vector_field_ids
    if kind == "call":
        entry = operator_index.get(node[1].lower())
        if entry is not None and "vector" in entry["families"]:
            return set()
        children = [argument for _, argument in node[2]]
    elif kind == "bin":
        children = [node[2], node[3]]
    elif kind == "unary":
        children = [node[2]]
    elif kind == "ternary":
        children = [node[1], node[2], node[3]]
    else:
        children = []
    return set().union(*(
        _unreduced_fields(child, vector_field_ids, operator_index)
        for child in children
    ))


def _parse_field_count_rule(field_count_rule):
    """Return ``(min_fields, max_fields)`` or ``None`` for unrestricted.

    Supported values:
    * ``None`` / ``False`` / ``"legacy"`` / ``"unrestricted"``: no count check
    * ``True`` / ``"2_or_3"`` / ``"strict"``: exactly 2 or 3 distinct fields
    * ``(min, max)`` tuple/list or ``{"min": n, "max": m}``
    """
    if field_count_rule in (None, False, "", "legacy", "unrestricted"):
        return None
    if field_count_rule in (True, "2_or_3", "strict", "two_or_three"):
        return (2, 3)
    if isinstance(field_count_rule, (tuple, list)) and len(
        field_count_rule
    ) == 2:
        return (int(field_count_rule[0]), int(field_count_rule[1]))
    if isinstance(field_count_rule, dict):
        return (
            int(field_count_rule.get("min", 2)),
            int(field_count_rule.get("max", 3)),
        )
    raise ValueError(
        f"Unsupported field_count_rule: {field_count_rule!r}"
    )


def validate_expression(
    expression,
    field_catalogue,
    operator_index,
    *,
    field_count_rule=None,
    max_operators=None,
):
    """Validate an expression against the local field/operator catalogues.

    ``field_count_rule`` enforces distinct data-field count (e.g. ``"2_or_3"``).
    ``max_operators`` enforces the maximum count of verified BRAIN function
    operators in the AST (default ``None`` for backward compatibility with
    archived expressions; strict callers pass ``8``). Raw arithmetic symbols
    (``+``, ``-``, ``*``, ``/``) are syntax aliases and are NOT counted as
    BRAIN function operators against ``max_operators``.
    """
    original = expression
    errors = []
    warnings = []
    fields_used = set()
    function_operators = []
    symbol_operators = []
    unary_symbols = []
    unknown_operators = set()
    unknown_fields = set()
    constants_used = set()
    platform_identifiers = set()
    operator_families = {}
    field_advice = set()

    fingerprint = expression_fingerprint(original)
    count_rule = _parse_field_count_rule(field_count_rule)
    op_limit = int(max_operators) if max_operators is not None else None

    if not isinstance(original, str) or not original.strip():
        return {
            "valid": False,
            "validation_result": "invalid",
            "rejection_reason": "Expression must not be empty.",
            "expression": original,
            "fingerprint": fingerprint,
            "canonical_ast_fingerprint": canonical_ast_fingerprint(original),
            "errors": [{
                "code": "empty_expression",
                "message": "Expression must not be empty.",
            }],
            "warnings": [],
            "operators": [],
            "function_operators": [],
            "symbol_operators": [],
            "operator_count": 0,
            "unique_operator_count": 0,
            "symbol_operator_count": 0,
            "operator_usage_count": 0,
            "max_operators": op_limit,
            "operator_limit_compliant": True,
            "operator_families": {},
            "unknown_operators": [],
            "fields": [],
            "field_details": [],
            "field_count": 0,
            "distinct_field_count": 0,
            "field_count_rule": list(count_rule) if count_rule else None,
            "field_count_compliant": False,
            "unknown_fields": [],
            "platform_identifiers": [],
            "constants_used": [],
        }

    try:
        tokens = tokenize(original)
        ast = Parser(tokens).parse()
    except ExpressionSyntaxError as exc:
        return {
            "valid": False,
            "validation_result": "invalid",
            "rejection_reason": exc.message,
            "expression": original,
            "fingerprint": fingerprint,
            "canonical_ast_fingerprint": canonical_ast_fingerprint(original),
            "errors": [{
                "code": "syntax_error",
                "message": exc.message,
                "position": exc.position,
            }],
            "warnings": [],
            "operators": [],
            "function_operators": [],
            "symbol_operators": [],
            "operator_count": 0,
            "unique_operator_count": 0,
            "symbol_operator_count": 0,
            "operator_usage_count": 0,
            "max_operators": op_limit,
            "operator_limit_compliant": True,
            "operator_families": {},
            "unknown_operators": [],
            "fields": [],
            "field_details": [],
            "field_count": 0,
            "distinct_field_count": 0,
            "field_count_rule": list(count_rule) if count_rule else None,
            "field_count_compliant": False,
            "unknown_fields": [],
            "platform_identifiers": [],
            "constants_used": [],
        }

    fields_by_id = {
        str(field.get("id")): field
        for field in field_catalogue.get("fields", [])
        if isinstance(field, dict) and field.get("id")
    }

    def collect(node):
        kind = node[0]

        if kind == "constant":
            constants_used.add(node[1])
        elif kind == "ident":
            identifier = node[1]

            # Grouping keywords win over catalogue entries: BRAIN also lists
            # them as GROUP fields (dataset pv1), but they are not data fields
            # and need no per-region compatibility evidence.
            if identifier.lower() in ALLOWED_PLATFORM_IDENTIFIERS:
                platform_identifiers.add(identifier.lower())
            elif identifier in field_ids:
                fields_used.add(identifier)
            else:
                unknown_fields.add(identifier)
                errors.append({
                    "code": "unknown_field",
                    "message": (
                        f"Field {identifier!r} is not present in the "
                        "local field catalogue."
                    ),
                    "position": node[2],
                })
        elif kind == "call":
            name = node[1]
            lowered = name.lower()
            function_operators.append(lowered)
            arguments = node[2]
            entry = operator_index.get(lowered)

            if entry is None:
                unknown_operators.add(lowered)
                errors.append({
                    "code": "unknown_operator",
                    "message": (
                        f"Operator {name!r} is not present in the "
                        "local operator catalogue."
                    ),
                    "position": node[3],
                })
                return

            for family in entry["families"]:
                operator_families[family] = (
                    operator_families.get(family, 0) + 1
                )

            signature = entry["signature"]
            named_arguments = [
                argument_name
                for argument_name, _ in arguments
                if argument_name is not None
            ]
            seen_named = set()

            for argument_name in named_arguments:
                if argument_name in seen_named:
                    errors.append({
                        "code": "duplicate_named_argument",
                        "message": (
                            f"Duplicate named argument "
                            f"{argument_name!r} for operator {lowered!r}."
                        ),
                        "position": node[3],
                    })
                seen_named.add(argument_name)

                if argument_name not in signature["allowed_named"]:
                    errors.append({
                        "code": "unknown_named_argument",
                        "message": (
                            f"Operator {lowered!r} has no parameter "
                            f"{argument_name!r}."
                        ),
                        "position": node[3],
                    })

            if not signature["has_signature"]:
                warnings.append({
                    "code": "operator_signature_unavailable",
                    "message": (
                        f"Catalogue definition for operator {lowered!r} "
                        "has no parseable signature; arity not checked."
                    ),
                })
                return

            provided = len(arguments)
            min_args = signature["min_args"]
            max_args = signature["max_args"]

            if provided < min_args:
                errors.append({
                    "code": "wrong_argument_count",
                    "message": (
                        f"Operator {lowered!r} requires at least "
                        f"{min_args} argument(s), got {provided}."
                    ),
                    "position": node[3],
                })

            if max_args is not None and provided > max_args:
                errors.append({
                    "code": "wrong_argument_count",
                    "message": (
                        f"Operator {lowered!r} accepts at most "
                        f"{max_args} argument(s), got {provided}."
                    ),
                    "position": node[3],
                })

            for _, argument_node in arguments:
                if argument_node[0] == "ident":
                    referenced = fields_by_id.get(argument_node[1])
                    if referenced is None:
                        continue
                    field_type = str(
                        referenced.get("type") or ""
                    ).upper()
                    is_vector_call = "vector" in entry["families"]
                    if is_vector_call and field_type and field_type != "VECTOR":
                        field_advice.add((
                            lowered,
                            argument_node[1],
                            field_type,
                            "vector_operator_on_non_vector_field",
                        ))

            if entry["scope"] and "REGULAR" not in entry["scope"]:
                warnings.append({
                    "code": "operator_scope_warning",
                    "message": (
                        f"Operator {lowered!r} scope is "
                        f"{entry['scope']} and does not include REGULAR."
                    ),
                })

        elif kind == "bin":
            symbol = node[1]
            canonical = SYMBOL_ALIASES.get(symbol)

            if canonical:
                if operator_index.has(canonical):
                    symbol_operators.append(canonical)
                    entry = operator_index.get(canonical)
                    for family in entry["families"]:
                        operator_families[family] = (
                            operator_families.get(family, 0) + 1
                        )
                else:
                    unknown_operators.add(canonical)
                    errors.append({
                        "code": "unknown_operator",
                        "message": (
                            f"Symbol {symbol!r} maps to operator "
                            f"{canonical!r}, which is not in the local "
                            "operator catalogue."
                        ),
                    })
            else:
                errors.append({
                    "code": "unsupported_operator",
                    "message": f"Unsupported operator symbol {symbol!r}.",
                })

        elif kind == "unary":
            symbol = node[1]

            if symbol == "!":
                if operator_index.has("not"):
                    symbol_operators.append("not")
                else:
                    unknown_operators.add("not")
                    errors.append({
                        "code": "unknown_operator",
                        "message": (
                            "Symbol '!' maps to operator 'not', which "
                            "is not in the local operator catalogue."
                        ),
                    })
            elif symbol == "-":
                unary_symbols.append("unary_negation")
            elif symbol == "+":
                unary_symbols.append("unary_plus")

    field_ids = set(fields_by_id)
    _walk(ast, collect)

    vector_field_ids = {
        field_id for field_id in fields_used
        if str(fields_by_id[field_id].get("type") or "").upper() == "VECTOR"
    }
    for field_id in sorted(
        _unreduced_fields(ast, vector_field_ids, operator_index)
    ):
        errors.append({
            "code": "vector_field_not_reduced",
            "message": (
                f"VECTOR field {field_id!r} must be reduced with a vector "
                "operator such as vec_avg() before any other use."
            ),
        })

    for operator_name, field_id, field_type, reason in sorted(field_advice):
        warnings.append({
            "code": "field_type_advisory",
            "message": (
                f"Possible field type mismatch: operator "
                f"{operator_name!r} receives field {field_id!r} of type "
                f"{field_type} ({reason}). This is advisory because "
                "operator argument types are not in the local operator "
                "catalogue."
            ),
        })

    all_operators = sorted(
        set(function_operators) | set(symbol_operators)
    )
    # Strictly count verified BRAIN operator function calls in the AST.
    # Raw infix arithmetic/logical symbols (+, -, *, /, <, >, etc.) are
    # syntax aliases and are NOT counted against max_operators.
    brain_operator_count = len(function_operators)
    unique_operator_count = len(set(function_operators))
    symbol_operator_count = len(symbol_operators)
    operator_usage_count = brain_operator_count + symbol_operator_count

    operator_limit_compliant = True
    if op_limit is not None and brain_operator_count > op_limit:
        operator_limit_compliant = False
        errors.append({
            "code": "operator_limit_exceeded",
            "message": (
                f"Expression contains {brain_operator_count} BRAIN operator "
                f"calls, exceeding maximum allowed ({op_limit})."
            ),
            "operator_count": brain_operator_count,
            "max_operators": op_limit,
        })

    distinct_field_count = len(fields_used)
    field_count_compliant = True
    if count_rule is not None:
        minimum, maximum = count_rule
        field_count_compliant = minimum <= distinct_field_count <= maximum
        if distinct_field_count < minimum:
            errors.append({
                "code": "insufficient_distinct_fields",
                "message": (
                    f"Expression must use at least {minimum} distinct data "
                    f"fields; found {distinct_field_count}. Duplicate "
                    "references to the same field count once."
                ),
                "distinct_field_count": distinct_field_count,
                "min_fields": minimum,
                "max_fields": maximum,
            })
        elif distinct_field_count > maximum:
            errors.append({
                "code": "too_many_distinct_fields",
                "message": (
                    f"Expression must use at most {maximum} distinct data "
                    f"fields; found {distinct_field_count}."
                ),
                "distinct_field_count": distinct_field_count,
                "min_fields": minimum,
                "max_fields": maximum,
            })

    field_details = []

    for field_id in sorted(fields_used):
        field = fields_by_id[field_id]
        field_details.append({
            "id": field_id,
            "type": field.get("type"),
            "dataset_id": field.get("dataset_id"),
            "category": field.get("category"),
            "subcategory": field.get("subcategory"),
            "description": field.get("description"),
            "compatibility": field.get("compatibility", []),
        })

    canon_fp = hashlib.sha256(
        b"ast:" + repr(_canonical_ast(ast)).encode("utf-8")
    ).hexdigest()
    is_valid = len(errors) == 0
    rejection_reason = (
        "; ".join(error["message"] for error in errors[:5])
        if errors else None
    )

    return {
        "valid": is_valid,
        "validation_result": "valid" if is_valid else "invalid",
        "rejection_reason": rejection_reason,
        "expression": original,
        "normalized_expression": re.sub(r"\s+", "", original),
        "fingerprint": fingerprint,
        "canonical_ast_fingerprint": canon_fp,
        "errors": errors,
        "warnings": warnings,
        "operators": all_operators,
        "function_operators": sorted(set(function_operators)),
        "symbol_operators": sorted(set(symbol_operators)),
        "unary_symbols": sorted(set(unary_symbols)),
        "operator_count": brain_operator_count,
        "brain_operator_count": brain_operator_count,
        "unique_operator_count": unique_operator_count,
        "symbol_operator_count": symbol_operator_count,
        "operator_usage_count": operator_usage_count,
        "max_operators": op_limit,
        "operator_limit_compliant": operator_limit_compliant,
        "operator_families": dict(sorted(operator_families.items())),
        "unknown_operators": sorted(unknown_operators),
        "fields": sorted(fields_used),
        "field_details": field_details,
        "field_count": distinct_field_count,
        "distinct_field_count": distinct_field_count,
        "field_count_rule": list(count_rule) if count_rule else None,
        "field_count_compliant": field_count_compliant,
        "field_types": {
            field_type: sum(
                1
                for detail in field_details
                if detail.get("type") == field_type
            )
            for field_type in sorted({
                str(detail.get("type"))
                for detail in field_details
            })
        },
        "unknown_fields": sorted(unknown_fields),
        "platform_identifiers": sorted(platform_identifiers),
        "constants_used": sorted(constants_used),
    }
