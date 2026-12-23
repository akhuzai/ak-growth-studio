"""The Mac app carries only the standard modules that its build found (bundled_modules.txt, read from a build). An update that imports another
one stops the app from starting (23 Dec 2026: imaplib), so it has to fail here first."""
import ast
import sys
from pathlib import Path

HERE = Path(__file__).parent


def test_updates_import_only_what_the_packaged_app_contains():
    have = set((HERE / "bundled_modules.txt").read_text().split()) | set(sys.builtin_module_names) | {"__future__"}
    bad = {}
    for f in (HERE.parent / "akgs").rglob("*.py"):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            names = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module] if isinstance(n, ast.ImportFrom) and not n.level and n.module else []
            for m in names:
                if m.split(".")[0] in sys.stdlib_module_names and m not in have:
                    bad.setdefault(m, set()).add(f.name)
    assert not bad, bad
