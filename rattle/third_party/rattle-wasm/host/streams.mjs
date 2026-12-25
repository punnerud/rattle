const EBADF = 9n;
const EAGAIN = 11n;
const EFAULT = 14n;
const EINVAL = 22n;
const EPIPE = 32n;
const S_IFIFO = 0o010000;
const S_IFCHR = 0o020000;
const POLLIN = 1;
const POLLOUT = 4;
const POLLHUP = 16;
const POLLNVAL = 32;

export class Streams {
  constructor(files) {
    this.files = files;
    this.open = new Map([
      [0, { kind: 'in' }],
      [1, { kind: 'out' }],
      [2, { kind: 'err' }],
    ]);
    this.closing = new Set();
    files.isTaken = (fd) => this.open.has(fd);
  }

  get(fd) {
    return this.open.get(fd);
  }

  has(fd) {
    return this.open.has(fd) || this.files.has(fd);
  }

  free(least) {
    let fd = least;
    while (this.has(fd)) fd += 1;
    return fd;
  }

  close(fd) {
    this.closing.delete(fd);
    const entry = this.open.get(fd);
    if (!entry) return this.files.close(fd);
    this.open.delete(fd);
    if (entry.pipe) entry.pipe[entry.kind] -= 1;
    return 0n;
  }

  copy(from, to) {
    if (!this.has(from)) return -EBADF;
    if (from === to) return BigInt(to);
    if (this.has(to)) this.close(to);
    const entry = this.open.get(from);
    if (entry) {
      this.open.set(to, entry);
      if (entry.pipe) entry.pipe[entry.kind] += 1;
    } else {
      this.files.share(from, to);
    }
    return BigInt(to);
  }

  pipe(hurried = false) {
    const pipe = { data: new Uint8Array(0), reader: 1, writer: 1, hurried };
    const reader = this.free(0);
    this.open.set(reader, { kind: 'reader', pipe });
    const writer = this.free(0);
    this.open.set(writer, { kind: 'writer', pipe });
    return [reader, writer];
  }

  put(fd, chunk) {
    const entry = this.open.get(fd);
    if (!entry || entry.kind !== 'writer') return -EBADF;
    if (entry.pipe.reader === 0) return -EPIPE;
    const joined = new Uint8Array(entry.pipe.data.length + chunk.length);
    joined.set(entry.pipe.data);
    joined.set(chunk, entry.pipe.data.length);
    entry.pipe.data = joined;
    return BigInt(chunk.length);
  }

  take(fd, most, keeps = false) {
    const entry = this.open.get(fd);
    if (!entry || entry.kind !== 'reader') return -EBADF;
    const chunk = entry.pipe.data.slice(0, most);
    if (chunk.length === 0 && most > 0) return entry.pipe.writer === 0 ? chunk : -EAGAIN;
    if (!keeps) entry.pipe.data = entry.pipe.data.slice(chunk.length);
    return chunk;
  }

  waits(fd) {
    const entry = this.open.get(fd);
    if (!entry) return false;
    return entry.kind === 'in' || (entry.kind === 'reader' && !entry.pipe.hurried);
  }

  describe(fd) {
    const entry = this.open.get(fd);
    if (!entry) return null;
    return entry.pipe
      ? { mode: S_IFIFO | 0o600, size: 0, inode: 2 }
      : { mode: S_IFCHR | 0o620, size: 0, inode: 3 };
  }

  ready(fd, events, hasInput) {
    const entry = this.open.get(fd);
    if (!entry) return this.files.has(fd) ? events & (POLLIN | POLLOUT) : POLLNVAL;
    if (entry.kind === 'in') return hasInput() ? events & POLLIN : 0;
    if (entry.kind === 'reader') {
      if (entry.pipe.data.length > 0) return events & POLLIN;
      return entry.pipe.writer === 0 ? POLLHUP : 0;
    }
    return events & POLLOUT;
  }
}

