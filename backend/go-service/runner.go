package main

import (
	"context"
	"fmt"
	"log"
	"sync"
	"time"

	"warehouse-robots/backend/pb"
)

type position struct {
	Tick    int32 `json:"tick"`
	RobotID int32 `json:"robot_id"`
	X       int32 `json:"x"`
	Y       int32 `json:"y"`
}

type event struct {
	SimulationID int32 `json:"simulation_id"`
	*position
	Status string `json:"status"`
	Error  string `json:"error,omitempty"`
}

type run struct {
	id      int32
	ready   chan struct{}
	done    chan struct{}
	mu      sync.Mutex
	latest  *event
	changed chan struct{}
}

func (r *run) publish(update event) {
	r.mu.Lock()
	defer r.mu.Unlock()
	if r.latest == nil {
		close(r.ready)
	}
	r.latest = &update
	close(r.changed)
	r.changed = make(chan struct{})
}

func (r *run) snapshot() (*event, <-chan struct{}) {
	r.mu.Lock()
	defer r.mu.Unlock()
	return r.latest, r.changed
}

type application struct {
	store  store
	python pb.SimulationServiceClient
	ctx    context.Context
	mu     sync.Mutex
	active *run
}

func (a *application) currentRun(id int32) *run {
	a.mu.Lock()
	defer a.mu.Unlock()
	if a.active != nil && a.active.id == id {
		return a.active
	}
	return nil
}

func (a *application) execute(r *run) {
	defer close(r.done)
	ctx, cancel := context.WithTimeout(a.ctx, time.Minute)
	defer cancel()

	final, err := a.consume(ctx, r)
	if err != nil {
		log.Printf("simulation %d: %v", r.id, err)
		final = event{SimulationID: r.id, Status: "failed", Error: "Ошибка вычислительного сервиса"}
		if latest, _ := r.snapshot(); latest != nil {
			final.position = latest.position
		}
	}
	dbCtx, dbCancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer dbCancel()

	a.mu.Lock()
	defer a.mu.Unlock()
	if err := a.store.finish(dbCtx, r.id, final.Status); err != nil {
		log.Printf("simulation %d status: %v", r.id, err)
		final.Status = "failed"
		final.Error = "Не удалось обновить статус в базе данных"
	}
	r.publish(final)
	a.active = nil
}

func (a *application) consume(ctx context.Context, r *run) (event, error) {
	stream, err := a.python.RunSimulation(ctx, &pb.SimulationRequest{SimulationId: r.id})
	if err != nil {
		return event{}, err
	}
	for {
		state, err := stream.Recv()
		if err != nil {
			return event{}, fmt.Errorf("stream ended without a final state: %w", err)
		}
		if state.SimulationId != r.id {
			return event{}, fmt.Errorf("unexpected simulation ID %d", state.SimulationId)
		}
		update := event{
			SimulationID: state.SimulationId,
			position:     &position{Tick: state.Tick, RobotID: state.RobotId, X: state.X, Y: state.Y},
			Status:       state.Status,
		}
		switch update.Status {
		case "running":
			r.publish(update)
		case "completed", "stopped":
			return update, nil
		default:
			return event{}, fmt.Errorf("unexpected status %q", update.Status)
		}
	}
}
