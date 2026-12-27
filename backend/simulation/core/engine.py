from collections.abc import Iterable, Mapping
from dataclasses import replace
from types import MappingProxyType

from .models import Robot, RobotState, Snapshot, TaskState, TaskStatus, TransportTask
from .planning import AssignmentStrategy, MovePlanner
from .warehouse import Cell, Station, StationKind, Warehouse, is_cell


class InvalidStep(ValueError):
    """The proposed assignments or simultaneous moves cannot be applied."""


class Simulation:
    def __init__(
        self,
        warehouse: Warehouse,
        robots: Iterable[Robot] = (),
        tasks: Iterable[TransportTask] = (),
    ) -> None:
        self._warehouse = warehouse
        self._tick = 0
        self._robots: dict[str, Robot] = {}
        self._tasks: dict[str, TaskState] = {}

        occupied: set[Cell] = set()
        for robot in robots:
            if robot.id in self._robots:
                raise ValueError(f"Duplicate robot ID: {robot.id}")
            if not warehouse.is_passable(robot.position) or robot.position in occupied:
                raise ValueError(f"Invalid or occupied start cell for robot {robot.id}")
            if robot.state is not RobotState.IDLE or robot.task_id is not None or robot.service_remaining:
                raise ValueError(f"Robot must start idle without a task: {robot.id}")
            occupied.add(robot.position)
            self._robots[robot.id] = robot

        for task in tasks:
            if task.id in self._tasks:
                raise ValueError(f"Duplicate task ID: {task.id}")
            self._validate_station(task.pickup_id, StationKind.PICKUP)
            self._validate_station(task.dropoff_id, StationKind.DROPOFF)
            status = TaskStatus.WAITING if task.arrival_tick == 0 else TaskStatus.PENDING
            self._tasks[task.id] = TaskState(task, status)

    @property
    def warehouse(self) -> Warehouse:
        return self._warehouse

    def snapshot(self) -> Snapshot:
        return self._snapshot(self._robots, self._tasks)

    def step(
        self,
        moves: Mapping[str, Cell] | None = None,
        *,
        assignments: Mapping[str, str] | None = None,
    ) -> Snapshot:
        """Apply one tick atomically. An omitted destination means waiting."""
        robots, tasks = self._prepare_assignments(assignments or {})
        return self._apply_step(robots, tasks, moves or {})

    def step_with(self, strategy: AssignmentStrategy, planner: MovePlanner) -> Snapshot:
        """Let the supplied strategy and planner propose the next tick."""
        assignments = strategy.assignments(self.warehouse, self.snapshot())
        robots, tasks = self._prepare_assignments(assignments)
        moves = planner.next_moves(self.warehouse, self._snapshot(robots, tasks))
        return self._apply_step(robots, tasks, moves)

    def _snapshot(self, robots: dict[str, Robot], tasks: dict[str, TaskState]) -> Snapshot:
        return Snapshot(
            self._tick, MappingProxyType(robots.copy()), MappingProxyType(tasks.copy())
        )

    def _validate_station(self, station_id: str, kind: StationKind) -> None:
        station = self.warehouse.stations.get(station_id)
        if station is None or station.kind is not kind:
            raise ValueError(f"Expected a {kind.value} station: {station_id}")

    def _prepare_assignments(
        self, assignments: Mapping[str, str]
    ) -> tuple[dict[str, Robot], dict[str, TaskState]]:
        robots, tasks = self._robots.copy(), self._tasks.copy()
        for robot_id, task_id in assignments.items():
            robot = robots.get(robot_id)
            if robot is None or robot.state is not RobotState.IDLE:
                raise InvalidStep(f"Robot is unknown or busy: {robot_id}")
            task = tasks.get(task_id)
            if task is None or task.status is not TaskStatus.WAITING:
                raise InvalidStep(f"Task is not available: {task_id}")
            pickup = self.warehouse.stations[task.task.pickup_id]
            robot = replace(robot, task_id=task_id)
            robots[robot_id] = self._set_leg(robot, pickup, RobotState.TO_PICKUP, RobotState.LOADING)
            tasks[task_id] = replace(
                task, status=TaskStatus.ASSIGNED, robot_id=robot_id, assigned_tick=self._tick
            )
        return robots, tasks

    @staticmethod
    def _set_leg(
        robot: Robot, station: Station, travelling: RobotState, servicing: RobotState
    ) -> Robot:
        if robot.position == station.position:
            return replace(robot, state=servicing, service_remaining=station.service_ticks)
        return replace(robot, state=travelling, service_remaining=0)

    def _check_moves(self, robots: Mapping[str, Robot], moves: Mapping[str, Cell]) -> dict[str, Cell]:
        unknown = moves.keys() - robots.keys()
        if unknown:
            raise InvalidStep(f"Movement requested for unknown robots: {sorted(unknown)}")

        targets = {}
        occupied_from = {robot.position: robot_id for robot_id, robot in robots.items()}
        occupied_to: dict[Cell, str] = {}
        for robot_id, robot in robots.items():
            target = moves.get(robot_id, robot.position)
            if not is_cell(target):
                raise InvalidStep(f"Invalid target for robot {robot_id}: {target!r}")
            if target != robot.position:
                if robot.state in (RobotState.LOADING, RobotState.UNLOADING):
                    raise InvalidStep(f"Robot {robot_id} must stay at the station during service")
                if not self.warehouse.can_move(robot.position, target):
                    raise InvalidStep(f"Forbidden transition for {robot_id}: {robot.position} -> {target}")
            if target in occupied_to:
                raise InvalidStep(f"Vertex conflict at {target}: {occupied_to[target]} and {robot_id}")
            occupied_to[target] = robot_id
            targets[robot_id] = target

        for robot_id, target in targets.items():
            other_id = occupied_from.get(target)
            if (
                other_id is not None
                and other_id != robot_id
                and targets[other_id] == robots[robot_id].position
            ):
                raise InvalidStep(f"Edge conflict: robots {robot_id} and {other_id} swap cells")
        return targets

    def _apply_step(
        self, robots: dict[str, Robot], tasks: dict[str, TaskState], moves: Mapping[str, Cell]
    ) -> Snapshot:
        targets = self._check_moves(robots, moves)
        next_tick = self._tick + 1
        for robot_id, robot in robots.items():
            robots[robot_id] = self._advance_robot(robot, targets[robot_id], tasks, next_tick)
        for task_id, state in tasks.items():
            if state.status is TaskStatus.PENDING and state.task.arrival_tick <= next_tick:
                tasks[task_id] = replace(state, status=TaskStatus.WAITING)

        self._robots, self._tasks, self._tick = robots, tasks, next_tick
        return self.snapshot()

    def _advance_robot(
        self, robot: Robot, target: Cell, tasks: dict[str, TaskState], next_tick: int
    ) -> Robot:
        robot = replace(robot, position=target)
        if robot.task_id is None:
            return robot

        task_id = robot.task_id
        state = tasks[task_id]
        dropoff = self.warehouse.stations[state.task.dropoff_id]
        if robot.state is RobotState.TO_PICKUP:
            pickup = self.warehouse.stations[state.task.pickup_id]
            return self._set_leg(robot, pickup, RobotState.TO_PICKUP, RobotState.LOADING)
        if robot.state is RobotState.TO_DROPOFF:
            return self._set_leg(robot, dropoff, RobotState.TO_DROPOFF, RobotState.UNLOADING)

        if robot.service_remaining > 1:
            return replace(robot, service_remaining=robot.service_remaining - 1)
        if robot.state is RobotState.LOADING:
            tasks[task_id] = replace(state, status=TaskStatus.PICKED_UP, picked_up_tick=next_tick)
            return self._set_leg(robot, dropoff, RobotState.TO_DROPOFF, RobotState.UNLOADING)

        tasks[task_id] = replace(state, status=TaskStatus.COMPLETED, completed_tick=next_tick)
        return Robot(robot.id, robot.position)
