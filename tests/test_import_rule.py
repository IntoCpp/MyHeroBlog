"""The one-way dependency (requirements GUI-34, design §17.2): the GUI package may import the core
packages, but no core module imports microblogger.gui."""

import ast
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "microblogger"
GUI = "microblogger.gui"


def _imports(path: Path) -> list[str]:
    names = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), str(path))):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.append(node.module)
            names += [f"{node.module}.{alias.name}" for alias in node.names]
    return names


def test_no_core_module_imports_the_gui():
    """Checks that the core (common, generator, blogger, publishing) never imports the GUI, so
    the command-line tools work without it and the GUI can change freely.

    Expected: no import of microblogger.gui outside src/microblogger/gui/.
    If it fails: the named module imports the GUI; move the shared code into the core instead.
    """
    core = [p for p in PACKAGE.rglob("*.py") if "gui" not in p.relative_to(PACKAGE).parts]
    assert core, "no core module found"
    offenders = [
        f"{path.relative_to(PACKAGE)} imports {name}"
        for path in core
        for name in _imports(path)
        if name == GUI or name.startswith(GUI + ".")
    ]
    assert offenders == []
