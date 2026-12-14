"""Conservative, non-executing extraction of *declared* labelled transitions.

Recognize explicit transition dictionaries and equality/choice branches.
Unsupported data flow must not masquerade as an empty or identical FSM.
"""
from __future__ import annotations

import ast
import math
import re
from collections import defaultdict
from study import digest


class Unsupported(ValueError):
    pass


def name(node):
    return node.id if isinstance(node, ast.Name) else None


def assignment(stmt):
    if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
        return name(stmt.targets[0]), stmt.value
    if isinstance(stmt, ast.AnnAssign):
        return name(stmt.target), stmt.value
    return None, None


def labels(node, constants):
    if isinstance(node, ast.Name) and node.id in constants:
        return constants[node.id]
    if isinstance(node, ast.Constant):
        if isinstance(node.value, str):
            return [node.value]
        if node.value is None:
            return []
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return [s for x in node.elts for s in labels(x, constants)]
    if isinstance(node, ast.IfExp):
        return labels(node.body, constants) + labels(node.orelse, constants)
    if isinstance(node, ast.Dict):
        return positive_weights([labels(k, constants)[0] for k in node.keys], node.values)
    if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant) and node.slice.value == 0:
        if isinstance(node.value, ast.Call):
            return labels(node.value, constants)
    if isinstance(node, ast.Call) and node.args:
        fn = node.func.attr if isinstance(node.func, ast.Attribute) else name(node.func)
        if fn in ("choice", "choices"):
            options = labels(node.args[0], constants)
            weights = next((k.value for k in node.keywords if k.arg == "weights"), None)
            if fn == "choices" and len(node.args) > 1:
                weights = node.args[1]
            if weights is not None:
                if not isinstance(weights, (ast.Tuple, ast.List)):
                    raise Unsupported("nonliteral_weights")
                return positive_weights(options, weights.elts)
            if any(k.arg in ("cum_weights", "p") for k in node.keywords):
                raise Unsupported("unsupported_weights")
            return options
    raise Unsupported("dynamic_state_expression")


def positive_weights(options, weights):
    if len(options) != len(weights) or not all(isinstance(x, ast.Constant)
            and isinstance(x.value, (int, float)) and math.isfinite(x.value) and x.value >= 0 for x in weights):
        raise Unsupported("unsupported_weights")
    return [s for s, w in zip(options, weights) if w.value > 0]


def condition(test):
    if isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq):
        a, b = test.left, test.comparators[0]
        if isinstance(a, ast.Constant):
            a, b = b, a
        if name(a) and isinstance(b, ast.Constant) and isinstance(b.value, str):
            return name(a), b.value
    return None


def branch_targets(statements, var, constants):
    """Read assignments within one explicit current-state branch, excluding its siblings."""
    dest = set()
    recognised = False
    for stmt in statements:
        target, value = assignment(stmt)
        if target and (target == var or re.search(r"(next|successor|transition|possible|option|candidate|choice)", target, re.I)):
            if re.search("weight|probab", target, re.I):
                continue
            dest.update(labels(value, constants))
            recognised = True
        elif isinstance(stmt, ast.If):
            for branch in (stmt.body, stmt.orelse):
                if branch:
                    more, ok = branch_targets(branch, var, constants)
                    recognised |= ok
                    dest.update(more)
        elif isinstance(stmt, (ast.Break, ast.Return, ast.Continue)):
            recognised = True
        elif isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
            fn = stmt.value
            if isinstance(fn.func, ast.Attribute) and fn.func.attr == "append" and fn.args:
                if name(fn.args[0]) != var:
                    dest.update(labels(fn.args[0], constants))
                    recognised = True
    return dest, recognised


