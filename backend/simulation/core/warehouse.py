from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from math import isfinite
from types import MappingProxyType

type Cell = tuple[int, int]
type Edge = tuple[Cell, Cell]


def is_cell(cell: object) -> bool:
    return (
        isinstance(cell, tuple)
        and len(cell) == 2
        and all(type(value) is int for value in cell)
    )


class StationKind(StrEnum):
    PICKUP = "pickup"
    DROPOFF = "dropoff"


@dataclass(frozen=True, slots=True)
class Station:
    id: str
    position: Cell
    kind: StationKind
    service_ticks: int = 1

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id:
            raise ValueError("Station ID must be a non-empty string")
        if not is_cell(self.position):
            raise ValueError("Station position must be a pair of integers")
        if not isinstance(self.kind, StationKind):
            raise ValueError("Invalid station kind")
        if type(self.service_ticks) is not int or self.service_ticks < 1:
            raise ValueError("Station service time must be a positive number of ticks")


@dataclass(frozen=True, slots=True, init=False)
class Warehouse:
    width: int
    height: int
    obstacles: frozenset[Cell]
    stations: Mapping[str, Station]
    graph: Mapping[Cell, Mapping[Cell, float]]

    def __init__(
        self,
        width: int,
        height: int,
        *,
        obstacles: Iterable[Cell] = (),
        stations: Iterable[Station] = (),
        transitions: Mapping[Edge, float] | None = None,
    ) -> None:
        if type(width) is not int or type(height) is not int or min(width, height) < 1:
            raise ValueError("Warehouse dimensions must be positive integers")

        blocked = set()
        for cell in obstacles:
            if not is_cell(cell) or not (0 <= cell[0] < width and 0 <= cell[1] < height):
                raise ValueError(f"Obstacle outside the warehouse: {cell!r}")
            blocked.add(cell)

        graph: dict[Cell, dict[Cell, float]] = {
            (x, y): {}
            for y in range(height)
            for x in range(width)
            if (x, y) not in blocked
        }
        if transitions is None:
            for (x, y), neighbors in graph.items():
                for cell in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                    if cell in graph:
                        neighbors[cell] = 1.0
        else:
            for (source, target), weight in transitions.items():
                if (
                    not is_cell(source)
                    or not is_cell(target)
                    or source not in graph
                    or target not in graph
                    or abs(source[0] - target[0]) + abs(source[1] - target[1]) != 1
                ):
                    raise ValueError(f"Invalid directed transition: {source!r} -> {target!r}")
                if (
                    type(weight) not in (int, float)
                    or weight <= 0
                    or (type(weight) is float and not isfinite(weight))
                ):
                    raise ValueError("Transition weight must be finite and positive")
                graph[source][target] = weight

        station_by_id = {}
        for station in stations:
            if station.id in station_by_id:
                raise ValueError(f"Duplicate station ID: {station.id}")
            if station.position not in graph:
                raise ValueError(f"Station must occupy a passable cell: {station.id}")
            station_by_id[station.id] = station

        object.__setattr__(self, "width", width)
        object.__setattr__(self, "height", height)
        object.__setattr__(self, "obstacles", frozenset(blocked))
        object.__setattr__(self, "stations", MappingProxyType(station_by_id))
        object.__setattr__(self, "graph", MappingProxyType({
            cell: MappingProxyType(neighbors) for cell, neighbors in graph.items()
        }))

    def is_passable(self, cell: Cell) -> bool:
        return is_cell(cell) and cell in self.graph

    def neighbors(self, cell: Cell) -> Mapping[Cell, float]:
        """Return allowed destinations and their costs from a passable cell."""
        if not self.is_passable(cell):
            raise ValueError(f"Cell is not passable: {cell!r}")
        return self.graph[cell]

    def can_move(self, source: Cell, target: Cell) -> bool:
        return self.is_passable(source) and is_cell(target) and target in self.graph[source]
