# How the allocator hands memory from one thread to another

**Read, not proved.** This is the list for the next step: for each handover below, a proof that the word beside it orders what the first thread did with
the memory before what the second does. It's from reading `library/heap/src` at this branch's commit. Threads of the program and other parts of the runtime
aren't in it.

## To prove first: a page's `owner`

**A thread must never read its own id as the `owner` of a page that it has given up.** `free` (`local.rt`) compares the two to choose between freeing at home and
`free_remote`. If it went wrong, two threads would change the page's plain lists at once, so this is a possible fault and not only a gap in the proof.

From reading the source, we have found no run where it goes wrong. No thread is given an id that another has had (`shared::new_id`), and only `enter` writes a
heap's id into a page, on the heap's own thread. The one that gives up the page stores `NO_OWNER` itself (`give_up` in `abandoned.rt`), and a thread doesn't load a value older
than its own last store to the same word. That is `not_missed` in `Graph`, and needs no barrier. What a proof has to add:
- that each way out of a heap goes through `give_up`, or ends the heap so that its id is never compared again
- that the word is still the same one: a page whose memory went back to the system and came again has a new `owner`, and no block of the old one is still live

The words on ARM64: `swap` is SWPAL, `compare_exchange` is CASAL with `DMB ISHLD` where it fails, `fetch_add` is LDADDAL, `atomic_store` is STLR and
`atomic_load` is LDAR.

| What is handed over | Where | The giver's word | The taker's word |
|---|---|---|---|
| A heap's own pages, kept for the next heap (`spare_heap`) | `mapping.rt`: `unmap`, `map` | `swap` | `swap` |
| The segment that is always kept (`spare_segment`) | `vacant.rt`: `give_up`, `take_from_host` | `swap` | `swap` |
| The list of spare segments, all its fields | `vacant.rt`: `unlock`, `try_lock` on `in_use` | `swap` | `swap` that finds null |
| Segments of ended heaps (`WAITING`) | `slots.rt` and `stack.rt`: `push`, `take`, `next` | `swap` of the top, then `atomic_store` of `next` | `swap` of the top, `atomic_load` of `next` until it isn't `PENDING` |
| A block freed by a thread that doesn't own its page | `page/remote.rt`: `free_remote`, `collect` | `swap` of `thread_free`, then `atomic_store` of the link | `swap` of `thread_free`, `atomic_load` of the link |
| The same, for a page without a heap | `page/remote.rt`: `free_counted` | `compare_exchange` of `thread_free` (the link before it is a plain store) | `swap` of `thread_free` |
| The same, for a full page | `page/remote.rt`: `free_remote`, `unmark_full` | `swap` of `thread_free` and of `delayed_top`, then `atomic_store` of the link and of `delayed` | `swap`, then `atomic_load` of `delayed` until it isn't `PENDING` |
| A page that a heap gives up or gets, by its count | `page/remote.rt`: `count_out`, `count_in` | `fetch_add` on `thread_free` | `fetch_add` on `thread_free` |
| A page lent from a segment without a heap (`back`) | `segment/lending.rt`: `hand_back`, `take_back` | `atomic_store` | `swap` |
| A freed block with pages of its own (`KEPT`) | `alloc/kept.rt`: `replace` | `swap` | `swap` |
| Pages given back to the system | `unmap_pages`, `map_pages` | the kernel's table | the kernel's table (`Mapped.antt`) |

An `atomic_load` that finds nothing to take (`take` in `stack.rt`, `is_empty` in `slots.rt`, `collect`, `is_back`) hands over nothing. What it finds is
taken by the `swap` that follows.

## Shared words that hand over no memory

- **`shared.next_id`** (`compare_exchange`). It is only a number, never an address, and it only grows. What has to hold is that no two threads get the same
  one, and that is the update being one step, in no need of any order. The id is written into a page's `owner` and compared there.
- **`owner` of a page** (`atomic_store`, `atomic_load`). A thread that frees a block compares it with its own id, to choose between freeing at home and
  `free_remote`. Only the thread with an id writes that id, so finding one's own is one's own doing. Any other answer leads to `thread_free`, which orders by
  itself. What is left to prove is at the top.
- **`hints.rt`** (`MARKS`, `IS_MARKED`, `TURN`, `START`, `FILLED`; `Relaxed`). They are bits, counts and indexes into fixed tables, and every index is taken
  modulo the table's size or has a bound in its contract. They say which stack to look at first. The segment itself is then taken from that stack, by the
  `swap` in the table above. A wrong mark costs a visit or hides room.
- **`alloc/lent.rt`** (`FIRST`, `SECOND`, `LAST_SIZE`; `Relaxed`). `FIRST` and `SECOND` hold a block's address, but nothing goes from the number to the block:
  it is only compared. `LAST_SIZE` says how large a block to look for, and is at most 16 MiB. The block comes from `KEPT`, by `swap`, and its size is
  read from its own header.

`Relaxed` promises the program no order. The library says that each read acquires and each write releases all the same, so our words for them are the ones
above. Nothing in this list relies on that.
