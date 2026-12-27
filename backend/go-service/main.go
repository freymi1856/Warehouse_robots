package main

import (
	"context"
	"errors"
	"log"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"
	"google.golang.org/grpc"
	"google.golang.org/grpc/credentials/insecure"

	"warehouse-robots/backend/pb"
)

func main() {
	if err := serve(); err != nil {
		log.Fatal(err)
	}
}

func serve() error {
	ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer cancel()
	startup, stopStartup := context.WithTimeout(ctx, 10*time.Second)
	defer stopStartup()
	db, err := pgxpool.New(startup, os.Getenv("DATABASE_URL"))
	if err != nil {
		return err
	}
	defer db.Close()
	repository := store{db: db}
	if err := repository.recoverInterrupted(startup); err != nil {
		return err
	}

	target := os.Getenv("PYTHON_GRPC_ADDR")
	if target == "" {
		target = "localhost:50051"
	}
	grpcConn, err := grpc.NewClient(target, grpc.WithTransportCredentials(insecure.NewCredentials()))
	if err != nil {
		return err
	}
	defer grpcConn.Close()

	app := &application{store: repository, python: pb.NewSimulationServiceClient(grpcConn), ctx: ctx}
	address := os.Getenv("HTTP_LISTEN")
	if address == "" {
		address = ":8080"
	}
	server := &http.Server{Addr: address, Handler: app.routes(), ReadHeaderTimeout: 5 * time.Second}
	serverErr := make(chan error, 1)
	go func() {
		log.Printf("HTTP listening on %s", address)
		serverErr <- server.ListenAndServe()
	}()
	select {
	case err := <-serverErr:
		return err
	case <-ctx.Done():
	}
	shutdown, stopShutdown := context.WithTimeout(context.Background(), 7*time.Second)
	defer stopShutdown()
	if err := server.Shutdown(shutdown); err != nil && !errors.Is(err, http.ErrServerClosed) {
		return err
	}
	app.mu.Lock()
	active := app.active
	app.mu.Unlock()
	if active != nil {
		select {
		case <-active.done:
		case <-shutdown.Done():
			return shutdown.Err()
		}
	}
	return nil
}
