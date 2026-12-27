"""The source itself has no way into a cart except through the guardrail."""

import ast
from pathlib import Path

import pytest

SOURCE = Path(__file__).parents[1] / "src" / "twiggy"
GUARDRAIL = "services/guardrail_service.py"
ITEMS = "repositories/cart_item_repo.py"
CARTS = "repositories/cart_repo.py"
SERVICE = "services/cart_service.py"
GROUP_ITEMS = "repositories/group_item_repo.py"
GROUPS = "repositories/group_repo.py"
GROUP_SERVICE = "services/group_service.py"


def users_of(name: str) -> set[str]:
    """List the files that mention a name, other than where it is defined or imported."""
    found = set()
    for path in SOURCE.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            used = (isinstance(node, ast.Name) and node.id == name) or (
                isinstance(node, ast.Attribute) and node.attr == name
            )
            if used:
                found.add(path.relative_to(SOURCE).as_posix())
    return found


def makers_of(name: str) -> set[str]:
    """List the files that call a class, which is how one is created."""
    return {
        path.relative_to(SOURCE).as_posix()
        for path in SOURCE.rglob("*.py")
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call)
        and name in (getattr(node.func, "id", None), getattr(node.func, "attr", None))
    }


@pytest.mark.parametrize(
    "name",
    ["ApprovedItem", "ApprovedGroupItem", "ApprovedRemoval", "ApprovedOrder", "Guard"],
)
def test_only_the_guardrail_approves(name: str) -> None:
    assert makers_of(name) == {GUARDRAIL}


def test_only_the_critic_reviews() -> None:
    # The guardrail approves no order without one, so none gets around the critic.
    assert makers_of("Reviewed") == {"services/critic_service.py"}


def test_only_the_cart_repositories_reach_the_table() -> None:
    assert users_of("CartItem") == {ITEMS}
    assert makers_of("CartItemRepo") == {CARTS}
    assert makers_of("CartEdit") == {CARTS}
    assert users_of("GroupCartItem") == {GROUP_ITEMS}
    assert makers_of("GroupItemRepo") == {GROUPS}
    assert makers_of("GroupEdit") == {GROUPS}
    # Raw SQL would get around the checks above.
    raw = {
        path.relative_to(SOURCE).as_posix()
        for path in SOURCE.rglob("*.py")
        if "cart_items" in path.read_text(encoding="utf-8")
    }
    assert raw == {"db/models.py"}


def watched_edits(service: str, repo: str) -> int:
    """Count the edits that happen under the guardrail's eyes, so that each block is recorded."""
    tree = ast.parse((SOURCE / service).read_text(encoding="utf-8"))
    edits = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.AsyncWith):
            opened = [ast.unparse(item.context_expr).split("(")[0] for item in node.items]
            edits += opened == ["self.guardrail.watch", f"self.{repo}.edit"]
    return edits


def test_every_edit_is_watched() -> None:
    assert makers_of("edit") == {SERVICE, GROUP_SERVICE}
    source = (SOURCE / SERVICE).read_text(encoding="utf-8")
    assert watched_edits(SERVICE, "carts") == source.count("carts.edit(") == 4
    # Closing a group and revoking its link are edits too, but touch no dish.
    source = (SOURCE / GROUP_SERVICE).read_text(encoding="utf-8")
    assert watched_edits(GROUP_SERVICE, "groups") == source.count("groups.edit(") - 2 == 3


def test_every_refusal_is_recorded_the_same_way() -> None:
    assert users_of("GuardrailLogRepo") == {GUARDRAIL, "main.py"}


def test_orders_are_written_in_one_place() -> None:
    assert makers_of("Order") == makers_of("OrderItem") == {"repositories/order_repo.py"}
    assert makers_of("OrderRows") <= {"repositories/order_repo.py", "repositories/checkout_repo.py"}
