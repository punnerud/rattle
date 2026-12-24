/// How a Rust program hosts the Rattle runtime: rattle-build's part of the generated file.
///
/// The Rattle object is a program whose `main` (rattle-build's host crate) does nothing but call
/// [`rattle_build_park`]. Its start, renamed `rattle_build_start`, sets up what a Rattle call needs
/// (the inputs, the stack sizes, the thread key, the statics and tables) and then runs that `main` on a
/// stack of its own. [`init`] runs the start on a thread of its own, once, and returns when `main`
/// has parked, so that from then on any Rust thread may call the exports. Every safe wrapper calls
/// `init` first; a raw `ffi` call before it ends the process with SIGILL.
#[allow(dead_code, clippy::all)]
pub mod rattle_runtime {
    use std::ffi::c_char;
    use std::sync::{Condvar, Mutex, Once};

    unsafe extern "C" {
        /// The Rattle object's start, which `ld` would otherwise make the program's `main`.
        fn rattle_build_start(argc: i32, argv: *const *const c_char, envp: *const *const c_char) -> i32;
        fn _NSGetArgc() -> *mut i32;
        fn _NSGetArgv() -> *mut *const *const c_char;
        fn _NSGetEnviron() -> *mut *const *const c_char;
        fn signal(signal: i32, handler: usize) -> usize;
        fn __error() -> *mut i32;
        fn write(fd: i32, bytes: *const u8, count: usize) -> isize;
    }

    const SIGILL: i32 = 4;
    const SIGTRAP: i32 = 5;
    const SIG_DFL: usize = 0;

    enum State {
        Starting,
        Ready,
        Failed(i32),
    }

    static STATE: (Mutex<State>, Condvar) = (Mutex::new(State::Starting), Condvar::new());

    /// Rattle's `main` calls this, on Rattle's main stack, once the runtime is set up. It never returns:
    /// if it did, Rattle's `main` would return and the runtime would `exit` the process.
    #[unsafe(no_mangle)]
    pub extern "C" fn rattle_build_park() {
        let (state, changed) = &STATE;
        *state.lock().unwrap_or_else(|e| e.into_inner()) = State::Ready;
        changed.notify_all();
        loop {
            std::thread::park();
        }
    }

    /// Starts the Rattle runtime, once per process; later calls return at once.
    pub fn init() {
        static ONCE: Once = Once::new();
        ONCE.call_once(|| {
            report_traps();
            std::thread::Builder::new()
                .name("rattle-main".into())
                .stack_size(256 * 1024)
                .spawn(|| {
                    // Safety: libSystem's own argc, argv and environ, which the start copies.
                    let status = unsafe { rattle_build_start(*_NSGetArgc(), *_NSGetArgv(), *_NSGetEnviron()) };
                    let (state, changed) = &STATE;
                    *state.lock().unwrap_or_else(|e| e.into_inner()) = State::Failed(status);
                    changed.notify_all();
                })
                .expect("rattle-build: can't start the Rattle runtime's thread");
            let (state, changed) = &STATE;
            let mut now = state.lock().unwrap_or_else(|e| e.into_inner());
            loop {
                match *now {
                    State::Starting => now = changed.wait(now).unwrap_or_else(|e| e.into_inner()),
                    State::Ready => return,
                    State::Failed(status) => panic!(
                        "rattle-build: the Rattle runtime didn't start (its start returned {status}; see its message above)"
                    ),
                }
            }
        });
    }

    /// Rattle has no unwinding: a panic is `udf` (SIGILL) and a stack overflow `brk` (SIGTRAP). The
    /// process still ends by that signal, with its status; this only says so on standard error first.
    /// A handler that is already there is left alone.
    /// If the signal was sent by `kill`, the code that it interrupted goes on. So `report` puts `errno` back.
    fn report_traps() {
        for signal_number in [SIGILL, SIGTRAP] {
            // Safety: `report` only writes and resets the signal, which are async-signal-safe.
            let before = unsafe { signal(signal_number, report as extern "C" fn(i32) as usize) };
            if before != SIG_DFL {
                unsafe { signal(signal_number, before) };
            }
        }
    }

    extern "C" fn report(signal_number: i32) {
        let text: &[u8] = if signal_number == SIGILL {
            b"rattle-build: SIGILL: a Rattle function panicked (Rattle panics abort the process)\n"
        } else {
            b"rattle-build: SIGTRAP: a Rattle stack overflow, or a trap in other code\n"
        };
        unsafe {
            let errno = __error();
            let before = *errno;
            write(2, text.as_ptr(), text.len());
            // The faulting instruction runs again and ends the process by the default action.
            signal(signal_number, SIG_DFL);
            *errno = before;
        }
    }
}
