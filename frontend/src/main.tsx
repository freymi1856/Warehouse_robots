import { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';

type Warehouse = { id: number; name: string; width: number; height: number };
type Status = 'running' | 'completed' | 'stopped' | 'failed';
type Simulation = { id: number; status: Status };
type Update = {
  simulation_id: number;
  tick?: number;
  robot_id?: number;
  x?: number;
  y?: number;
  status: Status;
  error?: string;
};

const statusText: Record<Status, string> = {
  running: 'Выполняется',
  completed: 'Завершена',
  stopped: 'Остановлена',
  failed: 'Ошибка',
};

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error('Не удалось подключиться к серверу');
  }
  if (!response.ok) {
    const error = await response.json().catch(() => undefined);
    throw new Error(error?.message ?? 'Ошибка сервера (' + response.status + ')');
  }
  if (response.status === 202 && !response.headers.get('content-type')) {
    return undefined as T;
  }
  return response.json();
}

function App() {
  const [warehouse, setWarehouse] = useState<Warehouse>();
  const [simulation, setSimulation] = useState<Simulation>();
  const [update, setUpdate] = useState<Update>();
  const [busy, setBusy] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [connectionLost, setConnectionLost] = useState(false);
  const [error, setError] = useState('');
  const id = simulation?.id;
  const status = simulation?.status;

  useEffect(() => {
    request<Warehouse[]>('/api/warehouses')
      .then(([first]) => {
        if (!first) throw new Error('Демонстрационный склад отсутствует');
        return request<Warehouse>('/api/warehouses/' + first.id);
      })
      .then(setWarehouse)
      .catch((error: Error) => setError(error.message));
  }, []);

  useEffect(() => {
    if (id === undefined) return;
    const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
    const socket = new WebSocket(protocol + '//' + location.host + '/ws/simulations/' + id);
    let disposed = false;
    let terminalReceived = false;
    socket.onmessage = ({ data }) => {
      if (disposed) return;
      const state = JSON.parse(data) as Update;
      if (state.simulation_id !== id) return;
      terminalReceived = state.status !== 'running';
      setUpdate(state);
      setSimulation({ id, status: state.status });
      if (terminalReceived) {
        setStopping(false);
        if (state.error) setError(state.error);
        socket.close();
      }
    };
    socket.onclose = () => {
      if (disposed || terminalReceived) return;
      setError('Соединение с потоком симуляции потеряно');
      setStopping(false);
      setConnectionLost(true);
      request<Simulation>('/api/simulations/' + id)
        .then((latest) => {
          if (!disposed) setSimulation(latest);
        })
        .catch(() => {});
    };
    return () => {
      disposed = true;
      socket.close();
    };
  }, [id]);

  async function start() {
    if (!warehouse) return;
    setBusy(true);
    setError('');
    try {
      const next = await request<Simulation>('/api/simulations', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ warehouse_id: warehouse.id }),
      });
      setUpdate(undefined);
      setConnectionLost(false);
      setStopping(false);
      setSimulation(next);
    } catch (error) {
      setError((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function stop() {
    setStopping(true);
    setError('');
    try {
      const latest = await request<Simulation | undefined>('/api/simulations/' + id + '/stop', { method: 'POST' });
      if (latest?.status && latest.status !== 'running') {
        setSimulation(latest);
        setStopping(false);
      } else if (connectionLost) {
        setStopping(false);
      }
    } catch (error) {
      setError((error as Error).message);
      setStopping(false);
    }
  }

  return (
    <main>
      <header>
        <h1>Warehouse Robots</h1>
        <p>{warehouse ? warehouse.name + ' · ' + warehouse.width + ' × ' + warehouse.height : error ? 'Склад недоступен' : 'Загрузка склада…'}</p>
      </header>
      <div className="layout">
        {warehouse && (
          <div className="warehouse" role="img" aria-label={
            update?.x !== undefined && update.y !== undefined
              ? 'Робот в клетке (' + update.x + ', ' + update.y + ')'
              : 'Сетка склада ' + warehouse.width + ' на ' + warehouse.height
          } style={{ gridTemplateColumns: 'repeat(' + warehouse.width + ', 1fr)' }}>
            {Array.from({ length: warehouse.width * warehouse.height }, (_, index) => (
              <div className="cell" key={index}>
                {update?.x === index % warehouse.width && update?.y === Math.floor(index / warehouse.width) && (
                  <span className="robot" data-testid="robot">{update.robot_id}</span>
                )}
              </div>
            ))}
          </div>
        )}
        <aside>
          <h2>Симуляция</h2>
          {update?.x === undefined && (
            <p className="legend"><span className="robot" aria-hidden="true">1</span> Робот 1</p>
          )}
          <dl aria-live="polite">
            <div><dt>Статус</dt><dd data-testid="status">{status ? statusText[status] : 'Готова к запуску'}</dd></div>
            <div><dt>Тик</dt><dd data-testid="tick">{update?.tick ?? '—'}</dd></div>
            <div><dt>Координаты</dt><dd>{update?.x !== undefined ? '(' + update.x + ', ' + update.y + ')' : '—'}</dd></div>
          </dl>
          <div className="actions">
            <button onClick={start} disabled={!warehouse || busy || (status === 'running' && !connectionLost)}>Запустить</button>
            <button className="secondary" onClick={stop} disabled={status !== 'running' || stopping}>Остановить</button>
          </div>
          {error && <p className="error" role="alert">{error}</p>}
        </aside>
      </div>
    </main>
  );
}

createRoot(document.getElementById('root')!).render(<App />);
