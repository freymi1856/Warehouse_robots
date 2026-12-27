import unittest
from threading import Event

from model import simulate


class SimulationTests(unittest.TestCase):
    def test_route_ticks_and_completion(self):
        route = [[1, 1], [2, 1], [2, 2]]
        states = list(simulate(10, 10, route, lambda _: False))
        self.assertEqual([[state.x, state.y] for state in states], route)
        self.assertEqual([state.tick for state in states], [0, 1, 2])
        self.assertEqual([state.status for state in states], ["running", "running", "completed"])

    def test_stop_does_not_advance(self):
        stop = Event()
        states = simulate(10, 10, [[1, 1], [2, 1]], stop.wait)
        first = next(states)
        stop.set()
        terminal = next(states)
        self.assertEqual((terminal.tick, terminal.x, terminal.y), (first.tick, first.x, first.y))
        self.assertEqual(terminal.status, "stopped")
        with self.assertRaises(StopIteration):
            next(states)

    def test_rejects_diagonal_movement(self):
        with self.assertRaises(ValueError):
            list(simulate(10, 10, [[1, 1], [2, 2]], lambda _: False))
