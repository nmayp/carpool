"""Small syntactic return slice for retrieval experiments, without executing code."""
import ast
import re


def phrase(node):
    words = re.sub(r"([a-z])([A-Z])", r"\1 \2", ast.unparse(node)).replace("_", " ")
    return " ".join(words.split())


def local_nodes(fn):
    pending = list(fn.body)
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            continue
        yield node
        pending.extend(ast.iter_child_nodes(node))


def views(code):
    try:
        fn = ast.parse(code).body[0]
    except (SyntaxError, ValueError):
        return {key: code.splitlines()[0] for key in ("returns", "slice", "prefix", "doc")}
    if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
        raise ValueError("expected a function")
    nodes = sorted((n for n in local_nodes(fn) if isinstance(n, (ast.Return, ast.Assign, ast.AnnAssign))
                    and n.value is not None), key=lambda n: (n.lineno, n.col_offset))
    returns = [n for n in nodes if isinstance(n, ast.Return)]
    chosen = set(returns)
    needed = {n.id for root in returns for n in ast.walk(root.value) if isinstance(n, ast.Name)}
    for stmt in reversed(nodes):
        if isinstance(stmt, ast.Return):
            continue
        targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
        writes = {n.id for t in targets for n in ast.walk(t)
                  if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
        if writes & needed:
            chosen.add(stmt)
            needed.update(n.id for n in ast.walk(stmt.value) if isinstance(n, ast.Name))
    def render(stmts):
        return " ; ".join(phrase(n.value) for n in stmts) or "no explicit value"
    sliced = render(n for n in nodes if n in chosen)
    prefix = " ".join(render(nodes).split()[:len(sliced.split())])
    return {"returns": render(returns), "slice": sliced, "prefix": prefix,
            "doc": ast.get_docstring(fn) or "no documentation"}
