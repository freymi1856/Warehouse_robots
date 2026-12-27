import unittest
from collections import Counter
from itertools import permutations, product

from core.engine import InvalidStep, Simulation
from core.models import Robot, RobotState, TaskStatus, TransportTask
from core.warehouse import Station, StationKind, Warehouse


class MovementTests(unittest.TestCase):
    def test_single_cell_step_weight_does_not_change_time_and_omission_waits(self):
        warehouse = Warehouse(2, 1, transitions={((0, 0), (1, 0)): 5.0})
        simulation = Simulation(warehouse, [Robot("r", (0, 0))])
        first = simulation.step({"r": (1, 0)})
        second = simulation.step()
        third = simulation.step({"r": (1, 0)})
        self.assertEqual([first.tick, second.tick, third.tick], [1, 2, 3])
        self.assertEqual(first.robots["r"].position, (1, 0))
        self.assertEqual(second.robots["r"], first.robots["r"])
        self.assertEqual(third.robots["r"], first.robots["r"])

    def test_invalid_moves_do_not_advance_tick(self):
        warehouse = Warehouse(4, 2, obstacles=[(0, 1)], transitions={((0, 0), (1, 0)): 1})
        simulation = Simulation(warehouse, [Robot("r", (0, 0))])
        for moves in (
            {"unknown": (1, 0)},
            {"r": (0, 1)},
            {"r": (1, 1)},
            {"r": (2, 0)},
            {"r": (-1, 0)},
            {"r": (True, 0)},
        ):
            with self.subTest(moves=moves), self.assertRaises(InvalidStep):
                simulation.step(moves)
            self.assertEqual(simulation.snapshot().tick, 0)
        first = simulation.step({"r": (1, 0)})
        with self.assertRaisesRegex(InvalidStep, "Forbidden transition"):
            simulation.step({"r": (0, 0)})
        self.assertEqual(simulation.snapshot(), first)

    def test_initial_positions_and_ids_are_validated(self):
        warehouse = Warehouse(3, 1, obstacles=[(2, 0)])
        for robots in (
            [Robot("a", (0, 0)), Robot("a", (1, 0))],
            [Robot("a", (0, 0)), Robot("b", (0, 0))],
            [Robot("a", (2, 0))],
            [Robot("a", (3, 0))],
        ):
            with self.subTest(robots=robots), self.assertRaises(ValueError):
                Simulation(warehouse, robots)

    def test_rejects_vertex_conflict_in_previously_free_cell(self):
        simulation = Simulation(Warehouse(3, 1), [Robot("a", (0, 0)), Robot("b", (2, 0))])
        before = simulation.snapshot()
        with self.assertRaisesRegex(InvalidStep, "Vertex conflict"):
            simulation.step({"a": (1, 0), "b": (1, 0)})
        self.assertEqual(simulation.snapshot(), before)

    def test_rejects_moving_into_cell_of_waiting_robot(self):
        simulation = Simulation(Warehouse(2, 1), [Robot("a", (0, 0)), Robot("b", (1, 0))])
        before = simulation.snapshot()
        with self.assertRaisesRegex(InvalidStep, "Vertex conflict"):
            simulation.step({"a": (1, 0)})
        self.assertEqual(simulation.snapshot(), before)

    def test_rejects_swapping_adjacent_positions(self):
        simulation = Simulation(Warehouse(2, 1), [Robot("a", (0, 0)), Robot("b", (1, 0))])
        before = simulation.snapshot()
        with self.assertRaisesRegex(InvalidStep, "Edge conflict"):
            simulation.step({"a": (1, 0), "b": (0, 0)})
        self.assertEqual(simulation.snapshot(), before)

    def test_all_two_robot_steps_on_two_by_two_grid(self):
        warehouse = Warehouse(2, 2)
        cells = tuple(product(range(2), repeat=2))

        def destinations(source):
            return tuple(
                cell for cell in cells
                if abs(source[0] - cell[0]) + abs(source[1] - cell[1]) <= 1
            )

        cases = Counter()
        for start_a, start_b in permutations(cells, 2):
            robots = (Robot("a", start_a), Robot("b", start_b))
            for end_a, end_b in product(destinations(start_a), destinations(start_b)):
                if end_a == end_b:
                    conflict = "Vertex conflict"
                elif (end_a, end_b) == (start_b, start_a):
                    conflict = "Edge conflict"
                else:
                    conflict = None
                cases[conflict] += 1
                moves = {"a": end_a, "b": end_b}

                with self.subTest(starts=(start_a, start_b), ends=(end_a, end_b)):
                    results = []
                    for order in (robots, robots[::-1]):
                        simulation = Simulation(warehouse, order)
                        if conflict is not None:
                            before = simulation.snapshot()
                            with self.assertRaisesRegex(InvalidStep, conflict):
                                simulation.step(moves)
                            result = simulation.snapshot()
                            self.assertEqual(result, before)
                        else:
                            result = simulation.step(moves)
                            self.assertEqual(result.tick, 1)
                            self.assertEqual(
                                {robot_id: robot.position for robot_id, robot in result.robots.items()},
                                moves,
                            )
                        results.append(result)
                    self.assertEqual(results[0], results[1])

        self.assertEqual(cases, {None: 76, "Vertex conflict": 24, "Edge conflict": 8})

    def test_following_into_a_vacated_cell_is_independent_of_robot_order(self):
        warehouse = Warehouse(3, 1)
        robots = [Robot("a", (0, 0)), Robot("b", (1, 0))]
        moves = {"a": (1, 0), "b": (2, 0)}
        first = Simulation(warehouse, robots).step(moves)
        second = Simulation(warehouse, reversed(robots)).step(moves)
        self.assertEqual(first, second)
        self.assertEqual(first.robots["a"].position, (1, 0))
        self.assertEqual(first.robots["b"].position, (2, 0))

    def test_rotation_through_four_distinct_destinations_is_allowed(self):
        positions = {"a": (0, 0), "b": (1, 0), "c": (1, 1), "d": (0, 1)}
        moves = {"a": (1, 0), "b": (1, 1), "c": (0, 1), "d": (0, 0)}
        simulation = Simulation(
            Warehouse(2, 2), [Robot(robot_id, cell) for robot_id, cell in positions.items()]
        )
        result = simulation.step(moves)
        self.assertEqual({robot.id: robot.position for robot in result.robots.values()}, moves)

    def test_snapshots_are_read_only_and_do_not_change_after_the_next_tick(self):
        simulation = Simulation(Warehouse(2, 1), [Robot("r", (0, 0))])
        before = simulation.snapshot()
        simulation.step({"r": (1, 0)})
        self.assertEqual(before.tick, 0)
        self.assertEqual(before.robots["r"].position, (0, 0))
        with self.assertRaises(TypeError):
            before.robots["r"] = Robot("r", (1, 0))