export function streamCalls(streams, access, io) {
  const { bytes, view, at } = access;
  const terminal = (fd) => {
    const entry = streams.get(Number(fd));
    return entry !== undefined && !entry.pipe;
  };

  function write(fd, chunk) {
    const target = Number(fd);
    if (streams.files.has(target)) return streams.files.write(target, chunk);
    const entry = streams.get(target);
    if (!entry) return -EBADF;
    const size = BigInt(chunk.length);
    if (entry.kind === 'out') io.stdout(chunk);
    else if (entry.kind === 'err') io.stderr(chunk);
    else return streams.put(target, chunk);
    return size;
  }

  function chosen(n, pointer, wanted, hasInput) {
    if (pointer === 0n) return 0;
    const set = bytes(pointer, 128n);
    let count = 0;
    for (let fd = 0; fd < 1024; fd += 1) {
      const bit = 1 << (fd & 7);
      if (!(set[fd >> 3] & bit)) continue;
      const seen = fd < Number(n) ? streams.ready(fd, wanted, hasInput) : 0;
      if (seen & wanted) count += 1;
      else set[fd >> 3] &= ~bit;
    }
    return count;
  }

  function select(n, readers, writers, others, nanos) {
    const hasInput = () => io.waitInput(0);
    let count = chosen(n, readers, POLLIN, hasInput) + chosen(n, writers, POLLOUT, hasInput);
    if (others !== 0n) bytes(others, 128n).fill(0);
    if (count === 0 && nanos > 0n) io.sleep(nanos);
    return BigInt(count);
  }

  const interval = (pointer) => {
    const data = view();
    return data.getBigInt64(at(pointer), true) * 1000000000n + data.getBigInt64(at(pointer) + 8, true);
  };

  return {
    write,
    terminal,
    calls: {
      close: (fd) => streams.close(Number(fd)),
      dup: (fd) => streams.copy(Number(fd), streams.free(0)),
      dup2: (from, to) => streams.copy(Number(from), Number(to)),
      dup3: (from, to) => (from === to ? -EINVAL : streams.copy(Number(from), Number(to))),
      fcntl_dupfd: (fd, command, least) => streams.copy(Number(fd), streams.free(Number(least))),
      fcntl_dupfd_cloexec(fd, command, least) {
        const made = streams.copy(Number(fd), streams.free(Number(least)));
        if (made >= 0n) streams.closing.add(Number(made));
        return made;
      },
      fcntl_getfd(fd) {
        if (!streams.has(Number(fd))) return -EBADF;
        return streams.closing.has(Number(fd)) ? 1n : 0n;
      },
      fcntl_setfd(fd, command, value) {
        if (!streams.has(Number(fd))) return -EBADF;
        if (value & 1n) streams.closing.add(Number(fd));
        else streams.closing.delete(Number(fd));
        return 0n;
      },
      close_range_cloexec(first, last) {
        for (const fd of [...streams.open.keys(), ...streams.files.open.keys()]) {
          if (fd >= Number(first) && fd <= Number(last)) streams.closing.add(fd);
        }
        return 0n;
      },
      pipe(pointer) {
        const [reader, writer] = streams.pipe();
        view().setInt32(at(pointer), reader, true);
        view().setInt32(at(pointer) + 4, writer, true);
        return 0n;
      },
      pipe2(pointer, flags) {
        const [reader, writer] = streams.pipe((flags & 0o4000n) !== 0n);
        view().setInt32(at(pointer), reader, true);
        view().setInt32(at(pointer) + 4, writer, true);
        if (flags & 0o2000000n) {
          streams.closing.add(reader);
          streams.closing.add(writer);
        }
        return 0n;
      },
      tee(from, to, size) {
        const chunk = streams.take(Number(from), Number(size), true);
        return chunk instanceof Uint8Array ? streams.put(Number(to), chunk) : chunk;
      },
      splice(from, fromOffset, to, toOffset, size) {
        if (fromOffset !== 0n || toOffset !== 0n) return -EINVAL;
        const chunk = streams.take(Number(from), Number(size), true);
        if (!(chunk instanceof Uint8Array)) return chunk;
        const moved = write(to, chunk);
        if (moved > 0n) streams.take(Number(from), Number(moved));
        return moved;
      },
      select(n, readers, writers, others, timeout) {
        let nanos = 0n;
        if (timeout !== 0n) {
          const data = view();
          nanos = data.getBigInt64(at(timeout), true) * 1000000000n + data.getBigInt64(at(timeout) + 8, true) * 1000n;
        }
        return select(n, readers, writers, others, nanos);
      },
      pselect6(n, readers, writers, others, timeout) {
        return select(n, readers, writers, others, timeout === 0n ? 0n : interval(timeout));
      },
      gettimeofday(pointer) {
        if (pointer === 0n) return 0n;
        const nanos = io.realtime();
        view().setBigInt64(at(pointer), nanos / 1000000000n, true);
        view().setBigInt64(at(pointer) + 8, (nanos % 1000000000n) / 1000n, true);
        return 0n;
      },
      nanosleep(request) {
        if (request === 0n) return -EFAULT;
        io.sleep(interval(request));
        return 0n;
      },
      clock_nanosleep(clock, flags, request) {
        if (request === 0n) return -EFAULT;
        let nanos = interval(request);
        if (flags & 1n) nanos -= Number(clock) === 0 ? io.realtime() : io.monotonic();
        if (nanos > 0n) io.sleep(nanos);
        return 0n;
      },
    },
  };
}
