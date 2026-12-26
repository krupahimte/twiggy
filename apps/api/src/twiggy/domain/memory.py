"""What Genie remembers about someone: one sentence for each order they received."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

# India has one time zone and no summer time, and not every server has a time zone database.
INDIA = timezone(timedelta(hours=5, minutes=30))
# The same size as the column in the database.
DIMENSIONS = 768


@dataclass(frozen=True)
class PastOrder:
    restaurant: str
    cuisine: str
    city: str
    # Name and quantity.
    dishes: tuple[tuple[str, int], ...]
    total_paise: int
    placed_at: datetime


def _meal(hour: int) -> str:
    if 5 <= hour < 11:
        return "breakfast"
    if 11 <= hour < 16:
        return "lunch"
    if 16 <= hour < 19:
        return "an evening snack"
    return "dinner"


def summarize(order: PastOrder) -> str:
    """Put an order into words. Plain code, so it cannot invent anything or be talked into it."""
    dishes = ", ".join(f"{quantity} x {name}" for name, quantity in order.dishes)
    at = order.placed_at.astimezone(INDIA)
    return (
        f"Ordered {dishes} from {order.restaurant} ({order.cuisine}, {order.city}) "
        f"for {_meal(at.hour)} on {at:%A}, {at.day} {at:%B %Y}. "
        f"Total: {order.total_paise / 100:.2f} rupees."
    )
