import psycopg
from psycopg.types.json import Jsonb


class Repository:
    def __init__(self, dsn: str):
        self.dsn = dsn

    def load_warehouse(self, simulation_id: int):
        with psycopg.connect(self.dsn, connect_timeout=5) as connection:
            return connection.execute(
                """SELECT w.width, w.height, w.layout
                   FROM simulations s JOIN warehouses w ON w.id = s.warehouse_id
                   WHERE s.id = %s AND s.status = 'running'""",
                (simulation_id,),
            ).fetchone()

    def save_result(self, simulation_id: int, state: dict):
        with psycopg.connect(self.dsn, connect_timeout=5) as connection:
            connection.execute(
                """INSERT INTO simulation_results (simulation_id, final_state, metrics)
                   VALUES (%s, %s, %s)""",
                (simulation_id, Jsonb(state), Jsonb({"steps": state["tick"]})),
            )
