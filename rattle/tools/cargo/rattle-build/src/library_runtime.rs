/// How a Rust program starts a library of `library.sh`: by its `rattle_library_init`, as a C program does, which also
/// starts the other Rattle libraries of the process. Every safe wrapper calls [`init`] first.
#[allow(dead_code, clippy::all)]
pub mod rattle_runtime {
    use std::sync::Once;

    unsafe extern "C" {
        fn rattle_library_init() -> i32;
        fn signal(signal: i32, handler: usize) -> usize;
        fn __error() -> *mut i32;
        fn write(fd: i32, bytes: *const u8, count: usize) -> isize;
    }

    const SIGILL: i32 = 4;
    const SIGTRAP: i32 = 5;
    const SIG_DFL: usize = 0;

    /// Starts the Rattle runtime, once per process; later calls return at once.
    pub fn init() {
        static ONCE: Once = Once::new();
        ONCE.call_once(|| {
            report_traps();
            // Safety: any thread may call it, any number of times.
            let status = unsafe { rattle_library_init() };
            if status != 0 {
                panic!("rattle-build: a Rattle runtime didn't start (error {status}; see its message above)");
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
