# macOS's calls

The table of the functions of macOS's library that a program may call (`src/Calls.antt`), and what each call means for
MIR (`src/SystemCalls.antt`). Both are trusted. Taken from roscopeco/rattle eaa7067 and changed.

**The compiler doesn't use this table yet.** Nothing that it builds, and no theorem about it, reads these crates.

**`recvmsg` has a meaning and no signature.** macOS writes all 48 bytes of the message's header back, where Linux
writes only the fields that it changed, and the signature that Linux's `recvmsg` has says that the others stay. So
`host` describes no `recvmsg`, and no contract can call it yet. `sendmsg` keeps its signature.

**`kevent` has a meaning and no signature** either. Its meaning is undefined when the event list overlaps what the call
sends. That is a limit of ours: kevent(2) lets a program pass one array as both lists. No signature can say yet that two
buffers are apart, so `host` describes no `kevent`. `kevent_change`, which fills nothing, keeps its signature.

`tests/headers.py` holds the table against Apple's headers. `tests/rowtest.py` calls each function on this Mac and holds
what it writes against its row, and `tests/mutate.py` shows that it refuses wrong rows. They prove nothing: one set of
arguments for each row, on one version of macOS.
