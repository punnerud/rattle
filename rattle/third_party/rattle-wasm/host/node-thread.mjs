import { parentPort, workerData } from 'node:worker_threads';
import { createHost, run, runThread } from './host.mjs';
import { makeIo, listingOf } from './node-io.mjs';
import { caller, park, serve, spawner, untouched } from './threads.mjs';

const { module, memory, control, role, options, terminal, processors, wantsListing } = workerData;
const host = createHost(makeIo(terminal), {
  ...options,
  memory,
  processors,
  spawn: memory ? spawner(control, (message) => parentPort.postMessage(message)) : undefined,
  remote: memory ? caller((message) => parentPort.postMessage(message)) : undefined,
  untouched: untouched(control),
});
const instance = new WebAssembly.Instance(module, host.imports(module));

function leave(outcome, listing = null) {
  parentPort.postMessage({ type: 'exit', status: outcome.status, reason: outcome.reason, stack: outcome.error?.stack, listing });
  park();
}

if (role === 'main') {
  const outcome = run(instance, host);
  leave(outcome, wantsListing && !memory ? listingOf(host.files) : null);
} else {
  serve(control, workerData.slot, workerData.job, (job) => {
    const outcome = runThread(instance, job);
    if (outcome) leave(outcome);
  });
}
