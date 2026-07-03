"""Generate per-package codemap shards for agent code lookups.

Emits one markdown shard per package under docs/codemap/ containing, for every
module: class/function signatures, the first line of each docstring, and
project-internal import edges. Agents read a shard (~5k tokens) instead of
grepping and Reading whole files to orient (~13.6x fewer tokens per lookup,
measured on a comparable repo).

Regeneration is idempotent; each shard header carries the source git hash so
staleness is visible. Regenerate after merges:

    /opt/homebrew/bin/python3.11 scripts/codemap.py
"""
from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "codemap"
PACKAGES = [
    "orchestrator", "execution", "risk", "research", "learn",
    "paper", "gauntlet", "datax", "scripts",
]
INTERNAL_PREFIXES = tuple(PACKAGES) + ("flint_bridge", "tests")


def _sig(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    args = []
    a = node.args
    pos = a.posonlyargs + a.args
    defaults = [None] * (len(pos) - len(a.defaults)) + list(a.defaults)
    for arg, d in zip(pos, defaults):
        s = arg.arg
        if d is not None:
            s += "=" + ast.unparse(d)
        args.append(s)
    if a.vararg:
        args.append("*" + a.vararg.arg)
    elif a.kwonlyargs:
        args.append("*")
    for arg, d in zip(a.kwonlyargs, a.kw_defaults):
        s = arg.arg
        if d is not None:
            s += "=" + ast.unparse(d)
        args.append(s)
    if a.kwarg:
        args.append("**" + a.kwarg.arg)
    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    ret = f" -> {ast.unparse(node.returns)}" if node.returns else ""
    return f"{prefix} {node.name}({', '.join(args)}){ret}"


def _doc1(node) -> str:
    doc = ast.get_docstring(node)
    return doc.strip().splitlines()[0] if doc else ""


def _imports(tree: ast.Module) -> list[str]:
    edges = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for alias in n.names:
                if alias.name.startswith(INTERNAL_PREFIXES):
                    edges.add(alias.name)
        elif isinstance(n, ast.ImportFrom) and n.module:
            if n.module.startswith(INTERNAL_PREFIXES):
                edges.add(n.module)
    return sorted(edges)


def _module_lines(path: Path) -> list[str]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except SyntaxError as e:  # pragma: no cover
        return [f"- (unparseable: {e})"]
    lines = []
    d = _doc1(tree)
    if d:
        lines.append(f"> {d}")
    imps = _imports(tree)
    if imps:
        lines.append(f"imports: {', '.join(imps)}")
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            doc = _doc1(node)
            lines.append(f"- `{_sig(node)}`" + (f" — {doc}" if doc else ""))
        elif isinstance(node, ast.ClassDef):
            bases = ", ".join(ast.unparse(b) for b in node.bases)
            doc = _doc1(node)
            lines.append(f"- `class {node.name}({bases})`" + (f" — {doc}" if doc else ""))
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    sdoc = _doc1(sub)
                    lines.append(f"    - `{_sig(sub)}`" + (f" — {sdoc}" if sdoc else ""))
    return lines


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    git_hash = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
        capture_output=True, text=True,
    ).stdout.strip() or "unknown"
    for pkg in PACKAGES:
        pkg_dir = ROOT / pkg
        if not pkg_dir.is_dir():
            continue
        files = sorted(pkg_dir.glob("*.py"))
        if not files:
            continue
        out = [
            f"# codemap: {pkg}/",
            f"generated from {git_hash} by scripts/codemap.py — regen after merges; "
            f"if HEAD has moved far past this hash, regenerate before trusting.",
            "",
        ]
        for f in files:
            out.append(f"## {pkg}/{f.name}")
            out.extend(_module_lines(f))
            out.append("")
        (OUT / f"{pkg}.md").write_text("\n".join(out), encoding="utf-8")
        print(f"wrote docs/codemap/{pkg}.md ({len(files)} modules)")


if __name__ == "__main__":
    main()
