import { createHost } from './host.mjs';

export const MOST_THREADS = 64;
const SLOT_INTS = 8;
const IDLE = 1;
const CLAIMED = 2;
const RUN = 3;
const FREED = 1 + MOST_THREADS * SLOT_INTS;
const REPLACED = FREED + 1;
const PATIENCE = 10000;
const EAGAIN = 11n;
const WAITS_TO_READ = new Set(['read', 'readv', 'tee', 'splice']);
const WAITS_FOR_ANY = new Set(['poll', 'ppoll', 'select', 'pselect6']);

const place = (slot) => 1 + slot * SLOT_INTS;

export function newControl() {
  return new SharedArrayBuffer(4 * (REPLACED + 3));
}

export function untouched(buffer) {
  const control = new Int32Array(buffer);
  return (fd) => Atomics.load(control, REPLACED + fd) === 0;
}

export function caller(post) {
  const cell = new SharedArrayBuffer(16);
  const state = new Int32Array(cell, 0, 1);
  const result = new BigInt64Array(cell, 8, 1);
  return (name, args) => {
    Atomics.store(state, 0, 0);
    post({ type: 'call', name, args, cell });
    while (Atomics.load(state, 0) === 0) Atomics.wait(state, 0, 0);
    return Atomics.load(result, 0);
  };
}

export function keeper(memory, buffer, io, options = {}) {
  const control = new Int32Array(buffer);
  let asked = null;
  const patient = {
    ...io,
    read: (limit) => io.read(limit, false),
    waitInput(timeout) {
      if (io.waitInput(0)) return true;
      asked = timeout;
      return false;
    },
    sleep(nanos) {
      asked = Number(nanos) / 1e6;
    },
  };
  const host = createHost(patient, { ...options, memory });
  const first = [0, 1, 2].map((fd) => host.streams.get(fd));
  const waiting = [];
  let timer = null;

  const sets = (request) => request.args.slice(1, 4).map((pointer) => (pointer === 0n
    ? null
    : new Uint8Array(memory.buffer, Number(pointer & 0xffffffffn), 128)));

  function attempt(request) {
    const handler = host.calls[request.name];
    if (request.sets) sets(request).forEach((set, index) => set && set.set(request.sets[index]));
    asked = null;
    const result = handler(...request.args);
    for (let fd = 0; fd <= 2; fd += 1) Atomics.store(control, REPLACED + fd, host.streams.get(fd) === first[fd] ? 0 : 1);
    if (result === -EAGAIN && WAITS_TO_READ.has(request.name) && host.streams.waits(Number(request.args[0]))) return false;
    if (result === 0n && WAITS_FOR_ANY.has(request.name) && asked !== null && asked !== 0) {
      if (request.until === undefined) request.until = asked < 0 ? Infinity : performance.now() + asked;
      if (performance.now() < request.until) return false;
    }
    new BigInt64Array(request.cell, 8, 1)[0] = result;
    const state = new Int32Array(request.cell, 0, 1);
    Atomics.store(state, 0, 1);
    Atomics.notify(state, 0);
    return true;
  }

  function again() {
    let index = 0;
    while (index < waiting.length) {
      if (attempt(waiting[index])) {
        waiting.splice(index, 1);
        index = 0;
      } else {
        index += 1;
      }
    }
    if (waiting.length > 0 && timer === null) {
      timer = setInterval(again, 2);
    } else if (waiting.length === 0 && timer !== null) {
      clearInterval(timer);
      timer = null;
    }
  }

  return {
    host,
    call(request) {
      if (request.name === 'select' || request.name === 'pselect6') {
        request.sets = sets(request).map((set) => (set ? set.slice() : null));
      }
      if (!attempt(request)) waiting.push(request);
      again();
    },
    stop() {
      if (timer !== null) clearInterval(timer);
      timer = null;
    },
  };
}

export function isThreaded(module) {
  return WebAssembly.Module.imports(module).some((entry) => entry.kind === 'memory');
}

