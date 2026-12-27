from collections.abc import Mapping
from typing import Protocol

from .models import Snapshot
from .warehouse import Cell, Warehouse


class AssignmentStrategy(Protocol):
    def assignments(self, warehouse: Warehouse, state: Snapshot) -> Mapping[str, str]:
        """Propose robot IDs mapped to task IDs available at this tick."""
        ...


class MovePlanner(Protocol):
    def next_moves(self, warehouse: Warehouse, state: Snapshot) -> Mapping[str, Cell]:
        """Propose one destination per robot using the snapshot with assignments applied."""
        ...
