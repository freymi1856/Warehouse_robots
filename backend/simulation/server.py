import logging
from dataclasses import asdict
from threading import Event, Lock

import grpc
import psycopg

import simulation_pb2 as pb
import simulation_pb2_grpc as rpc
from infrastructure import Repository
from model import simulate


class SimulationService(rpc.SimulationServiceServicer):
    def __init__(self, repository: Repository):
        self.repository = repository
        self.active: dict[int, Event] = {}
        self.lock = Lock()

    def RunSimulation(self, request, context):
        simulation_id = request.simulation_id
        stop = Event()
        with self.lock:
            if simulation_id in self.active:
                context.abort(grpc.StatusCode.ALREADY_EXISTS, "Simulation already running")
            self.active[simulation_id] = stop
        if not context.add_callback(stop.set):
            stop.set()

        try:
            warehouse = self.repository.load_warehouse(simulation_id)
            if warehouse is None:
                context.abort(grpc.StatusCode.NOT_FOUND, "Active simulation not found")
            width, height, layout = warehouse
            for state in simulate(width, height, layout.get("route", []), stop.wait):
                if not context.is_active():
                    return
                update = {"simulation_id": simulation_id, "robot_id": 1, **asdict(state)}
                if state.status != "running":
                    self.repository.save_result(simulation_id, update)
                yield pb.SimulationState(**update)
        except (ValueError, TypeError, AttributeError) as error:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(error))
        except psycopg.Error:
            logging.exception("PostgreSQL error in simulation %d", simulation_id)
            context.abort(grpc.StatusCode.INTERNAL, "Simulation database operation failed")
        finally:
            with self.lock:
                self.active.pop(simulation_id, None)

    def StopSimulation(self, request, context):
        with self.lock:
            stop = self.active.get(request.simulation_id)
            if stop is not None:
                stop.set()
        return pb.StopReply(accepted=stop is not None)
