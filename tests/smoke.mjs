import assert from 'node:assert/strict';

const base = process.env.WAREHOUSE_URL ?? 'http://localhost:8080';

function api(path, options) {
  return fetch(base + path, { ...options, signal: AbortSignal.timeout(5000) });
}

function post(path, body) {
  return api(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
}

async function read(response, status) {
  assert.equal(response.status, status, await response.clone().text());
  return response.json();
}

function watch(id, onState = () => {}) {
  return new Promise((resolve, reject) => {
    const url = new URL('/ws/simulations/' + id, base);
    url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:';
    const connection = new WebSocket(url);
    const states = [];
    const timer = setTimeout(() => fail(new Error('Timed out waiting for final state')), 12000);

    function fail(error) {
      clearTimeout(timer);
      connection.close();
      reject(error);
    }

    connection.addEventListener('error', () => fail(new Error('WebSocket connection failed')));
    connection.addEventListener('close', () => {
      if (states.at(-1)?.status === 'running' || states.length === 0) {
        fail(new Error('WebSocket closed before the final state'));
      }
    });
    connection.addEventListener('message', async ({ data }) => {
      try {
        const state = JSON.parse(data);
        assert.equal(state.simulation_id, id);
        states.push(state);
        if (state.status !== 'running') {
          clearTimeout(timer);
          connection.close();
          resolve(states);
          return;
        }
        await onState(state);
      } catch (error) {
        fail(error);
      }
    });
  });
}

async function verifyResult(id, terminal) {
  const record = await read(await api('/api/simulations/' + id), 200);
  assert.equal(record.status, terminal.status);
  assert.ok(record.finished_at);
  assert.deepEqual(record.final_state, terminal);
  assert.equal(record.metrics.steps, terminal.tick);
}

const [warehouse] = await read(await api('/api/warehouses'), 200);
const demo = await read(await api('/api/warehouses/' + warehouse.id), 200);
assert.deepEqual([demo.width, demo.height], [10, 10]);
assert.equal((await api('/api/warehouses/2147483647')).status, 404);
assert.equal((await post('/api/simulations', { warehouse_id: 2147483647 })).status, 404);

const input = { warehouse_id: demo.id };
const completed = await read(await post('/api/simulations', input), 201);
assert.equal((await post('/api/simulations', input)).status, 409);
// Subscribe after movement has started to test replay of the latest state.
await new Promise((resolve) => setTimeout(resolve, 700));
const updates = await watch(completed.id);
assert.ok(updates.length > 2, 'Expected multiple WebSocket updates');
assert.equal(updates[0].status, 'running');
const destination = updates.at(-1);
assert.equal(destination.status, 'completed');
assert.equal(destination.tick, demo.layout.route.length - 1);
for (const [index, state] of updates.entries()) {
  assert.equal(state.robot_id, 1);
  assert.deepEqual([state.x, state.y], demo.layout.route[state.tick]);
  if (index) assert.ok(state.tick > updates[index - 1].tick);
}
await verifyResult(completed.id, destination);
assert.deepEqual(await watch(completed.id), [destination]);
console.log('Natural completion, late subscription, persisted result and HTTP 409 passed');

const stopped = await read(await post('/api/simulations', input), 201);
let stopRequested = false;
let stopResponse;
const stoppedUpdates = await watch(stopped.id, () => {
  if (stopRequested) return;
  stopRequested = true;
  stopResponse = post('/api/simulations/' + stopped.id + '/stop', {});
});
assert.equal((await stopResponse).status, 202);
const terminal = stoppedUpdates.at(-1);
assert.equal(terminal.status, 'stopped');
assert.ok(terminal.tick < destination.tick);
await verifyResult(stopped.id, terminal);
assert.equal((await post('/api/simulations/' + stopped.id + '/stop', {})).status, 200);
console.log('Cancellation, persisted partial result and repeated stop passed');
