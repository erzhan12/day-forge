"""Application code never takes "now" or "today" from the server clock (feature 0147).

A day belongs to the user's time zone. Ruff refuses ``date.today()``, a naive
``datetime.now()`` and ``timezone.localdate()`` (see ``pyproject.toml``). It has no
rule for the two forms below, which use the server zone just as silently (#182, PR #211).
"""

import ast
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
SOURCES = [
    path
    for path in sorted(BACKEND.rglob("*.py"))
    if not {"tests", "migrations"} & set(path.relative_to(BACKEND).parts)
]


def _name(node):
    return getattr(node, "attr", getattr(node, "id", None))


def server_clock_calls(source):
    found = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        name = _name(node.func)
        if name == "localtime":
            # localtime(value=None, timezone=None): without a zone Django uses the server's.
            has_zone = len(node.args) > 1 or any(k.arg == "timezone" for k in node.keywords)
            if not has_zone:
                found.append(node.lineno)
        elif name == "date" and isinstance(node.func, ast.Attribute):
            # timezone.now().date() is the UTC date.
            inner = node.func.value
            is_now = isinstance(inner, ast.Call) and _name(inner.func) == "now"
            if is_now and not inner.args and not inner.keywords:
                found.append(node.lineno)
    return found


@pytest.mark.parametrize(
    ("source", "caught"),
    [
        ("timezone.localtime()", True),
        ("localtime().date()", True),
        ("timezone.localtime(timezone.now())", True),
        ("timezone.now().date()", True),
        ("timezone.localtime(timezone.now(), zone).date()", False),
        ("timezone.localtime(timezone=zone)", False),
        ("datetime.now(zone).date()", False),
        ("datetime.now(tz=zone).date()", False),
        ("block.date()", False),
    ],
)
def test_the_check_itself(source, caught):
    assert bool(server_clock_calls(source)) is caught


def test_application_code_passes_the_user_zone():
    assert BACKEND / "schedules" / "window.py" in SOURCES
    found = [
        f"{path.relative_to(BACKEND)}:{line}"
        for path in SOURCES
        for line in server_clock_calls(path.read_text())
    ]
    assert not found, f"use schedules.window.user_local_date / user_local_now: {found}"
