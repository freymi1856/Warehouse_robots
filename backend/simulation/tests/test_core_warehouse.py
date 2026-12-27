import unittest

from core.warehouse import Station, StationKind, Warehouse


class WarehouseTests(unittest.TestCase):
    def test_rectangular_four_connected_grid_excludes_obstacles(self):
        warehouse = Warehouse(4, 2, obstacles=[(1, 0)])
        self.assertEqual(len(warehouse.graph), 7)
        self.assertEqual(dict(warehouse.neighbors((0, 0))), {(0, 1): 1.0})
        self.assertEqual(
            dict(warehouse.neighbors((2, 1))),
            {(1, 1): 1.0, (3, 1): 1.0, (2, 0): 1.0},
        )
        self.assertFalse(warehouse.is_passable((1, 0)))
        self.assertFalse(warehouse.is_passable((0, 2)))
        self.assertFalse(warehouse.can_move((2, 1), (3, 0)))

    def test_explicit_graph_keeps_directions_weights_and_isolated_cells(self):
        warehouse = Warehouse(3, 2, transitions={((0, 0), (1, 0)): 2.5})
        self.assertEqual(dict(warehouse.neighbors((0, 0))), {(1, 0): 2.5})
        self.assertTrue(warehouse.can_move((0, 0), (1, 0)))
        self.assertFalse(warehouse.can_move((1, 0), (0, 0)))
        self.assertTrue(warehouse.is_passable((1, 1)))
        self.assertEqual(dict(warehouse.neighbors((1, 1))), {})

    def test_invalid_layout_and_edges(self):
        with self.assertRaises(ValueError):
            Warehouse(0, 2)
        with self.assertRaises(ValueError):
            Warehouse(3, 2, obstacles=[(3, 0)])
        for transitions in (
            {((0, 0), (1, 1)): 1},
            {((0, 0), (0, 0)): 1},
            {((0, 0), (1, 0)): 1},
            {((2, 0), (3, 0)): 1},
            {((2, 0), (2, 1)): 0},
            {((2, 0), (2, 1)): -1},
            {((2, 0), (2, 1)): float("inf")},
            {((2, 0), (2, 1)): float("nan")},
        ):
            with self.subTest(transitions=transitions), self.assertRaises(ValueError):
                Warehouse(3, 2, obstacles=[(1, 0)], transitions=transitions)

    def test_stations_must_have_unique_ids_and_passable_positions(self):
        pickup = Station("pickup", (1, 0), StationKind.PICKUP, service_ticks=2)
        warehouse = Warehouse(3, 2, stations=[pickup])
        self.assertEqual(warehouse.stations["pickup"], pickup)
        for kwargs in (
            {"obstacles": [(1, 0)], "stations": [pickup]},
            {"stations": [pickup, Station("pickup", (2, 0), StationKind.DROPOFF)]},
            {"stations": [Station("outside", (3, 0), StationKind.DROPOFF)]},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                Warehouse(3, 2, **kwargs)
        with self.assertRaises(ValueError):
            Station("pickup", (1, 0), StationKind.PICKUP, service_ticks=0)
