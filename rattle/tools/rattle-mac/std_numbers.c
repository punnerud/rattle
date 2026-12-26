// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0
//
// The numbers that library/std/macos/specs takes from macOS, each held against the SDK's headers:
//     cc -fsyntax-only std_numbers.c
// An SDK that differs stops the compiler at the line, which names the spec's file.
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stddef.h>
#include <sys/attr.h>
#include <sys/event.h>
#include <sys/stat.h>
#include <time.h>

#define SPEC(file, expression, number) _Static_assert((expression) == (number), file ": " #expression)

SPEC("System/Fs/Paths, Clauses, System/Files", (unsigned)AT_FDCWD, 0xfffffffeu);
SPEC("System/Fs/Clauses, Control", O_CLOEXEC | O_NOCTTY, 0x1020000);
SPEC("System/Fs/Clauses", O_CLOEXEC | O_NOCTTY | O_WRONLY | O_CREAT | O_TRUNC, 0x1020601);
SPEC("System/Fs/Control", O_CREAT, 0x200);
SPEC("System/Fs/Paths", AT_REMOVEDIR, 0x80);
SPEC("System/Fs/Control", F_FULLFSYNC, 51);
SPEC("System/Fs/Control", EOVERFLOW, 84);
SPEC("System/Signals", EINTR, 4);
SPEC("System/Fs/Control", CLOCK_UPTIME_RAW, 8);
SPEC("System/Fs/Status", offsetof(struct stat, st_dev), 0);
SPEC("System/Fs/Status", sizeof(((struct stat *)0)->st_dev), 4);
SPEC("System/Fs/Status", offsetof(struct stat, st_mode), 4);
SPEC("System/Fs/Status", sizeof(((struct stat *)0)->st_mode), 2);
SPEC("System/Fs/Status", offsetof(struct stat, st_mtimespec), 48);
SPEC("System/Fs/Status", offsetof(struct stat, st_ctimespec), 64);
SPEC("System/Fs/Status", offsetof(struct stat, st_size), 96);
SPEC("System/Fs/Status", sizeof(struct stat), 144);
SPEC("System/Fs/Control", ATTR_BIT_MAP_COUNT, 5);
SPEC("System/Fs/Control", ATTR_CMN_RETURNED_ATTRS | ATTR_CMN_FILEID | ATTR_CMN_NAME | ATTR_CMN_OBJTYPE, 0x82000009u);
SPEC("System/Signals", SIGUSR1, 30);
SPEC("System/Signals", SIGUSR2, 31);
SPEC("System/Signals", SIGHUP + 16 * SIGINT + 256 * SIGQUIT, 1 + 16 * 2 + 256 * 3);
SPEC("System/Signals", SIGTERM, 15);
SPEC("System/Signals", SIGWINCH, 28);
SPEC("System/Signals", SIG_BLOCK, 1);
SPEC("System/Signals", sizeof(sigset_t), 4);
SPEC("System/Signals", sizeof(struct kevent), 32);
SPEC("System/Signals", EVFILT_SIGNAL, -6);
SPEC("System/Signals", EV_ADD, 1);
