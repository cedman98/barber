"""Finds code that bypasses the tenant-scoping layer (ADR-0009).

Forbidden outside ``barber/tenancy/``, migrations and tests:

- the escape hatch ``.unscoped``, and Django's unscoped base manager (``._base_manager``,
  ``._meta.base_manager``)
- a hand-written Shop filter: ``filter(``, ``exclude(``, ``get(``, ``update(`` or ``Q(`` called
  with a ``shop=``, ``shop_id=``, ``shop__...=`` or ``shop_id__...=`` keyword
- SQL that skips the ORM scope: ``.raw(``, ``.extra(`` and ``.cursor(``

The scanner reads the syntax tree, so comments and strings that merely mention these words
are not flagged. A filter spelled as ``filter(**{"shop": ...})`` is not caught; it is rare and
obvious in review.
"""

import ast
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SCANNED_DIRECTORIES = ("barber", "config")
FILTERING_METHODS = {"filter", "exclude", "get", "update"}
BASE_MANAGER_NAMES = {"_base_manager", "base_manager"}
RAW_SQL_METHODS = {"raw", "extra", "cursor"}


def _called_name(func):
    """The called name: ``Q`` for ``Q(...)`` or ``models.Q(...)``, ``filter`` for ``x.filter()``."""
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return None


@dataclass(frozen=True)
class Violation:
    line: int
    reason: str


def _is_shop_keyword(name):
    return name in {"shop", "shop_id"} or name.startswith(("shop__", "shop_id__"))


def find_violations(source):
    """Return the violations in a piece of Python source, ordered by line."""
    violations = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Attribute) and node.attr == "unscoped":
            violations.append(Violation(node.lineno, "uses .unscoped"))
        elif isinstance(node, ast.Attribute) and node.attr in BASE_MANAGER_NAMES:
            # Django's base manager is deliberately unscoped (Shop cascades need it).
            violations.append(Violation(node.lineno, f"uses .{node.attr}"))
        elif isinstance(node, ast.Call):
            name = _called_name(node.func)
            is_method = isinstance(node.func, ast.Attribute)
            if (is_method and name in FILTERING_METHODS) or name == "Q":
                for keyword in node.keywords:
                    if keyword.arg and _is_shop_keyword(keyword.arg):
                        reason = f"hand-written Shop filter {name}({keyword.arg}=...)"
                        violations.append(Violation(keyword.value.lineno, reason))
            elif is_method and name in RAW_SQL_METHODS:
                violations.append(Violation(node.lineno, f"SQL outside the ORM scope .{name}()"))
    return sorted(violations, key=lambda v: v.line)


def is_checked(path):
    """True for files the guard applies to (relative path from the repo root)."""
    parts = path.parts
    if parts[:2] == ("barber", "tenancy"):
        return False
    if "migrations" in parts or "tests" in parts:
        return False
    return path.name != "conftest.py"


def checked_files(root=REPO_ROOT):
    files = []
    for directory in SCANNED_DIRECTORIES:
        for path in sorted((root / directory).rglob("*.py")):
            if is_checked(path.relative_to(root)):
                files.append(path)
    return files


def scan_tree(root=REPO_ROOT):
    """Return ``"path:line: reason"`` for every violation under ``barber/`` and ``config/``."""
    found = []
    for path in checked_files(root):
        for violation in find_violations(path.read_text()):
            found.append(f"{path.relative_to(root)}:{violation.line}: {violation.reason}")
    return found