export function newMemory(sizes = [4096, 1024, 1]) {
  for (const initial of sizes) {
    for (const maximum of [65536, 32768, 16384, 8192, 4096]) {
      if (maximum < initial) continue;
      try {
        return new WebAssembly.Memory({ initial, maximum, shared: true });
      } catch (error) {
        if (!(error instanceof RangeError)) throw error;
      }
    }
  }
  throw new RangeError('no shared memory could be made');
}

export function spawner(buffer, ask) {
  const control = new Int32Array(buffer);
  return (entry, argument, region, bytes) => {
    const job = [entry, Number(BigInt.asIntN(32, argument)), Number(BigInt.asIntN(32, argument >> 32n)), region, bytes];
    for (;;) {
      const freed = Atomics.load(control, FREED);
      for (let slot = 0; slot < MOST_THREADS; slot += 1) {
        const at = place(slot);
        if (Atomics.compareExchange(control, at, IDLE, CLAIMED) === IDLE) {
          job.forEach((value, index) => Atomics.store(control, at + 1 + index, value));
          Atomics.store(control, at, RUN);
          Atomics.notify(control, at);
          return 1;
        }
      }
      const slot = Atomics.add(control, 0, 1);
      if (slot < MOST_THREADS) {
        ask({ type: 'spawn', slot, job });
        return 1;
      }
      Atomics.sub(control, 0, 1);
      if (Atomics.wait(control, FREED, freed, PATIENCE) === 'timed-out') return 0;
    }
  };
}

export function serve(buffer, slot, first, runJob) {
  const control = new Int32Array(buffer);
  const at = place(slot);
  let job = first;
  for (;;) {
    if (job) {
      const argument = (BigInt.asUintN(32, BigInt(job[2])) << 32n) | BigInt.asUintN(32, BigInt(job[1]));
      runJob({ entry: job[0], argument, region: job[3], bytes: job[4] });
    }
    Atomics.store(control, at, IDLE);
    Atomics.add(control, FREED, 1);
    Atomics.notify(control, FREED);
    for (;;) {
      const state = Atomics.load(control, at);
      if (state === RUN) break;
      Atomics.wait(control, at, state);
    }
    job = [1, 2, 3, 4, 5].map((index) => Atomics.load(control, at + index));
  }
}

export function park() {
  Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0);
}

const pageIo = (tell) => ({
  stdout: (chunk) => tell({ type: 'stdout', chunk }),
  stderr: (chunk) => tell({ type: 'stderr', chunk }),
  read: () => null,
  pending: () => 0,
  waitInput: () => false,
  realtime: () => BigInt(Math.round((performance.timeOrigin + performance.now()) * 1e6)),
  monotonic: () => BigInt(Math.round(performance.now() * 1e6)),
  sleep() {},
  random: (target) => crypto.getRandomValues(target),
  size: () => null,
});

export function attend(makeWorker, start, onMessage, warm = 0, files = {}) {
  const workers = [];
  let shared = null;
  let kept = null;

  function add(slot, job) {
    const worker = makeWorker();
    worker.onmessage = (event) => {
      if (!take(event.data)) onMessage(event.data);
    };
    worker.onerror = (event) => onMessage({ type: 'exit', status: 134, reason: String(event.message ?? event) });
    worker.postMessage({ ...start, ...shared, type: 'thread', slot, job });
    workers.push(worker);
  }

  function take(message) {
    if (message.type === 'call') {
      kept.call(message);
      return true;
    }
    if (message.type === 'threads') {
      shared = { module: message.module, memory: message.memory, threads: message.threads };
      kept = keeper(message.memory, message.threads, pageIo(onMessage), {
        files,
        onFile: (name, bytes) => onMessage({ type: 'file', name, bytes: bytes ? bytes.slice() : null }),
      });
      const control = new Int32Array(message.threads);
      for (let count = 0; count < warm; count += 1) {
        const slot = Atomics.add(control, 0, 1);
        if (slot < MOST_THREADS) add(slot, null);
      }
      return true;
    }
    if (message.type === 'spawn') {
      add(message.slot, message.job);
      return true;
    }
    return false;
  }

  return {
    take,
    stop() {
      if (kept) kept.stop();
      for (const worker of workers) worker.terminate();
      workers.length = 0;
    },
  };
}
