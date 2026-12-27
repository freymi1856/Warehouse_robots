package main

import (
	"context"
	"encoding/json"
	"errors"
	"log"
	"net/http"
	"strconv"
	"time"

	"github.com/gorilla/websocket"
	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgconn"
	"github.com/labstack/echo/v4"

	"warehouse-robots/backend/pb"
)

func (a *application) routes() *echo.Echo {
	e := echo.New()
	e.HideBanner = true
	e.GET("/api/warehouses", a.listWarehouses)
	e.GET("/api/warehouses/:id", a.getWarehouse)
	e.POST("/api/simulations", a.start)
	e.GET("/api/simulations/:id", a.getSimulation)
	e.POST("/api/simulations/:id/stop", a.stop)
	e.GET("/ws/simulations/:id", a.watch)
	return e
}

func pathID(c echo.Context) (int32, error) {
	n, err := strconv.ParseInt(c.Param("id"), 10, 32)
	if err != nil || n <= 0 {
		return 0, echo.NewHTTPError(http.StatusBadRequest, "Некорректный идентификатор")
	}
	return int32(n), nil
}

func dbError(err error, missing string) error {
	if errors.Is(err, pgx.ErrNoRows) {
		return echo.NewHTTPError(http.StatusNotFound, missing)
	}
	log.Printf("database: %v", err)
	return echo.NewHTTPError(http.StatusInternalServerError, "Ошибка базы данных")
}

func (a *application) listWarehouses(c echo.Context) error {
	items, err := a.store.warehouses(c.Request().Context())
	if err != nil {
		return dbError(err, "")
	}
	return c.JSON(http.StatusOK, items)
}

func (a *application) getWarehouse(c echo.Context) error {
	id, err := pathID(c)
	if err != nil {
		return err
	}
	item, err := a.store.warehouse(c.Request().Context(), id)
	if err != nil {
		return dbError(err, "Склад не найден")
	}
	return c.JSON(http.StatusOK, item)
}

func (a *application) start(c echo.Context) error {
	var input struct {
		WarehouseID int32 `json:"warehouse_id"`
	}
	body := http.MaxBytesReader(c.Response(), c.Request().Body, 4096)
	if err := json.NewDecoder(body).Decode(&input); err != nil || input.WarehouseID <= 0 {
		return echo.NewHTTPError(http.StatusBadRequest, "Требуется положительный warehouse_id")
	}

	a.mu.Lock()
	defer a.mu.Unlock()
	conflict := echo.NewHTTPError(http.StatusConflict, "Симуляция уже выполняется")
	if a.active != nil {
		return conflict
	}
	ctx, cancel := context.WithTimeout(a.ctx, 5*time.Second)
	defer cancel()
	sim, err := a.store.create(ctx, input.WarehouseID)
	if err != nil {
		var pgErr *pgconn.PgError
		if errors.As(err, &pgErr) {
			switch pgErr.Code {
			case "23503":
				return echo.NewHTTPError(http.StatusNotFound, "Склад не найден")
			case "23505":
				return conflict
			}
		}
		return dbError(err, "")
	}
	r := &run{id: sim.ID, ready: make(chan struct{}), done: make(chan struct{}), changed: make(chan struct{})}
	a.active = r
	go a.execute(r)
	return c.JSON(http.StatusCreated, sim)
}

func (a *application) getSimulation(c echo.Context) error {
	id, err := pathID(c)
	if err != nil {
		return err
	}
	sim, err := a.store.simulation(c.Request().Context(), id)
	if err != nil {
		return dbError(err, "Симуляция не найдена")
	}
	return c.JSON(http.StatusOK, sim)
}

func (a *application) stop(c echo.Context) error {
	id, err := pathID(c)
	if err != nil {
		return err
	}
	r := a.currentRun(id)
	if r == nil {
		return a.getSimulation(c)
	}

	ctx, cancel := context.WithTimeout(c.Request().Context(), 5*time.Second)
	defer cancel()
	select {
	case <-r.ready:
	case <-ctx.Done():
		return echo.NewHTTPError(http.StatusGatewayTimeout, "Симуляция ещё не ответила. Повторите остановку")
	}
	if snapshot, _ := r.snapshot(); snapshot.Status != "running" {
		return a.getSimulation(c)
	}
	if _, err := a.python.StopSimulation(ctx, &pb.SimulationRequest{SimulationId: id}); err != nil {
		log.Printf("stop simulation %d: %v", id, err)
		return echo.NewHTTPError(http.StatusBadGateway, "Вычислительный сервис не подтвердил остановку")
	}
	return c.NoContent(http.StatusAccepted)
}

var upgrader = websocket.Upgrader{HandshakeTimeout: 5 * time.Second}

func (a *application) watch(c echo.Context) error {
	id, err := pathID(c)
	if err != nil {
		return err
	}
	r := a.currentRun(id)
	var saved event
	if r == nil {
		sim, err := a.store.simulation(c.Request().Context(), id)
		if err != nil {
			return dbError(err, "Симуляция не найдена")
		}
		if len(sim.FinalState) > 0 {
			saved.position = &position{}
			if err := json.Unmarshal(sim.FinalState, &saved); err != nil {
				return dbError(err, "")
			}
		}
		saved.SimulationID, saved.Status = id, sim.Status
		if saved.Status == "failed" {
			saved.Error = "Симуляция завершилась с ошибкой"
		}
	}

	conn, err := upgrader.Upgrade(c.Response(), c.Request(), nil)
	if err != nil {
		return nil
	}
	defer conn.Close()

	send := func(update *event) error {
		if err := conn.SetWriteDeadline(time.Now().Add(5 * time.Second)); err != nil {
			return err
		}
		return conn.WriteJSON(update)
	}
	if r == nil {
		_ = send(&saved)
		return nil
	}

	disconnected := make(chan struct{})
	go func() {
		defer close(disconnected)
		conn.SetReadLimit(1024)
		for {
			if _, _, err := conn.ReadMessage(); err != nil {
				return
			}
		}
	}()
	var last *event
	for {
		update, changed := r.snapshot()
		if update != nil && update != last {
			if err := send(update); err != nil || update.Status != "running" {
				return nil
			}
			last = update
		}
		select {
		case <-changed:
		case <-disconnected:
			return nil
		case <-a.ctx.Done():
			return nil
		}
	}
}
