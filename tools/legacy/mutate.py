"""Random small changes to a JSON value, for tests that need calls close to correct ones."""

import copy
import random
from typing import Any

ODD: list[Any] = [None, True, False, 0, -0.0, 1, -1, 0.5, 5.0, 1e-7, 1e9, -1e9, 1e300, 1e-300, "", "x"]
ODD += ["2026-12-25", "2026-12-26T00:00:00Z", "https://example.com/x", [], {}, [1], {"x": 1}]
Slot = tuple[Any, Any]


def slots(value: Any) -> list[Slot]:
    """Every place in a JSON value that can be changed."""
    keys = list(value) if isinstance(value, dict) else range(len(value)) if isinstance(value, list) else []
    return [place for k in keys for place in [(value, k), *slots(value[k])]]


def change(pick: random.Random, arguments: Any) -> None:
    places = slots(arguments)
    if not places:
        return
    numbers = [p for p in places if type(p[0][p[1]]) in (int, float)]
    holder, key = pick.choice(numbers if numbers and pick.random() < 0.85 else places)
    old, action = holder[key], pick.random()
    if isinstance(old, (int, float)) and not isinstance(old, bool) and action < 0.95:
        nudged = old * pick.choice([-1, 0, 0.5, 0.999, 1.001, 2, pick.uniform(0, 3), pick.uniform(0.9, 1.1)])
        holder[key] = round(nudged) if isinstance(old, int) and pick.random() < 0.8 else nudged
    elif action < 0.75:
        holder[key] = copy.deepcopy(pick.choice(places)[0]) if action < 0.65 else pick.choice(ODD)
    elif action < 0.85:
        del holder[key]
    elif isinstance(holder, dict):
        holder[pick.choice(["extra", "x", key + "_"])] = pick.choice(ODD)
    else:
        holder.append(copy.deepcopy(old))