class TaskTests(unittest.TestCase):
    def setUp(self):
        self.warehouse = Warehouse(
            4, 2,
            stations=[
                Station("p", (1, 0), StationKind.PICKUP, service_ticks=2),
                Station("d", (3, 0), StationKind.DROPOFF, service_ticks=2),
            ],
        )

    def test_assignment_arrival_loading_transport_and_unloading(self):
        simulation = Simulation(
            self.warehouse, [Robot("r", (0, 0))], [TransportTask("job", "p", "d", arrival_tick=1)]
        )
        pending = simulation.snapshot().tasks["job"]
        self.assertEqual(pending.status, TaskStatus.PENDING)
        self.assertEqual(pending.task.arrival_tick, 1)
        self.assertIsNone(pending.assigned_tick)
        self.assertIsNone(pending.picked_up_tick)
        self.assertIsNone(pending.completed_tick)
        with self.assertRaisesRegex(InvalidStep, "Task is not available"):
            simulation.step(assignments={"r": "job"})
        arrived = simulation.step()
        self.assertEqual(arrived.tasks["job"].status, TaskStatus.WAITING)
        self.assertIsNone(arrived.tasks["job"].assigned_tick)
        self.assertIsNone(arrived.tasks["job"].picked_up_tick)

        assigned = simulation.step(assignments={"r": "job"})
        self.assertEqual(assigned.robots["r"].state, RobotState.TO_PICKUP)
        self.assertEqual(assigned.tasks["job"].robot_id, "r")
        self.assertEqual(assigned.tasks["job"].status, TaskStatus.ASSIGNED)
        self.assertEqual(assigned.tasks["job"].assigned_tick, arrived.tick)
        self.assertIsNone(assigned.tasks["job"].picked_up_tick)
        at_pickup = simulation.step({"r": (1, 0)})
        self.assertEqual(at_pickup.robots["r"].service_remaining, 2)
        self.assertEqual(at_pickup.robots["r"].state, RobotState.LOADING)
        self.assertIsNone(at_pickup.tasks["job"].picked_up_tick)
        with self.assertRaisesRegex(InvalidStep, "must stay"):
            simulation.step({"r": (2, 0)})
        self.assertEqual(simulation.snapshot(), at_pickup)
        loading = simulation.step()
        self.assertEqual(loading.robots["r"].service_remaining, 1)
        self.assertIsNone(loading.tasks["job"].picked_up_tick)
        picked_up = simulation.step()
        self.assertEqual(picked_up.robots["r"].state, RobotState.TO_DROPOFF)
        self.assertEqual(picked_up.tasks["job"].status, TaskStatus.PICKED_UP)
        self.assertEqual(picked_up.tasks["job"].picked_up_tick, 5)
        self.assertIsNone(picked_up.tasks["job"].completed_tick)

        simulation.step({"r": (2, 0)})
        at_dropoff = simulation.step({"r": (3, 0)})
        self.assertEqual(at_dropoff.robots["r"].service_remaining, 2)
        self.assertEqual(at_dropoff.robots["r"].state, RobotState.UNLOADING)
        self.assertEqual(simulation.step().tasks["job"].status, TaskStatus.PICKED_UP)
        finished = simulation.step()
        self.assertEqual(finished.tick, 9)
        self.assertEqual(finished.robots["r"], Robot("r", (3, 0)))
        self.assertEqual(finished.tasks["job"].status, TaskStatus.COMPLETED)
        self.assertEqual(finished.tasks["job"].completed_tick, 9)
        self.assertEqual(finished.tasks["job"].robot_id, "r")
        self.assertEqual(finished.tasks["job"].task.arrival_tick, 1)
        self.assertEqual(finished.tasks["job"].assigned_tick, 1)
        self.assertEqual(finished.tasks["job"].picked_up_tick, 5)

    def test_assignment_and_service_are_rolled_back_if_another_move_conflicts(self):
        simulation = Simulation(
            self.warehouse, [Robot("a", (1, 0)), Robot("b", (0, 0))],
            [TransportTask("job", "p", "d")],
        )
        before = simulation.snapshot()
        with self.assertRaisesRegex(InvalidStep, "Vertex conflict"):
            simulation.step({"b": (1, 0)}, assignments={"a": "job"})
        rolled_back = simulation.snapshot()
        self.assertEqual(rolled_back, before)
        self.assertIsNone(rolled_back.tasks["job"].assigned_tick)
        during_loading = simulation.step(assignments={"a": "job"})
        self.assertEqual(during_loading.robots["a"].service_remaining, 1)
        self.assertEqual(during_loading.tasks["job"].assigned_tick, 0)
        with self.assertRaisesRegex(InvalidStep, "Vertex conflict"):
            simulation.step({"b": (1, 0)})
        rolled_back = simulation.snapshot()
        self.assertEqual(rolled_back, during_loading)
        self.assertIsNone(rolled_back.tasks["job"].picked_up_tick)
        picked_up = simulation.step().tasks["job"]
        self.assertEqual(picked_up.status, TaskStatus.PICKED_UP)
        self.assertEqual(picked_up.picked_up_tick, 2)

    def test_two_independent_jobs_run_concurrently_in_either_robot_order(self):
        warehouse = Warehouse(3, 2, stations=[
            Station("p-a", (0, 0), StationKind.PICKUP, service_ticks=2),
            Station("d-a", (2, 0), StationKind.DROPOFF),
            Station("p-b", (0, 1), StationKind.PICKUP),
            Station("d-b", (2, 1), StationKind.DROPOFF, service_ticks=2),
        ])
        robots = [Robot("a", (0, 0)), Robot("b", (0, 1))]
        tasks = [TransportTask("job-a", "p-a", "d-a"), TransportTask("job-b", "p-b", "d-b")]
        first = Simulation(warehouse, robots, tasks)
        second = Simulation(warehouse, reversed(robots), tasks)
        schedule = (
            ({}, {"a": "job-a", "b": "job-b"}),
            ({"b": (1, 1)}, None),
            ({"a": (1, 0), "b": (2, 1)}, None),
            ({"a": (2, 0)}, None),
            ({}, None),
        )
        history = []
        for moves, assignments in schedule:
            snapshot = first.step(moves, assignments=assignments)
            self.assertEqual(snapshot, second.step(moves, assignments=assignments))
            history.append(snapshot)

        self.assertEqual(history[0].tasks["job-a"].status, TaskStatus.ASSIGNED)
        self.assertEqual(history[0].tasks["job-b"].status, TaskStatus.PICKED_UP)
        self.assertEqual(history[1].tasks["job-a"].status, TaskStatus.PICKED_UP)
        self.assertEqual(history[3].robots["a"].state, RobotState.UNLOADING)
        self.assertEqual(history[3].robots["b"].state, RobotState.UNLOADING)
        finished = history[-1]
        self.assertEqual(finished.tick, 5)
        for robot_id, location, pickup_tick in (("a", (2, 0), 2), ("b", (2, 1), 1)):
            self.assertEqual(finished.robots[robot_id], Robot(robot_id, location))
            job = finished.tasks[f"job-{robot_id}"]
            self.assertEqual(job.status, TaskStatus.COMPLETED)
            self.assertEqual(job.robot_id, robot_id)
            self.assertEqual((job.assigned_tick, job.picked_up_tick, job.completed_tick), (0, pickup_tick, 5))

    def test_same_task_cannot_be_assigned_twice_and_busy_robot_cannot_be_reassigned(self):
        simulation = Simulation(
            self.warehouse, [Robot("a", (0, 0)), Robot("b", (0, 1))],
            [TransportTask("job", "p", "d"), TransportTask("other", "p", "d")],
        )
        before = simulation.snapshot()
        with self.assertRaisesRegex(InvalidStep, "Task is not available"):
            simulation.step(assignments={"a": "job", "b": "job"})
        self.assertEqual(simulation.snapshot(), before)
        assigned = simulation.step(assignments={"a": "job"})
        with self.assertRaisesRegex(InvalidStep, "Robot is unknown or busy"):
            simulation.step(assignments={"a": "other"})
        self.assertEqual(simulation.snapshot(), assigned)

    def test_task_station_roles_and_ids_are_validated(self):
        for tasks in (
            [TransportTask("job", "missing", "d")],
            [TransportTask("job", "d", "p")],
            [TransportTask("job", "p", "d"), TransportTask("job", "p", "d")],
        ):
            with self.subTest(tasks=tasks), self.assertRaises(ValueError):
                Simulation(self.warehouse, tasks=tasks)

    def test_pickup_and_dropoff_in_same_cell_use_separate_ticks(self):
        warehouse = Warehouse(1, 1, stations=[
            Station("p", (0, 0), StationKind.PICKUP),
            Station("d", (0, 0), StationKind.DROPOFF),
        ])
        simulation = Simulation(warehouse, [Robot("r", (0, 0))], [TransportTask("job", "p", "d")])
        loading_finished = simulation.step(assignments={"r": "job"})
        self.assertEqual(loading_finished.robots["r"].state, RobotState.UNLOADING)
        self.assertEqual(loading_finished.tasks["job"].status, TaskStatus.PICKED_UP)
        completed = simulation.step()
        self.assertEqual(completed.tasks["job"].completed_tick, 2)

    def test_planner_receives_assignments_without_committing_the_snapshot(self):
        simulation = Simulation(
            self.warehouse, [Robot("r", (0, 0))], [TransportTask("job", "p", "d")]
        )

        class Strategy:
            def assignments(self, warehouse, state):
                return {"r": "job"}

        class Planner:
            def next_moves(self, warehouse, state):
                self.seen = state
                return {"r": (1, 1)}

        planner = Planner()
        before = simulation.snapshot()
        with self.assertRaisesRegex(InvalidStep, "Forbidden transition"):
            simulation.step_with(Strategy(), planner)
        self.assertEqual(simulation.snapshot(), before)
        self.assertEqual(planner.seen.robots["r"].state, RobotState.TO_PICKUP)

        class ValidPlanner:
            def next_moves(self, warehouse, state):
                return {"r": warehouse.stations[state.tasks["job"].task.pickup_id].position}

        result = simulation.step_with(Strategy(), ValidPlanner())
        self.assertEqual(result.robots["r"].state, RobotState.LOADING)
        self.assertEqual(planner.seen.robots["r"].position, (0, 0))
