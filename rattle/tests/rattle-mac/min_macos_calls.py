# SPDX-License-Identifier: Apache-2.0
"""min_macos_calls.py [VERSION]: whether macOS VERSION (13.0) has each function that Rattle calls in libSystem.

The functions are the `extern "C"` names in library/ outside its Linux files, what the runtime's C half imports, and what
the proved routines of compiler/backend/arm64/darwin import.
Clang compares each with the SDK's headers. A function that no header declares is only listed: EXPLAINED says why it is
taken to be there. The symbols' real presence on an old system can't be shown on a newer one."""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

TREE = Path(__file__).resolve().parents[2]
C_HALF = [*sorted((TREE / "compiler/backend/runtime/darwin").glob("*.c")), *(TREE / "tools/rattle-mac/library" / f"{n}.c" for n in ("start", "panic", "pin", "catch"))]
HEADERS = """arpa/inet copyfile crt_externs dirent dlfcn errno execinfo fcntl grp libkern/OSAtomic libkern/OSCacheControl mach-o/dyld mach-o/getsect mach/mach
 mach/mach_time mach/mach_traps mach/mach_vm malloc/malloc netdb netinet/in netinet/tcp os/lock poll pthread pthread/qos pwd sched setjmp signal spawn stdio
 stdlib string sys/attr sys/clonefile sys/event sys/file sys/ioctl sys/mman sys/mount sys/random sys/resource sys/select
 sys/socket sys/stat sys/statvfs sys/sysctl sys/time sys/times sys/uio sys/un sys/utsname sys/wait sys/xattr termios time
 ucontext unistd util utime math ctype locale wchar""".split()
EXPLAINED = {
    "__chkstk_darwin": "clang's own calls to it, which it makes for macOS 10.15 and later",
    "__getdirentries64": "the call beneath readdir",
    "__memcpy_chk": "clang's own calls to it",
    "__stack_chk_fail": "clang's own calls to it",
    "__stack_chk_guard": "clang's own uses of it",
    "__ulock_wait2": "a private call that libc++ also uses, from macOS 11 by XNU's sources",
    "__ulock_wake": "a private call that libc++ also uses",
    "fdatasync": "a call that Apple's headers leave out",
}

# `_exit`, `sigaction`, `read`, `write` and `pread` do the work, and the other two read `errno`. lemmas/SayingWhole.antt has the list.
PROVED = {"_exit", "sigaction", "read", "write", "__error", "OSAtomicAdd32", "pread"}
# Those for threads and pages (LIBRARY in compiler/backend/runtime/src/macos_arm64/pushed.rt). The last two are declared for
# every version. XNU's published sources have both from macOS 11 to 14, where `mach_vm_map` calls the first itself.
PROVED |= {"munmap", "mmap", "mprotect", "__ulock_wait2", "__ulock_wake", "sched_yield", "pthread_create", "pthread_self",
           "pthread_detach", "pthread_exit", "_kernelrpc_mach_vm_map_trap", "task_self_trap"}


def names_in_library():
    found = set()
    for path in sorted((TREE / "library").rglob("*.rt")):
        parts = path.relative_to(TREE).parts
        if "tests" in parts or path.stem == "linux" or "linux" in parts:
            continue
        for block in re.finditer(r'^\s*(?:unsafe )?extern "C" \{(.*?)^\s*\}', path.read_text(), re.S | re.M):
            given = None
            for line in block[1].split("\n"):
                line = line.split("//")[0]
                link = re.search(r'link_name = "([^"]+)"', line)
                given = link[1] if link else given
                item = re.search(r"\b(?:fn|static(?: mut)?) (\w+)", line)
                if item:
                    found.add(given or item[1])
                    given = None
    return found


def main():
    version = sys.argv[1] if len(sys.argv) > 1 else "13.0"
    clang = ["clang", "-arch", "arm64", f"-mmacosx-version-min={version}"]
    bad = []
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        library = names_in_library()
        half, ours = set(), {"main"}
        for source in C_HALF:
            # The preprocessor's choices are those of the real build.
            built = subprocess.run([*clang, "-I", C_HALF[0].parent, "-O2", "-w", "-c", source, "-o", work / "half.o"])
            if built.returncode:
                raise SystemExit(f"{source.name} does not compile for macOS {version}")
            shown = subprocess.run(["nm", "-uj", work / "half.o"], capture_output=True, text=True, check=True).stdout
            defined = subprocess.run(["nm", "-gUj", work / "half.o"], capture_output=True, text=True, check=True).stdout
            ours |= {name[1:] for name in defined.split()}
            half |= {name[1:].split("$")[0] for name in shown.split() if name.startswith("_") and not name.startswith("_rattle_")}
        includes = []
        for header in HEADERS:
            (work / "h.c").write_text(f"#include <{header}.h>\n")
            if not subprocess.run([*clang, "-w", "-fsyntax-only", work / "h.c"], capture_output=True).returncode:
                includes.append(f"#include <{header}.h>")
        names = sorted((library | half | PROVED) - ours)
        test = work / "all.c"
        # Each name has a line of its own, which clang's messages give. No -w: it would hide the errors too.
        test.write_text("\n".join(includes + [f"const void *it{i}(void) {{ return (const void *)&{n}; }}" for i, n in enumerate(names)]))
        said = subprocess.run([*clang, "-Werror=unguarded-availability", "-Werror=unguarded-availability-new",
                               "-ferror-limit=0", "-fsyntax-only", test], capture_output=True, text=True).stderr
        undeclared = []
        for line, message in re.findall(r"all\.c:(\d+):\d+: error: (.*)", said):
            name = names[int(line) - 1 - len(includes)]
            new = re.search(r"is only available on .*? or newer", message)
            if new:
                bad.append(f"{name} {new[0]}")
            elif "undeclared identifier" in message:
                undeclared.append(name)
            else:
                raise SystemExit(f"{name}: {message}")
        known = len(names) - len(undeclared) - len(bad)
    print(f"{len(library)} functions in library/, {len(half)} in the C half and {len(PROVED)} in the proved routines: macOS {version} has {known} by the SDK's headers")
    for name in undeclared:
        print(f"no header has {name}, so this is not shown: " + EXPLAINED.get(name, "not explained"))
        if name not in EXPLAINED:
            bad.append(f"{name}: no header declares it, and nothing here says why it is there")
    for line in bad:
        print("error:", line)
    sys.exit(bool(bad))


main()
