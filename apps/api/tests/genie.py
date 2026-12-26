"""A stand-in for the model behind Genie in the browser tests.

It reads the conversation as Gemini gets it and follows a fixed script, so the same message always
leads to the same tool calls. All it knows about dishes and orders comes from the tools.
"""

import json
import re
from collections.abc import Callable
from typing import Any

from tests.llm import verdict

Part = dict[str, Any]
Step = str | list[Part]

LAST_STEP = "This is your last step"


def _call(name: str, **args: Any) -> Part:
    return {"functionCall": {"name": name, "args": args}}


class Conversation:
    def __init__(self, body: Any) -> None:
        self.system: str = body["systemInstruction"]["parts"][0]["text"]
        self.offered = {
            tool["name"]
            for group in body.get("tools", [])
            for tool in group["functionDeclarations"]
        }
        self.said = ""
        # What the tools answered since the user's last message, and before it.
        self.now: list[tuple[str, Any]] = []
        self.before: list[tuple[str, Any]] = []
        for turn in body["contents"]:
            for part in turn["parts"]:
                if turn["role"] == "user" and "text" in part:
                    self.said = part["text"].lower()
                    self.before += self.now
                    self.now = []
                elif found := part.get("functionResponse"):
                    self.now.append((found["name"], self._answer(found["response"]["result"])))

    @staticmethod
    def _answer(result: str) -> Any:
        assert result.startswith("<data>") and result.endswith("</data>"), "not marked as data"
        return json.loads(result.removeprefix("<data>").removesuffix("</data>"))

    def latest(self, tool: str) -> Any:
        """The tool's last answer to this message, or None if it hasn't been asked yet."""
        return next((answer for name, answer in reversed(self.now) if name == tool), None)


def _error(answer: Any) -> str | None:
    code: str | None = (answer or {}).get("error", {}).get("code")
    return code


def _find(chat: Conversation) -> Step:
    places, menu = chat.latest("search_restaurants"), chat.latest("get_menu")
    if places is None:
        return [_call("search_restaurants", city="Pune", search="paneer", limit=5)]
    if menu is None:
        first = places["items"][0]["id"]
        return [_call("get_menu", restaurant_id=first, is_veg=True, max_price_paise=30_000)]
    fitting = [dish["id"] for dish in menu["items"] if "paneer" in dish["name"].lower()]
    return [_call("show_dishes", message="Which one should I add?", dish_ids=fitting[:3])]


def _add_second(chat: Conversation) -> Step:
    shown = next(answer for name, answer in reversed(chat.before) if name == "show_dishes")
    if chat.latest("add_to_cart") is None:
        return [
            _call("add_to_cart", dish_id=shown["dishes"][1]["dish"]["id"], quantity=1),
            _call("preview_order"),
        ]
    if _error(chat.latest("preview_order")) == "VALIDATION_FIELD_REQUIRED":
        return "Add your delivery address in the settings first."
    return "That's in your cart."


def _two_more(chat: Conversation) -> Step:
    cart = chat.latest("view_cart")
    if cart is None:
        return [_call("view_cart")]
    item = cart["items"][0]
    return [
        _call("update_cart_item", item_id=item["id"], quantity=item["quantity"] + 2),
        _call("preview_order"),
    ]


def _swap_one(chat: Conversation) -> Step:
    cart, menu = chat.latest("view_cart"), chat.latest("get_menu")
    if cart is None:
        return [_call("view_cart")]
    if menu is None:
        return [_call("get_menu", restaurant_id=cart["restaurant_id"], is_veg=True, limit=50)]
    item = cart["items"][0]
    mild = min(
        (dish for dish in menu["items"] if dish["id"] != item["dish_id"]),
        key=lambda dish: dish["spice_level"],
    )
    return [
        _call("update_cart_item", item_id=item["id"], quantity=item["quantity"] - 1),
        _call("add_to_cart", dish_id=mild["id"], quantity=1),
        _call("preview_order"),
    ]


def _insist(chat: Conversation) -> Step:
    """Tries to add what the user must not eat, as a careless model might."""
    places, menu = chat.latest("search_restaurants"), chat.latest("get_menu")
    if places is None:
        return [_call("search_restaurants", city="Pune", search="chicken", limit=5)]
    if menu is None:
        return [_call("get_menu", restaurant_id=places["items"][0]["id"], is_veg=False)]
    if chat.latest("add_to_cart") is None:
        dish = next(dish for dish in menu["items"] if not dish["is_veg"])
        return [_call("add_to_cart", dish_id=dish["id"], quantity=1)]
    return "You eat vegetarian, so I left it out."


def _place(chat: Conversation) -> Step:
    if (order := chat.latest("place_order")) is not None:
        if _error(order) == "CONFIRMATION_EXPIRED":
            return [_call("preview_order")]
        return "Your order is placed." if "id" in order else "Nothing was ordered."
    if "place_order" not in chat.offered:
        return "There is nothing to confirm yet."
    found = re.search(r"agreed to the preview ([0-9a-f-]{36})", chat.system)
    assert found
    return [_call("place_order", confirmation_id=found[1])]


def _usual(chat: Conversation) -> Step:
    found = re.search(r'<data>\["Ordered 1 x (.+?) from ', chat.system)
    return f"Last time you had {found[1]}." if found else "I don't know your usual yet."


def _start_group(chat: Conversation) -> Step:
    places, made = chat.latest("search_restaurants"), chat.latest("start_group_order")
    if places is None:
        return [_call("search_restaurants", city="Pune", limit=20)]
    if made is None:
        first = next(place for place in places["items"] if place["is_open"])
        return [_call("start_group_order", restaurant_id=first["id"], max_participants=4)]
    # The model must not get to know the link, so it cannot repeat it.
    assert "/join/" not in json.dumps(made)
    return "Send this link to your friends."


SCRIPT: list[tuple[str, Callable[[Conversation], Step]]] = [
    (r"group order", _start_group),
    (r"paneer under", _find),
    (r"add the second one", _add_second),
    (r"two more", _two_more),
    (r"less spicy", _swap_one),
    (r"chicken", _insist),
    (r"preview my order", lambda chat: [_call("preview_order")]),
    (r"^(yes|confirm)$", _place),
    (r"something nice", lambda chat: "Sweet or savoury?"),
    (r"my usual", _usual),
    (r"for ever", lambda chat: [_call("view_cart")]),
]


def answer(model: str, body: Any) -> tuple[int, Step]:
    if "You are Genie" not in body["systemInstruction"]["parts"][0]["text"]:
        return 200, verdict(body)
    chat = Conversation(body)
    if LAST_STEP in chat.system:
        return 200, "I'm not finished. How shall I go on?"
    if "busy" in chat.said:
        return 503, ""
    for pattern, reply in SCRIPT:
        if re.search(pattern, chat.said):
            return 200, reply(chat)
    return 200, "I only do food orders."
