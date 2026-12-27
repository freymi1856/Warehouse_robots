# Первый технический прототип

[Запуск из корня проекта](../README.md#запуск-прототипа) · [Архитектура](architecture.md) · [Следующие этапы](roadmap.md)

Прототип работает в четырёх контейнерах. Frontend раздаёт React через Nginx и передаёт REST-запросы и WebSocket в Go. Go и Python работают внутри логического блока Backend и подключаются к PostgreSQL напрямую. Общая схема и целевое устройство Python показаны в [описании архитектуры](architecture.md).

Frontend получает склад и запускает симуляцию через Go. Go создаёт запись со статусом `running` и вызывает Python по gRPC с её ID. Python загружает маршрут из PostgreSQL. Первый снимок показывает стартовую клетку на тике 0. Далее робот перемещается по одному ортогональному ребру каждые 350 мс. Go передаёт координаты через WebSocket. Браузер выставляет маркер по полученным снимкам.

При остановке Go вызывает отдельный RPC. Python прерывает ожидание до следующего тика, сохраняет последнее состояние и число пройденных шагов. При обычном завершении сохраняется конечная клетка. В обоих случаях Python отправляет итоговое событие после записи результата, а Go обновляет статус до публикации события в браузере. При сбое RPC Go записывает `failed`.

## HTTP и WebSocket

| Метод и путь | Ответ |
| --- | --- |
| `GET /api/warehouses` | Список складов без поля `layout` |
| `GET /api/warehouses/{id}` | Размеры и конфигурация выбранного склада |
| `POST /api/simulations` | `201` с записью запуска для тела `{"warehouse_id": 1}`. `409`, если уже выполняется симуляция |
| `GET /api/simulations/{id}` | Статус и, если записаны, `final_state` и `metrics` |
| `POST /api/simulations/{id}/stop` | `202` для принятого запроса, `200` с записью для завершённого запуска |
| `GET /ws/simulations/{id}` | Поток JSON-событий с последним доступным снимком при подключении |

Обычный снимок содержит `simulation_id`, `tick`, `robot_id`, `x`, `y`, `status`. Нумерация координат начинается с нуля. Статусы: `running`, `completed`, `stopped` и `failed`. Ошибка до первого снимка может прийти без координат, с полем `error`. WebSocket передаёт актуальный снимок и может пропускать устаревшие сообщения у медленного клиента. После завершения повторное подключение отдаёт итог из PostgreSQL.

## gRPC и PostgreSQL

`RunSimulation` открывает серверный поток. `StopSimulation` позволяет закончить его со статусом `stopped` и сохранить результат. Отмена контекста прерывает выполнение при разрыве gRPC. Общий контракт находится в [simulation.proto](../proto/simulation.proto), сгенерированные файлы Go и Python хранятся рядом с сервисами.

| Таблица | Поля | Доступ в прототипе |
| --- | --- | --- |
| `warehouses` | `id`, `name`, `width`, `height`, `layout` JSONB, `created_at` | Миграция добавляет склад 10 × 10 с заданным маршрутом. Сервисы читают конфигурацию |
| `simulations` | `id`, `warehouse_id`, `status`, `config` JSONB, `created_at`, `started_at`, `finished_at` | Go создаёт запись и меняет статус. Python читает связь со складом |
| `simulation_results` | `simulation_id`, `final_state` JSONB, `metrics` JSONB, `created_at` | Python записывает один итог на запуск. Go читает его для API и повторной подписки |

SQL-скрипты в [migrations](../migrations/) выполняются PostgreSQL при первом запуске с пустым томом. Промежуточные тики передаются по сети и остаются в памяти. После перезапуска единственного экземпляра Go незавершённым записям присваивается сохранённый итоговый статус либо `failed`, если результат отсутствует.

## Проверки

Из корня репозитория при запущенном Compose:

```sh
node tests/smoke.mjs
docker compose exec python python -m unittest discover -s tests -v
docker compose exec postgres psql -U warehouse -d warehouse -c "SELECT s.id, s.status, r.final_state, r.metrics FROM simulations s LEFT JOIN simulation_results r ON r.simulation_id = s.id ORDER BY s.id DESC;"
```

Для `tests/smoke.mjs` нужен Node.js 24. Если порт Frontend изменён, задайте URL через `WAREHOUSE_URL`. Для SQL-команды при другой конфигурации подставьте свои `POSTGRES_USER` и `POSTGRES_DB`. Тесты Go запускаются командой `go test ./...` из `backend/go-service`. Сборка Frontend проверяется командой `npm ci` и затем `npm run build` в `frontend`.

## Границы реализации

Прототип рассчитан на один экземпляр Go и одну активную симуляцию. Маршрут задан в исходной конфигурации PostgreSQL. Python вычисляет демонстрационные тики, а CSS Grid во Frontend отображает полученные снимки. Полноценная математическая модель, MDP и Cooperative A* планируются внутри Python-сервиса. Для графического движка во Frontend рассматривается PixiJS, выбор пока открыт. Редактор склада, распределение заданий и авторизация относятся к будущим этапам.
