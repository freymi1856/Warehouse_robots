from collections.abc import Callable, Iterator
from dataclasses import dataclass

TICK_SECONDS = 0.35


@dataclass(frozen=True)
class State:
    tick: int
    x: int
    y: int
    status: str


def simulate(
    width: int,
    height: int,
    route: list[list[int]],
    wait_for_stop: Callable[[float], bool],
) -> Iterator[State]:
    if not route or any(
        len(point) != 2 or any(type(value) is not int for value in point)
        or not (0 <= point[0] < width and 0 <= point[1] < height)
        for point in route
    ):
        raise ValueError("Route must contain cells inside the warehouse")
    if any(
        abs(x - next_x) + abs(y - next_y) != 1
        for (x, y), (next_x, next_y) in zip(route, route[1:])
    ):
        raise ValueError("Every step must move to an orthogonal neighbor")

    for tick, (x, y) in enumerate(route):
        if tick == len(route) - 1:
            yield State(tick, x, y, "completed")
            return
        yield State(tick, x, y, "running")
        if wait_for_stop(TICK_SECONDS):
            yield State(tick, x, y, "stopped")
            return