def _parse(source):
    if len(source) > 150000:
        raise Unsupported("source_too_large")
    fenced = re.fullmatch(r"\s*```(?:py|python)?\s*(.*?)\s*```\s*", source, re.S | re.I)
    tree = ast.parse(fenced[1] if fenced else source)
    funcs = [x for x in tree.body if isinstance(x, ast.FunctionDef)]
    named = [x for x in funcs if x.name.lower().endswith("state_generator")]
    if len(named or funcs) != 1:
        raise Unsupported("ambiguous_generator")
    func = (named or funcs)[0]
    constants, tables, init = {}, {}, {}
    for stmt in [x for x in tree.body if isinstance(x, ast.Assign)] + func.body:
        var, value = assignment(stmt)
        if var is None:
            continue
        if isinstance(value, ast.Dict):
            tables[var] = value
        else:
            try:
                vals = labels(value, constants)
                constants[var] = vals
                if vals:
                    init[var] = vals
            except Unsupported:
                pass
    # A dictionary must actually be referenced by a subscript or .get() in this function.
    uses = set()
    for n in ast.walk(func):
        if isinstance(n, ast.Subscript) and name(n.value) in tables and name(n.slice):
            uses.add((name(n.value), name(n.slice)))
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get"
                and name(n.func.value) in tables and n.args and name(n.args[0])):
            uses.add((name(n.func.value), name(n.args[0])))
    branches = [(condition(n.test), n) for n in ast.walk(func) if isinstance(n, ast.If) and condition(n.test)]
    edges = set()
    declared = set()
    origins = defaultdict(int)
    if len(uses) == 1:
        table_name, current = next(iter(uses))
        table = tables[table_name]
        if any(a == current and not all(isinstance(s, (ast.Break, ast.Return)) for s in branch.body)
               for (a, _), branch in branches):
            raise Unsupported("mixed_table_and_branch")
        for k, v in zip(table.keys, table.values):
            if not isinstance(k, ast.Constant) or not isinstance(k.value, str) or k.value in declared:
                raise Unsupported("invalid_table_key")
            declared.add(k.value)
            dest = labels(v, constants)
            edges.update((k.value, d) for d in dest)
        method = "literal_transition_table"
    elif uses:
        raise Unsupported("multiple_transition_tables")
    elif branches:
        variables = {key[0] for key, _ in branches}
        if len(variables) != 1:
            raise Unsupported("ambiguous_conditions")
        current = next(iter(variables))
        for (_, origin), n in branches:
            origins[origin] += 1
            if origins[origin] > 1:
                raise Unsupported("multiple_conditions_for_state")
            declared.add(origin)
            destinations, known = branch_targets(n.body, current, constants)
            if not known:
                raise Unsupported("unresolved_transition_branch")
            edges.update((origin, value) for value in destinations)
            if n.orelse and not (len(n.orelse) == 1 and isinstance(n.orelse[0], ast.If)
                                and condition(n.orelse[0].test)):
                if any(not isinstance(x, (ast.Break, ast.Continue, ast.Return, ast.Pass)) for x in n.orelse):
                    raise Unsupported("nontrivial_default_branch")
        method = "state_equality_branches"
    else:
        raise Unsupported("no_explicit_topology")
    starts = set(init.get(current, ()))
    if not starts:
        raise Unsupported("unknown_initial_state")
    if not declared or not edges:
        raise Unsupported("no_explicit_edges")
    vertices = declared | starts | {x for edge in edges for x in edge}
    if not all(0 < len(x) <= 128 and x.strip() == x for x in vertices):
        raise Unsupported("invalid_label")
    reachable = set(starts)
    while True:
        expanded = reachable | {b for a, b in edges if a in reachable}
        if expanded == reachable:
            break
        reachable = expanded
    # Sorting keeps hashes independent of source style, list order, comments and variable names.
    topology = {"states": sorted(vertices), "initial": sorted(starts),
                "edges": [list(edge) for edge in sorted(edges)]}
    return {**topology, "method": method, "signature": digest(topology),
            "unreachable": sorted(vertices - reachable)}


def extract(source, selected):
    try:
        graph = _parse(source)
    except (Unsupported, SyntaxError, TypeError, RecursionError, IndexError, OverflowError, ValueError) as e:
        return {"status": "unresolved", "reason": str(e) if isinstance(e, Unsupported) else type(e).__name__}
    graph["status"] = "extracted"
    graph["outside_selection"] = sorted(set(graph["states"]) - set(selected))
    graph["missing_from_graph"] = sorted(set(selected) - set(graph["states"]))
    return graph
