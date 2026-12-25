#!/usr/bin/env node
import { readFileSync, writeFileSync } from 'node:fs';
import { availableParallelism } from 'node:os';
import { Worker } from 'node:worker_threads';
import { makeIo, listingOf } from './node-io.mjs';
import { isThreaded, keeper, newControl, newMemory } from './threads.mjs';

const words = process.argv.slice(2);
let noWait = false;
let listing = null;
const folders = [];
const given = {};
while (words.length > 0 && words[0].startsWith('--')) {
  const option = words.shift();
  if (option === '--nowait') noWait = true;
  else if (option === '--dir') folders.push(words.shift());
  else if (option === '--file') {
    const [name, from] = words.shift().split('=');
    given[name] = readFileSync(from);
  }
  else if (option === '--files') listing = words.shift();
  else words.length = 0;
}
const path = words[0];
if (!path) {
  process.stderr.write('usage: node host/node.mjs [--nowait] [--dir FOLDER]... [--file NAME=PATH]... [--files LIST] program.wasm [argument...]\n');
  process.exit(2);
}

const terminal = {
  input: Boolean(process.stdin.isTTY),
  size: process.stdout.isTTY ? { rows: process.stdout.rows, columns: process.stdout.columns } : null,
};
const options = { args: words, env: process.env, stdin: noWait ? 'nowait' : 'block', folders, files: given };
const module = new WebAssembly.Module(readFileSync(path));

function finish(outcome, list) {
  if (outcome.reason !== 'returned' && outcome.reason !== 'exit') {
    process.stderr.write(`rattle-wasm: ${outcome.reason}\n`);
    if (outcome.stack && process.env.RATTLE_WASM_STACK) process.stderr.write(`${outcome.stack}\n`);
  }
  if (listing) writeFileSync(listing, list);
  process.exitCode = outcome.status;
}

const shared = {
  module,
  memory: isThreaded(module) ? newMemory([16384, 4096, 1024, 1]) : null,
  control: newControl(),
  options: { ...options, env: { ...process.env } },
  terminal,
  processors: availableParallelism(),
  wantsListing: Boolean(listing),
};

const kept = shared.memory ? keeper(shared.memory, shared.control, makeIo(terminal), options) : null;

function start(extra, stackSizeMb) {
  const worker = new Worker(new URL('./node-thread.mjs', import.meta.url), {
    workerData: { ...shared, ...extra },
    resourceLimits: { stackSizeMb },
  });
  worker.on('message', (message) => {
    if (message.type === 'call') {
      try {
        kept.call(message);
      } catch (error) {
        process.stderr.write(`rattle-wasm host: ${error.stack ?? error}\n`);
        process.exit(134);
      }
    } else if (message.type === 'spawn') {
      start({ role: 'thread', slot: message.slot, job: message.job }, 16);
    } else if (message.type === 'exit') {
      finish(message, kept && listing ? listingOf(kept.host.files) : message.listing);
      process.exit();
    }
  });
  worker.on('error', (error) => {
    process.stderr.write(`rattle-wasm host: ${error.stack ?? error}\n`);
    process.exit(134);
  });
}

start({ role: 'main' }, 64);
