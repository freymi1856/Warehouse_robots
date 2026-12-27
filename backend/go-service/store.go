package main

import (
	"context"
	"encoding/json"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"
)

type warehouse struct {
	ID        int32           `json:"id"`
	Name      string          `json:"name"`
	Width     int             `json:"width"`
	Height    int             `json:"height"`
	Layout    json.RawMessage `json:"layout,omitempty"`
	CreatedAt time.Time       `json:"created_at"`
}

type simulation struct {
	ID          int32           `json:"id"`
	WarehouseID int32           `json:"warehouse_id"`
	Status      string          `json:"status"`
	Config      json.RawMessage `json:"config"`
	CreatedAt   time.Time       `json:"created_at"`
	StartedAt   time.Time       `json:"started_at"`
	FinishedAt  *time.Time      `json:"finished_at"`
	FinalState  json.RawMessage `json:"final_state,omitempty"`
	Metrics     json.RawMessage `json:"metrics,omitempty"`
}

type store struct{ db *pgxpool.Pool }

func (s store) warehouses(ctx context.Context) ([]warehouse, error) {
	rows, err := s.db.Query(ctx, "SELECT id, name, width, height, created_at FROM warehouses ORDER BY id")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := make([]warehouse, 0)
	for rows.Next() {
		var w warehouse
		if err := rows.Scan(&w.ID, &w.Name, &w.Width, &w.Height, &w.CreatedAt); err != nil {
			return nil, err
		}
		items = append(items, w)
	}
	return items, rows.Err()
}

func (s store) warehouse(ctx context.Context, id int32) (warehouse, error) {
	var w warehouse
	err := s.db.QueryRow(ctx, "SELECT id, name, width, height, layout, created_at FROM warehouses WHERE id=$1", id).
		Scan(&w.ID, &w.Name, &w.Width, &w.Height, &w.Layout, &w.CreatedAt)
	return w, err
}

func (s store) create(ctx context.Context, warehouseID int32) (simulation, error) {
	var sim simulation
	err := s.db.QueryRow(ctx, `INSERT INTO simulations (warehouse_id, status) VALUES ($1,'running')
		RETURNING id, warehouse_id, status, config, created_at, started_at`, warehouseID).
		Scan(&sim.ID, &sim.WarehouseID, &sim.Status, &sim.Config, &sim.CreatedAt, &sim.StartedAt)
	return sim, err
}

func (s store) simulation(ctx context.Context, id int32) (simulation, error) {
	var sim simulation
	err := s.db.QueryRow(ctx, `SELECT s.id, s.warehouse_id, s.status, s.config, s.created_at,
		s.started_at, s.finished_at, r.final_state, r.metrics
		FROM simulations s LEFT JOIN simulation_results r ON r.simulation_id=s.id WHERE s.id=$1`, id).
		Scan(&sim.ID, &sim.WarehouseID, &sim.Status, &sim.Config, &sim.CreatedAt,
			&sim.StartedAt, &sim.FinishedAt, &sim.FinalState, &sim.Metrics)
	return sim, err
}

func (s store) finish(ctx context.Context, id int32, status string) error {
	tag, err := s.db.Exec(ctx, "UPDATE simulations SET status=$2, finished_at=now() WHERE id=$1 AND status='running'", id, status)
	if err == nil && tag.RowsAffected() != 1 {
		return pgx.ErrNoRows
	}
	return err
}

func (s store) recoverInterrupted(ctx context.Context) error {
	_, err := s.db.Exec(ctx, `UPDATE simulations s SET status=COALESCE(
		(SELECT r.final_state->>'status' FROM simulation_results r WHERE r.simulation_id=s.id),
		'failed'), finished_at=now() WHERE s.status='running'`)
	return err
}
