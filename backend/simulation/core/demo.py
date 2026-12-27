from .engine import Simulation
from .models import Robot, Snapshot, TransportTask
from .warehouse import Station, StationKind, Warehouse


def show(snapshot: Snapshot) -> None:
    robots = " ".join(
        f"{robot.id}={robot.position}:{robot.state.value}" for robot in snapshot.robots.values()
    )
    tasks = " ".join(
        f"{state.task.id}={state.status.value}" for state in snapshot.tasks.values()
    )
    print(f"tick={snapshot.tick} {robots} | {tasks}")


def main() -> None:
    warehouse = Warehouse(
        4, 2,
        obstacles=[(2, 1)],
        stations=[
            Station("pickup", (1, 0), StationKind.PICKUP),
            Station("dropoff", (3, 0), StationKind.DROPOFF, service_ticks=2),
        ],
    )
    simulation = Simulation(
        warehouse,
        robots=[Robot("R1", (0, 0)), Robot("R2", (0, 1))],
        tasks=[TransportTask("T1", "pickup", "dropoff", arrival_tick=1)],
    )

    show(simulation.snapshot())
    show(simulation.step({"R2": (1, 1)}))
    show(simulation.step({"R1": (1, 0)}, assignments={"R1": "T1"}))
    show(simulation.step())
    show(simulation.step({"R1": (2, 0), "R2": (1, 0)}))
    show(simulation.step({"R1": (3, 0)}))
    show(simulation.step())
    show(simulation.step())


if __name__ == "__main__":
    main()
