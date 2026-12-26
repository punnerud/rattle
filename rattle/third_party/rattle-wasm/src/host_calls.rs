// Added for Rattle MPE.

/// Whether host/host.mjs gives a system call of this name. A program that makes another one is refused
/// when the module is built. Keep the two lists the same.
pub fn is_provided(name: &str) -> bool {
    matches!(
        name,
        "write" | "report" | "read" | "readv" | "writev" | "preadv" | "pwritev" | "open" | "clock_gettime"
        | "poll" | "ppoll" | "getrandom" | "exit_group" | "exit" | "ioctl_tiocgwinsz" | "ioctl_tcgets"
        | "ioctl_fionread" | "ioctl_fionbio" | "fcntl_getfl" | "sched_yield" | "sched_getaffinity" | "getpid"
        | "gettid" | "openat" | "getdents64" | "chdir" | "fchdir" | "getcwd" | "close" | "lseek" | "pread64"
        | "pwrite64" | "ftruncate" | "fsync" | "fdatasync" | "fstat" | "readlink" | "readlinkat"
        | "newfstatat" | "statx" | "mkdir" | "mkdirat" | "unlink" | "unlinkat" | "rename" | "renameat"
        | "renameat2" | "dup" | "dup2" | "dup3" | "fcntl_dupfd" | "fcntl_dupfd_cloexec" | "fcntl_getfd"
        | "fcntl_setfd" | "close_range_cloexec" | "pipe" | "pipe2" | "tee" | "splice" | "select" | "pselect6"
        | "gettimeofday" | "nanosleep" | "clock_nanosleep"
    )
}
