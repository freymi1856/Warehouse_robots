import os
from concurrent.futures import ThreadPoolExecutor

import grpc

from infrastructure import Repository
from server import SimulationService
from simulation_pb2_grpc import add_SimulationServiceServicer_to_server


def main():
    server = grpc.server(ThreadPoolExecutor(max_workers=4))
    add_SimulationServiceServicer_to_server(
        SimulationService(Repository(os.getenv("DATABASE_URL", ""))), server
    )
    server.add_insecure_port(os.getenv("GRPC_LISTEN", "0.0.0.0:50051"))
    server.start()
    server.wait_for_termination()


if __name__ == "__main__":
    main()
