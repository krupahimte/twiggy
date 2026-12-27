"""Each layer knows only the ones below it."""

import ast
from pathlib import Path

import pytest

SOURCE = Path(__file__).parents[1] / "src" / "twiggy"

# What a layer must never import. Only main.py puts them all together.
FORBIDDEN = {
    "domain": {"config", "db", "repositories", "services", "telemetry", "transport", "workers"},
    "db": {"repositories", "services", "telemetry", "transport", "workers"},
    "repositories": {"config", "services", "transport", "workers"},
    "services": {"config", "db", "transport", "workers"},
    "workers": {"config", "db", "transport"},
    "transport": {"config", "db", "repositories", "workers"},
}


def imported(path: Path) -> set[str]:
    """List the parts of our own code that a file imports from, such as `services`."""
    names: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module == "twiggy":
            names += [f"twiggy.{alias.name}" for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names.append(node.module or "")
    return {name.split(".")[1] for name in names if name.startswith("twiggy.")}


@pytest.mark.parametrize("layer", FORBIDDEN)
def test_no_layer_reaches_past_the_next(layer: str) -> None:
    files = list((SOURCE / layer).rglob("*.py"))
    assert files
    wrong = {path.name: found for path in files if (found := imported(path) & FORBIDDEN[layer])}
    assert wrong == {}
