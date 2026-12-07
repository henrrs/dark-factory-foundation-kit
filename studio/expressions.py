"""Closed expression interpreter. Attribute syntax selects JSON object keys only."""

import ast
import operator
import re
from .wire import need, Problem

OPS = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
}


def expression(source, scope, path, *, validate=False):
    need(isinstance(source, str) and 0 < len(source) <= 400, path, "expected bounded expression")
    # Restrict literal spellings so grammar translation never rewrites quoted data.
    strings = re.findall(r'"[^"]*"|\x27[^\x27]*\x27', source)
    need(
        all(re.fullmatch(r"""["'][A-Za-z0-9_ .-]*["']""", s) for s in strings),
        path,
        "unsupported string literal",
    )
    code = source.replace("&&", " and ").replace("||", " or ")
    ternary = re.fullmatch(r"([^?]+)\?([^?:]+):([^?:]+)", code)
    if ternary:
        cond, a, b = ternary.groups()
        code = f"{a.strip()} if {cond.strip()} else {b.strip()}"
    try:
        node = ast.parse(code.strip(), mode="eval").body
    except (SyntaxError, ValueError, RecursionError) as exc:
        raise Problem(path, "invalid expression") from exc
    need(sum(1 for _ in ast.walk(node)) <= 64, path, "expression too complex")

    def visit(n):
        if isinstance(n, ast.Constant) and type(n.value) in (bool, str, int, float, type(None)):
            return n.value
        if isinstance(n, ast.Name):
            literals = {"true": True, "false": False, "null": None}
            if n.id in literals:
                return literals[n.id]
            need(n.id in scope, path, "unknown expression name")
            return scope[n.id]
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "len":
            need(len(n.args) == 1 and not n.keywords, path, "len expects one value")
            value = visit(n.args[0])
            need(validate or isinstance(value, (str, list, dict)), path,
                 "len supports text, arrays, and objects")
            return 0 if validate else len(value)
        if isinstance(n, ast.Attribute):
            obj = visit(n.value)
            need(isinstance(obj, dict) and n.attr in obj, path, f"unknown field {n.attr}")
            return obj[n.attr]
        if isinstance(n, ast.Compare) and len(n.ops) == 1 and type(n.ops[0]) in OPS:
            a, b = visit(n.left), visit(n.comparators[0])
            if validate:
                return True
            numeric = type(a) in (int, float) and type(b) in (int, float)
            need(numeric or type(a) is type(b), path, "incompatible operands")
            try:
                return OPS[type(n.ops[0])](a, b)
            except TypeError as exc:
                raise Problem(path, "unordered operands") from exc
        if isinstance(n, ast.BoolOp) and isinstance(n.op, (ast.And, ast.Or)):
            values = [visit(item) for item in n.values]
            need(validate or all(type(x) is bool for x in values), path, "expected boolean operands")
            return all(values) if isinstance(n.op, ast.And) else any(values)
        if isinstance(n, ast.IfExp):
            cond = visit(n.test)
            need(validate or type(cond) is bool, path, "expected boolean condition")
            if validate:
                visit(n.body)
                visit(n.orelse)
                return None
            return visit(n.body if cond else n.orelse)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not):
            x = visit(n.operand)
            need(validate or type(x) is bool, path, "expected boolean operand")
            return not x
        if (
            isinstance(n, ast.UnaryOp)
            and isinstance(n.op, ast.USub)
            and isinstance(n.operand, ast.Constant)
            and type(n.operand.value) in (int, float)
        ):
            return -n.operand.value
        raise Problem(path, "unsupported expression operation")

    return visit(node)
