#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""wrong.py: changes that have to be refused, and where; and the alarms in Alarm.antt.

    RATTLE=... ANTT=... wrong.py OUT [NAME...]     (or `alarms`)

OUT is where ../../check.sh has passed. The changes are made in its tree, and taken back. Each line ends with the
first error, and the whole text is in OUT/said, for a reader to see that the change was refused for what it says. A refusal
shows nothing if a lemma only spells the old word, or a type or a name no longer fits."""
import os, re, sys
sys.dont_write_bytecode = True
crate = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, os.path.dirname(crate))
names = sys.argv[2:]; del sys.argv[2:]  # prove.py takes no names
import prove
S, D, M = "specs/System.antt", "specs/Dyld.antt", "specs/MachO.antt"
W, LC, LF = "image/specs/Writing.antt", "lemmas/Commands.antt", "lemmas/Fixups.antt"
LP, LO, LL = "lemmas/Parsing.antt", "lemmas/Loading.antt", "lemmas/Linked.antt"
LT = "lemmas/Start.antt"
LM, LG, LB = "lemmas/Entering.antt", "lemmas/Calling.antt", "lemmas/Binding.antt"
LS, LE = "lemmas/System.antt", "lemmas/Example.antt"
LA, LI, LW, LX = "lemmas/Starts.antt", "lemmas/Slots.antt", "lemmas/Witness.antt", "lemmas/Words.antt"
LH, LQ, LV, LR = "lemmas/Whole.antt", "lemmas/Sum.antt", "lemmas/SumCode.antt", "lemmas/Arriving.antt"
LJ = "lemmas/Listed.antt"
LO1, LO2, LC1 = "lemmas/Opening.antt", "lemmas/Opened.antt", "lemmas/Correct.antt"
LU, LK, LT1, LT2 = "lemmas/Quiet.antt", "lemmas/Checked.antt", "lemmas/Table.antt", "lemmas/TableWhole.antt"
LT3, LB2, LL2, LS2 = "lemmas/Transferring.antt", "lemmas/Library.antt", "lemmas/Leaving.antt", "lemmas/Served.antt"
LV2, LG2 = "lemmas/Serving.antt", "lemmas/Routed.antt"
LN, SC, LF2, TD = "specs/LastError.antt", "specs/Chip.antt", "lemmas/Failing.antt", "specs/Told.antt"
LT4 = "lemmas/Tabled.antt"
LZ1, LZ2, LZ3 = "lemmas/Hearing.antt", "lemmas/HearingWhole.antt", "lemmas/Reading.antt"
LY1, LY2, LY3 = "lemmas/Saying.antt", "lemmas/SayingCode.antt", "lemmas/SayingWhole.antt"
CO, CB = "lemmas/CallingOut.antt", "lemmas/CallingBack.antt"
CW, CE = "lemmas/CallingWhole.antt", "lemmas/CallingExample.antt"
CA, AK, AC, AW = "specs/Called.antt", "lemmas/Asking.antt", "lemmas/AdapterCode.antt", "lemmas/AskingWhole.antt"
AP = "lemmas/AskingProgram.antt"
EN, CC = "lemmas/Entered.antt", "lemmas/CalledFromC.antt"
IM = "image/specs/Image.antt"  # `image/` is macho/image, whose specs are proved again first.

# file changed (or two, where a lemma repeats the word), old text, new text, a declaration that has to be refused.
# Several texts change together if both are tuples. Each is then in at least one of the files.
wrong = {
    "a trap that is a NOP": (S, "break_word = 0xD4200020", "break_word = 0xD503201F", "traps"),
    "the wrong trap panics": (S, "HasWord image registers.pc 0\n", "HasWord image registers.pc break_word\n", "is_darwin"),
    "a kernel that ignores the fourth byte": (LS, "\n    && byte_is image address word 3", "", "one_word"),
    "a call that asks for anything": (f"{S} lemmas/System.antt lemmas/Transferring.antt lemmas/Begun.antt lemmas/Leaving.antt lemmas/Correct.antt lemmas/Witness.antt",
        ("→ service_for image call (argument registers) ≡ some service\n      → kernel.service_at",
         "is_served registers call is ∙ asks;",
         "(rw there.has_sp (has_room.of_call call)) due in",
         "(ap (λ n. some (ends_process (exited n)))\n                                (omega only (same_status, has_status))),",
         "(rw there.has_sp (has_room.of_call exits))\n                          (ap (λ word. some (ends_process (exited (Exit.code_of word))))\n                            (read_of 0 there refl)),",
         "knows.at can served))",
         "(rw (same_sp, same_there) has_room)\n                    (ap (λ n. some (ends_process (exited n)))\n                      (omega only (same_status, ended.has_status)))))"),
        ("→ kernel.service_at",
         "is_served registers call is ∙ refl;",
         "(rw there.has_sp (has_room.of_call call)) in",
         ",",
         "(rw there.has_sp (has_room.of_call exits)),",
         "knows.at can))",
         "(rw (same_sp, same_there) has_room)))"), "is_darwin"),
    "a return that keeps PC": (S, "after.pc ≡ before.x 30 % 2 ^ 64", "after.pc ≡ before.pc", "gets_pages"),
    "arguments of mmap in another order": (S, "(x 2) (x 3) (x 4) (x 5)", "(x 3) (x 2) (x 4) (x 5)", "asks_for_pages"),
    "an action that is read elsewhere": (S, "Sigaction.asks image.bytes (x 0) (x 1)", "Sigaction.asks image.bytes (x 0) (x 1 + 4)", "asks_to_ignore"),
    "a sigaction that never fails": (S, "Gives (sets_up _) _ word = Sigaction.Gives word", "Gives (sets_up _) _ word = int word ≡ 0", "has_answer"),
    "two calls with one name": (S, "115, 95, 97, 108, 108 ]", "115, 95, 97, 110, 121 ]", "found_call",
        "`found_call` says which call a name finds, and with one name for two it finds another"),
    "libSystem in the program's code": (LE, "example_address name = 2 ^ 46 + 2 ^ 40 +", "example_address name = 2 ^ 32 + 2 ^ 14 - 4 * 6632 +", "calls_are_outside"),
    "pages that aren't whole": (LE, "2 ^ 42", "2 ^ 42 + 4096", "gets_pages"),
    "SP not at 16": (LE, "2 ^ 46 + 2 ^ 45 + 2 ^ 20;", "2 ^ 46 + 2 ^ 45 + 2 ^ 20 + 8;", "asks_for_pages"),
    "no room for libSystem": (S, "library_room = 2 ^ 16", "library_room = 2 ^ 21", "asks_for_pages"),
    "one command too few": (W, "0, 2, 15, 776", "0, 2, 14, 776", "parses"),
    "a name one byte off": (f"{W} lemmas/Fixups.antt", "512 * at)", "512 * (at + 1))", "finds_import"),
    "a pointer that skips one": (W, "2 ^ 63 + 2 ^ 52 + index", "2 ^ 63 + 2 ^ 53 + index", "one"),
    "a table that isn't read-only later": (W, " 0x10\n", " 0\n", "finds_segments"),
    "code that may be written": ("image/specs/Writing.antt specs/Writing.antt", "(plan.variables - plan.text) 5 0", "(plan.variables - plan.text) 7 0", "are_all_in_order"),
    "a stack size out of nowhere": ("specs/Writing.antt", "stack = stack_asked;", "stack = 0;", "parses"),
    "a body that starts at 0": (W, "HasAt file page body", "HasAt file 0 body", "is_written"),
    "a pointer in the first page": (D, "let at = start + place_of it in", "let at = place_of it in", "unchanged"),
    "ones after the file's bytes": (D, "(file.byte (s.offset + index)) 0", "(file.byte (s.offset + index)) 1", "byte_of"),
    "alignment past a page": (IM, "layout.sizes.align ≤ page", "layout.sizes.align ≤ 32768", "holds_body"),
    "an entry point elsewhere": (IM, "plan.entry ≡ start\n", "plan.entry ≡ start_of sizes Text\n", "starts_at_start"),
    "start code that counts from a word too early": (LX, "0x100000B0", "0x10000090", "by_words"),  # inside `start_runs`
    "start code that stores the wrong register": (LX + " " + LT, "0xF8000211", "0xF8000210", "stores_start"),
    "start code with half the tables": (LX, "all_tables = 0xD2A20011", "all_tables = 0xD2A10011", "takes_all"),
    "start code that skips a word of the settings": (LX + " " + LT, "0xF8008211", "0xF8010211", "stores_size"),
    "settings a little too far below": (LT, "start + 44 < settings", "start < settings", "lands"),
    "libSystem's room larger than the stack": (D, "process.stack.start + 2 ^ 16 + kept_below_sp ≤", "process.stack.start + 2 ^ 24 + kept_below_sp ≤", "is_loaded"),
    "a relocation of the wrong word": (LM, "offset = 16; field", "offset = 12; field", "filled_in",
        "`filled_in` says what the start's words are once filled, and the changed table fills another word"),
    "a stack without its return address": (LX, "0xF8000090", "0xF800008F", "calls"),
    "a return address a word early": (LX, "0x100000F0", "0x100000D0", "calls"),
    "_exit kept where main may write": (LX, "0xF840020D", "0xF840020B", "reads_leave"),
    "a stack limit a page higher": (LX, "0xD2820211", "0xD2840211", "sets_stack"),
    "a start that writes SP after main": (f"{LX} {LM}", ("0xD503201F,  -- NOP", "step {i = hint} at"),
                                          ("0x9100019F,  -- NOP", "step {i = add_stack 31 12 0} at"), "leaves"),
    "a jump to X12": (LX, "0xD61F01A0,", "0xD61F0180,", "leaves"),
    "a stack that isn't at 16": (LG, "top = room + 61432", "top = room + 61440", "is_entry"),
    "a status in X1": (LG, "now.registers.x 0 % 256", "now.registers.x 1 % 256", "has_ended"),
    "main given another way back": (LG, "is_back : now.registers.pc ≡ back", "is_back : now.registers.pc ≡ back + 4", "has_ended"),
    "a status with more than its byte": (LG, "now.registers.x 0 % 256 ≡ code", "now.registers.x 0 % 65536 ≡ code", "has_ended"),
    "the import after": (LB, "≡ process.address_of (get_or plan.imports k default)", "≡ process.address_of (get_or plan.imports (suc k) default)", "is_bound"),
    # The whole program.
    "tables twice as large": (LA, "can.tables ≡ 2 ^ 28", "can.tables ≡ 2 ^ 29", "goes_on"),
    "an entry point after the first word": (LA, "now.registers.pc ≡ entry\n", "now.registers.pc ≡ entry + 4\n", "begins"),
    "main at another symbol": (LA, "main_at = address_in image main_symbol", "main_at = address_in image room_symbol", "has_distances"),
    "a stack that isn't in the room": (f"{LX} {LM} {LA} {LG}", ("0xD29DFF11", "61432"), ("0xD29E0011", "61440"), "is_entry"),
    "leaving from main's first word": (LA, "now.registers.pc ≡ back\n", "now.registers.pc ≡ main_at\n", "ends_at_exit"),
    "a function that isn't there": (LW, "(program it).functions 0 ≡", "(program it).functions 1 ≡", "is_whole_program"),
    "thread locals somewhere else": (LW, "first_local = room_there + 61440", "first_local = room_there + 61448", "runs_main"),
    "a stack of another size": (LW, "stack = range room_there 61440", "stack = range room_there 61456", "runs_main"),
    "another status": (LW, "≡ some (ends_process (exited code)))", "≡ some (ends_process (exited (code + 1))))", "runs_main"),
    "an address after _exit's": (LW, "leave = process.address_of (symbol_of exits)", "leave = process.address_of (symbol_of exits) + 4", "has_leave"),
    "libSystem without its room": (S, "library_room = 2 ^ 16", "library_room = 2 ^ 23", "runs_main"),
    "a return with another value": (LW, "is_answer : exit.result ≡ int u8 (pos code)", "is_answer : exit.result ≡ int u8 (pos (code + 1))", "has_an_end",
        "the changed text is the claim of what the program ends with"),
    "the rights of another item": (LW, "may_set 1 room_item", "may_set 0 room_item", "is_whole_program"),
    "less room for the tables": (LW, "tables = space;", "tables = 4095;", "can_start"),
    "settings from another slot": (LW, "settings = definition_in it.code it.fits space settings_slot;", "settings = definition_in it.code it.fits space 262;", "can_start"),
    "a name that isn't one": (LW, "95, 95, 101", "0, 95, 101", "a_file"),
    "a slide of half a page": (LH, "a_process it 0 refl", "a_process it 8192 refl", "exists"),
    "room for Linux's smaller pages only": ("lemmas/Placing.antt", "footprint_in_pages 16384", "footprint_in_pages 4096", "sizes_there"),
    "a branch that isn't at a word": (LI, "offset = 0; field = Branch26; target = Symbol.Function 0", "offset = 2; field = Branch26; target = Symbol.Function 0", "branching_fits"),
    "a branch past the tables": (LI, "field = Branch26; target = Runtime Overflow", "field = Branch26; target = Runtime Settings", "has_targets"),
    "a branch that may go anywhere": (LI, ("is_call r.field && is_code_here r.target", "(is_call r.field && (is_code_here r.target ||"),
        ("is_call r.field && has_slot r.target", "(is_call r.field && (has_slot r.target ||"), "each_arrives_there"),
    "a branch with a shorter reach": (LI, "is_call Branch26 = true", "is_call Cond19 = true", "is_a_branch"),
    "tables that a branch reaches across": ("lemmas/Sample.antt", "(is_layout_there all is_complete.can_lay_out fits_pages.fits are_plain) refl", "refl", "sample"),
    "a proof left out": (LW, "has_function = refl;", "has_function = ?left_out;", "is_whole_program",
        "the row is about a hole, and the hole is what is refused"),
    "a table past the last": (LI, "ltb index 256", "ltb index 257", "may_use_slot"),
    "two items with one symbol": (LI, "start_item = unnamed (Runtime Start)", "start_item = unnamed (Runtime Settings)", "are_distinct"),
    "a program without a room": (LI, "∷ item_of first\n            ∷ callee_item", "∷ callee_item", "number_of_items"),
    # The loop that fills in the pointers of constants.
    "a list read in steps of 16": (LX, "0xF840852C", "0xF841052C", "reads_target"),
    "a pointer written over the list": (LX, "0xF800016C", "0xF800012C", "adds"),
    "a pointer without the load address": (LX, "0x8B10018C", "0x8B11018C", "adds"),
    "a loop back to a word too early": (LX, "0xB5FFFF51", "0xB5FFFF71", "turns"),
    "a loop that enters before its test": (LX, "0x14000006", "0x14000001", "fills_in"),
    "a list that starts at its end": (LM, "offset = 16; field = NearWord; target = Marker PointersStart", "offset = 16; field = NearWord; target = Marker PointersEnd", "filled_in",
        "as above: the changed table fills in another address"),
    "a list without its last entry": (LJ, "i < length list_bytes → readable", "i + 24 < length list_bytes → readable", "is_listed"),
    "thread locals of four pages": ("lemmas/Image.antt", "(layout.sizes.thread_locals ≤ 4096)", "(layout.sizes.thread_locals ≤ 16384)", "by_kind"),
    "a constant that points elsewhere": (LW, "≡ address_in the_image callee_symbol", "≡ address_in the_image main_symbol", "is_whole_program"),
    # The program whose contract states its status.
    "a contract that says 54": (LH, "IsCorrect the_sum 0 (gives 55)", "IsCorrect the_sum 0 (gives 54)", "sum_is_correct"),
    "a process that ends with 56": (LH, "→ EndsWith SumCode.compiled 55", "→ EndsWith SumCode.compiled 56", "sum_ends_with_55"),
    "a status after MIR's": (LH, "≡ some (ends_process (exited code)))", "≡ some (ends_process (exited 56)))", "ends_with"),
    "a loop from 9": (LQ, "(constant (int u8) 10)", "(constant (int u8) 9)", "computes"),
    "a loop that is cut short": (LQ, "value 200 (main_call 0) []", "value 100 (main_call 0) []", "computes"),
    "a call of a function that isn't there": (LV, "has_callee = true", "has_callee = false", "is_of_the_sum"),
    "a way out into the loop": (LV, "out_label = 1", "out_label = 0", "is_compiled"),
    "a called function under another number": (LI, "callee_symbol = Symbol.Function 1", "callee_symbol = Symbol.Function 2", "its_target_has_slot"),
    "an end after no moves": (LR, "(comes_home whole (n + start.steps) n", "(comes_home whole 0 n", "arrives_home"),
}
# Any program that asks the system for nothing: its start code, the check and the third program.
wrong |= {
    "a sigaction whose answer isn't looked at": (f"{LX} lemmas/Opening.antt", "0x34000040", "0x34000041", "goes_to_main"),
    "a sigaction that failed taken for one that worked": (f"{LX} lemmas/Opening.antt", "0x34000040", "0x35000040", "goes_to_main"),
    "another signal": (LX, "0xD28001A0", "0xD28001C0", "asks"),
    "an action a word too early": (LX, "0x10000401", "0x100003E1", "asks"),
    "an action that doesn't ignore": (LX, "size ∷ 1 ∷ 0", "size ∷ 0 ∷ 0", "ignores"),
    "a test of the stack the wrong way round": (f"{LX} {LO1}", ("0xCB140091", "sum sub 17 4 20", "(floor + (2 ^ 64 - table))"),
        ("0xCB040291", "sum sub 17 20 4", "(table + (2 ^ 64 - floor))"), "compares"),
    "a stack that libSystem's room is part of": (LX, "0xD2A00031", "0xD2800031", "compares"),
    "a limit without its reserve": (LX, "0x8B1101EF", "0x8B1001EF", "gives"),
    "a stack of more than macOS promises": (LC1, "(size ≤ 2 ^ 23)", "(size ≤ 2 ^ 24)", "stack_is_given"),
    "an overflow that a word of zeros stands for": (LC1, "(Runtime Overflow) break_word", "(Runtime Overflow) 0", "stubs"),
    "a check that lets a system call pass": (LU, "calls = λ _. false", "calls = λ _. true", "panics_is_refused"),
    "a check of the first function only": (LU, "asks_only allows f.body && keeps_to allows rest", "asks_only allows f.body", "each_keeps_to"),
    "a table with another entry": (LT1, "(entry 21)", "(entry 22)", "starts"),
    "a status of 41": (LT1, "sum = 42", "sum = 41", "reads"),
    "a list without the called function": (LT4, "functions = [ case.main, add_checked ]", "functions = [ case.main ]", "are_all",
        "`are_all` says that the list has every function that is found, and at index 1 it now asks for ⊥"),
    # No word writes SP.
    # The program that writes and exits.
    "a read past the static": (f"{LZ1} lemmas/Hearing.antt", ("copy 0, constant Ty.usize 3", "(pos 3)"), ("copy 0, constant Ty.usize 4", "(pos 4)"), "speaks"),
    "a read into what may not be written": (LZ1, "holding = memory_with true", "holding = memory_with false", "stores_it"),
    "a program that reads, said not to": (LZ2, "record { reads = true;", "record { reads = false;", "the_case"),
    "write's import where read's should be": (LC1, "∷ symbol_for_call reads_file\n", "∷ symbol_for_call writes_file\n", "the_case"),
    "an access that the thread hasn't seen": (LZ3, "history.accesses → history.views 0 n ≡ true", "history.accesses → n ≡ n", "records"),
    "a write past the static": (f"{LY1} lemmas/Saying.antt", ("copy 0, constant Ty.usize 3", "(pos 3)"), ("copy 0, constant Ty.usize 4", "(pos 4)"), "speaks"),
    "a write whose bytes are others": (LY1, "[ [ 7, 14, 21 ] ]", "[ [ 7, 14, 22 ] ]", "speaks"),
    "a program that doesn't exit": (LY1, '(Mir.system_call "exit_group")', '(Mir.system_call "close")', "exits"),
    "a program that says that it doesn't write": (LY3, "writes = true", "writes = false", "the_case"),
    "a file that doesn't import write": (LC1, "∷ symbol_for_call writes_file\n", "∷ symbol_for_call reads_file\n", "the_case"),
}
# The writer itself. `image/src/` has to be refused at a goal of the function that is changed.
C, P, I = "image/src/commands.rt", "image/src/plan.rt", "image/src/lib.rt"
wrong |= {
    "a segment a byte too long": (C, "BASE + text, variables - text, text,", "BASE + text, variables - text + 1, text,", "commands-header"),
    "a segment a byte too late": (C, "BASE + variables, end - variables, variables,", "BASE + variables + 1, end - variables, variables,", "commands-header"),
    "a file's part a byte too short": (C, "zeros - variables, READ_WRITE, 0", "zeros - variables - 1, READ_WRITE, 0", "commands-header"),
    "code that the writer lets change": (C, "variables - text, READ_RUN, 0", "variables - text, 7, 0", "commands-header"),
    "a pointer a byte off": (C, "65536 * POINTER_FORMAT, low(end)", "65536 * POINTER_FORMAT, low(end + 1)", "commands-links"),
    "a pointer to the next name": (C, "BIND + next + index as u64", "BIND + next + index as u64 + 1", "commands-put_table"),
    "a name's place a byte off": (C, "NAME_UNIT * names.len() as u32", "NAME_UNIT * (names.len() as u32 + 1)", "commands-links"),
    "an entry point a byte off": (C, "low(plan.entry), high", "low(plan.entry + 1), high", "commands-header"),
    "an entry point at another symbol": (I, "Symbol::Runtime(Runtime::Start)", "Symbol::Runtime(Runtime::Overflow)", "write"),
    "a table a byte too early": (P, "zeros,\n", "zeros: zeros - 1,\n", "plan-"),
    "a body a byte too late": (I, "file.resize(PAGE, 0)", "file.resize(PAGE + 1, 0)", "write"),
    "a callee that changes X27": (S, "leb 19 number && ltb number 30", "leb 19 number && ltb number 27", "asks_it"),
    "a callee that changes SP": (S, "keeps_stack : after.sp ≡ before.sp", "keeps_stack : after.sp ≡ after.sp", "asks_it"),
    "a failure that gives 0": (S, "moves_bytes (negsuc _) word = word ≡ failed_long", "moves_bytes (negsuc _) word = word ≡ 0", "stands_for"),
    # The number of a failure.
    "macOS's number told as it is": (LN, "told_with numbers (negsuc n) = minus (numbers (suc n))", "told_with numbers (negsuc n) = negsuc n", "fails_with"),
    "a routine that skips the table": (LF2, "0x38606A00,  -- LDRB W0, [X16, X0]", "0xAA0003E0,  -- MOV X0, X0", "finds"),
    "a table with 11 for macOS's 11": (LG2, "0x230A0908", "0x0B0A0908", "table_is_there"),
    "a table that has no unknown error": (LN, "unknown_error = 5", "unknown_error = 6", "table_is_there"),
    "an errno that is read after another call": (LG2, ("0x9400001B", "{imm26 = 27}"), ("0x94000014", "{imm26 = 20}"), "has_body"),
    "a `__error` that may change errno": (SC, "  pub number : after.x error_number ≡ before.x error_number\n", "  pub number : after.x error_number ≡ after.x error_number\n", "goes_on_at"),
    "an answer that says nothing of errno": (S, "tells (negsuc n) number = (number ≡ suc n) × (number < 2 ^ 31)", "tells (negsuc n) number = (number ≡ number) × (number < 2 ^ 31)", "fails_with"),
    "a quiet call in the program's code": (SC, "      ⊎ (IsPlain rights\n          × (image.bytes cpu.registers.pc ≡ none)", "      ⊎ (IsPlain rights\n          × (image.bytes cpu.registers.pc ≡ image.bytes cpu.registers.pc)", "is_darwin"),
    "`__error` at the address of `OSAtomicAdd32`": (S, "≡ place_of quiet b → a ≡ b", "≡ place_of quiet b → a ≡ a", "finds_place"),
    "`write`'s import for `__error`": (LC1, "has_import 4 32", "has_import 3 24", "imports"),
    # A read with no room.
    "one that asks for `read`, which takes a datagram": (LG2, "loads_empty = 0xF8490210", "loads_empty = 0xF8410210", "has_read"),
    "one that goes on as any other": (LT3, "empty_word = 0xB4000BE2", "empty_word = 0xD503201F", "runs_read"),
    "one that hides a bad file number": (LN, "eqb number 6 ||", "eqb number 9 ||", "tables_are_there"),
    "one at an offset that the caller left": (LT3, ("move 19 4, move 3 2", "1 3 2 a omega"), ("move 19 4, move 3 4", "1 3 4 a omega"), "from_empty_front"),
    "one that loses X3": (LT3, "(base + 4 * 95) (move 20 3)", "(base + 4 * 95) (move 20 2)", "runs_read",
        "the changed text says which word stands at base + 380, and the routine's real word is another"),
    "any read told as one with no room": (f"{TD} {LT3}", ("&& eqb (get_or it.arguments 1 1) 0", "in rw some_room refl)"), ("&& eqb 0 0", "in refl)"), "runs_read"),
    "a routine with file and buffer swapped": (LT3, ("move 0 7, move 1 6", "7 0 7 ", "8 1 6 "), ("move 0 6, move 1 7", "7 0 6 ", "8 1 7 "), "from_front"),
    "a routine that doesn't save X15": (LB2 + " " + LT3, ("move 27 15", "6 27 15 "), ("move 27 14", "6 27 14 "), "keeps"),
    "a routine that asks for no room": (LT3, "(has_room : MayCall quiet may_call start.registers.sp)", "(has_room : MayCall quiet may_call start.registers.pc)", "asks_it"),
    # A call of C.
    "a C function that changes X29": (SC, "leb 19 number && ltb number 30", "leb 19 number && ltb number 29", "calls_c"),
    "a call that saves its return address under the note": (CW, "(v 15 - reserve + 8 ≤ v 4 - 96)", "(v 15 - reserve ≤ v 4 - 96)", "has_places"),
    "a block that has the return address in it": (CW, "(v 4 + 8 ≤ v 10)", "(v 4 ≤ v 10)", "has_places"),
    "a call that gives back another X30": (CB, "(30, v 30),", "(30, v 29),", "comes_back"),
    "a call that doesn't save X22": (CO, "v 19, v 20, v 21, v 22 ]", "v 19, v 20, v 21, v 21 ]", "calls"),
    # The word, its instruction and the step's reasons change together, so what is refused is the claim.
    "a call that reads X12 where X3 is": (CB,
        ("0xA9411483,", "5 4 16 (save + 8 * 2) (save + 8 * 3) g_10 omega", "(may_restore 1 omega)",
         "(has_saved changed 2 omega, has_saved changed 3 omega)", "(places.fits_all 3, places.fits_all 5)"),
        ("0xA9421483,", "5 4 32 (save + 8 * 4) (save + 8 * 5) g_10 omega", "(may_restore 2 omega)",
         "(has_saved changed 4 omega, has_saved changed 5 omega)", "(places.fits_all 12, places.fits_all 13)"),
        "comes_back"),
    # Nothing here is about the note that `_call_c` clears: `IsBack` leaves that place out.
    "a C function that is given the second word for the first": (CW, "(0, load 8 (v 10) ram),", "(0, load 8 (v 10 + 8) ram),", "calls_c",
        "the changed text is the claim of what C is given in x0"),
    "the block with another address": (CE, ("code_start getpid_at getpid_at 0", "(load-stored 8 (2 ^ 46 + 2 ^ 45 + 2 ^ 17 + 72) getpid_at λ _. 0)"),
        ("code_start (getpid_at + 4) getpid_at 0", "(load-stored 8 (2 ^ 46 + 2 ^ 45 + 2 ^ 17 + 72) getpid_at (λ _. 0) ∙ omega only)"), "gets_its_number"),
    "a function at another address than the call goes to": (CE, ("code_start getpid_at getpid_at 0", "(λ _ there. arrives there)"),
        ("code_start getpid_at (getpid_at + 4) 0", "(λ _ there. arrives (record { at = omega only there.at; has_sp = there.has_sp; has = there.has; has_ram = there.has_ram }))"), "gets_its_number"),
    "`__error` in the place of the C function": (CE, "name = [ 95, 103, 101, 116, 112, 105, 100 ]", "name = [ 95, 95, 95, 101, 114, 114, 111, 114 ]", "is_apart"),
    # The way in from C.
    "`_enter` gives X19 and X20 back from another place": (EN, "0xA94153F3", "0xA94253F3", "gives_back"),
    "`_enter` returns with SP off by 16": (EN, "0xA8CE7BFD", "0xA8CF7BFD", "gives_back"),
    "`_enter` leaves out V14 and V15": (EN, "0xAD463FEE,  -- LDP", "0xD503201F,  -- LDP", "gives_back"),
    "`_enter` keeps the block in X21 while the code runs": (EN, "0xF94003F5", "0xAA1503F5", "asks_again"),
    "`_enter` puts X22 where the code's SP is": (EN, "0xF81F0FF5", "0xF81F0FF6", "goes_there"),
    "the code may write the word at its SP": (CC, "keeps_word : Same sp 8 before", "keeps_word : Same sp 0 before", "after_run"),
    "the code may write C's registers in the frame": (CC, "keeps_frame : Same (block + 224) 272 before", "keeps_frame : Same (block + 224) 48 before", "after_run"),
    # A program that calls C.
    # That a program with the `_call_c` that moves SP isn't covered is a theorem, `copying_is_not_covered`.
    "a stub that loads another place of the page": (AC, ("move_word = 0xD2801311", "movz 17 152 0"),
        ("move_word = 0xD2801211", "movz 17 144 0"), "helpers"),
    "a C function with another's place in the page": (AP, "slot = 152", "slot = 144", "its_slot"),
    "a stub for the adapter's `_call_c`": (AW, ("adapter_id\n              call_id stub_id", "HasHelpers definitions getpid call_id stub_id"),
        ("adapter_id\n              stub_id call_id", "HasHelpers definitions getpid stub_id call_id"), "helpers"),
    "a C function whose result depends on what it is given": (AP, "gives = λ _. answer }", "gives = λ x. x 0 }", "is_constant"),
    "a C function without room": (CE, "λ _ sp. leb (2 ^ 42) sp", "λ _ sp. ltb sp (2 ^ 42)", "the_call_has_room"),
    "C called with SP a word too low": (CE, "→ cpu.registers.sp ≡ 2 ^ 42", "→ cpu.registers.sp ≡ 2 ^ 42 - 8", "the_call_has_room"),
    "a chip that doesn't know the C function": (CA, "computes = computes_at address_of called;", "computes = λ _. none;", "calls_c_inside"),
    "a C function at `OSAtomicAdd32`": (CE, "name = [ 95, 103, 101, 116, 112, 105, 100 ]", "name = [ 95, 79, 83, 65, 116, 111, 109, 105, 99, 65, 100, 100, 51, 50 ]", "is_apart"),
    "a C function in the program's code": (CE, "getpid_at = example_address getpid.name", "getpid_at = 2 ^ 32 + 2 ^ 14 + 4", "gets_its_number"),
    "an exit with the buffer as code": (f"{LL2} {LS2}", ("(move 0 7)", "0 0 7\n"), ("(move 0 6)", "0 0 6\n"), "runs_exit"),
    # The arguments and the environment.
    "a scan that takes the null for the last variable": (LX, "0xF85F012B", "0xF85F812B", "finds_variable"),
    "a scan that takes the wrong argument": (LX, "0xF85E812B", "0xF85E012B", "reads_it"),
    "a scan that skips every other byte": (LX, "0x3840156A", "0x3840256A", "reads_byte"),
    "no strings, and their end elsewhere": (LX, "0x8B1F012B", "0x8B1F014B", "finds_none"),
    "the variables' place for the arguments'": (LX, "0xF800020D", "0xF800020C", "records_all"),
    "strings that don't follow one another": (D, "HasStrings process.bytes (x 2) variables process", "HasStrings process.bytes (x 2) (variables + 1) process", "given_there"),
    "a list that may lie at SP": (D, "(process.registers.sp + 8 ≤ x 1)", "(process.registers.sp ≤ x 1)", "given_is_known"),
    "strings past the stack": (D, "(variables + strings_size process.environment < end_of process.stack)", "(variables + strings_size process.environment < user_end)", "given_is_known"),
    "arguments and variables swapped": (LC1, "arguments = process.arguments; environment = process.environment", "arguments = process.environment; environment = process.arguments", "is_launched"),
    "a stack below a program with arguments": (LC1, "→ end + 65536 ≤ process.registers.sp", "→ end ≤ process.registers.sp", "none_below"),
    "a variable that isn't the one in memory": ("lemmas/Loads.antt", "the_environment = [ [ 65, 61, 49 ] ]", "the_environment = [ [ 65, 61, 50 ] ]", "variable_there"),
    # Programs with these routines.
    "a kernel that moves SP": (S, "      → after.sp ≡ before.sp\n", "      → after.sp ≡ before.sp + 16\n", "keeps_good"),
    "a new thread without room": (S, "→ MayCall quiet may_call child.sp", "→ MayCall quiet may_call parent.sp", "keeps_good"),
    "the words without pthread_create's": ("lemmas/Chosen.antt", "cond (is_create a) to_create", "cond (is_create a) 0", "creates_at"),
    "no word for a function that shows nothing": ("lemmas/Chosen.antt", "quiet_word (some gave) = silent_word (gave % 256)", "quiet_word (some gave) = 0", "shows_nothing_at"),
    "a new thread that calls past `pthread_self`'s stub": ("lemmas/SpawnCode.antt", "fixed 0x94000045", "fixed 0x9400004C", "asks_who_it_is"),
    "a first thread's room that nothing promises": (LC1, "of_call = λ call. gives (symbol_for_call call);",
        "of_call = λ call. grind_qf only stack_is_known;", "has_room_first"),
    "libSystem without the room that dyld leaves": (LC1, "→ on_stack process.stack name stack_pointer ≡ true\n            →", "→ on_stack process.stack name (stack_pointer + 8) ≡ true\n            →", "has_room_first"),
    "read's import for write": (LC1, "has_import 3 24", "has_import 2 16", "imports"),
    "write without a routine": (LV2, "→ HasRoutine among (Runtime (named \"write\")) (moving_code loads_write)", "→ Unit {0}", "by_writing"),
    "exit's stub in write's place": (LV2, "(Runtime (named \"write\")) (moving_code loads_write)", "(Runtime (named \"write\")) (moving_code loads_exit)", "by_writing"),
    "a check that lets writev pass": (LU, "same_name name \"write\"", "same_name name \"writev\"", "by_name"),
    "an import past the table's page": (LG2, "slot < 256", "slot < 257", "gets_near"),
    "a stub that is a word early": (LG2, ("0x94000020", "{imm26 = 32}"), ("0x9400001F", "{imm26 = 31}"), "has_body"),
    "write's row for read": (LS2, "values are_listed.1", "values are_listed.0", "does_write"),
    "a signature a byte too early": (I, "file.resize(plan.signature as usize, 0)", "file.resize(plan.signature as usize - 1, 0)", "write"),
    "no look at the alignment": (f"image/proofs/Answers/Root.antt {I}",
        ("layout.sizes().align() > MACOS_PAGE_BYTES", "if-align-gt16384"), ("layout.sizes().align() > u64::MAX", "if-align-gt18446744073709551615"), "write"),
}
# What a spawn does, in the caller and the new thread.
SP1, SP2, TH = "lemmas/Spawns.antt", "lemmas/Spawned.antt", "specs/Threads.antt"
QU, HO, CO, HW = "lemmas/Quiet.antt", "lemmas/Hosted.antt", "lemmas/Correct.antt", "lemmas/HearingWhole.antt"
PR, AP, AW, TX, HO = (f"lemmas/{name}.antt" for name in ("Promise", "Apart", "ApartWitness", "ThreadExample", "Hosted"))
wrong |= {
    "a guard of 4 KiB": (SP1, "is_guard : build.host.guard ≡ 16384", "is_guard : build.host.guard ≡ 4096", "does_kept_spawn"),
    "two words for the thread": (SP1, "is_handed : build.host.handed ≡ 3", "is_handed : build.host.handed ≡ 2", "does_kept_spawn"),
    "a mapping without room for its guard": (SP1, "→ 16384 + build.region_size asked\n", "→ build.region_size asked\n", "does_kept_spawn"),
    "a thread pointer a word off": (SP1, "≡ 2 ^ 64 - first_local", "≡ 2 ^ 64 - first_local - 8", "does_kept_spawn"),
    "a thread that starts at its argument": (TH, "at_routine : child.pc ≡ argument parent 2", "at_routine : child.pc ≡ argument parent 3", "does_kept_spawn"),
    "a thread that is given its routine": (TH, "has_argument : child.x 0 ≡ argument parent 3", "has_argument : child.x 0 ≡ argument parent 2", "does_kept_spawn"),
    "a new stack without room": (TH, "kernel.Forks parent child → HasRoom may_call child.sp", "kernel.Forks parent child → HasRoom may_call parent.sp", "keeps_promise"),
    # Where libSystem's stacks are, and that SP stays there.
    "mmap that may give a living thread's stack": (TH, "          → now.mapped address ≡ false\n          → next.mapped address ≡ false\n", "          → now.mapped address ≡ false\n          → now.mapped address ≡ false\n", "after_step"),
    "a new stack in the pages that are closed": (TH, "→ next.mapped address || next.leaving address ≡ false", "→ next.mapped address ≡ false", "after_step"),
    "a byte more than 64 KiB below the first SP": (AP, "    → below ≤ 65536\n", "    → below ≤ 65537\n", "main_stack_is_apart"),
    "a run whose mmap gives the child's stack": (AW, "given = 2 ^ 32", "given = child_sp", "runs_apart"),
    # One kernel for all that is taken of macOS.
    "a thread that begins at an odd SP": (TX, "sp = 2 ^ 46 + 2 ^ 45 + 2 ^ 21; x", "sp = 2 ^ 46 + 2 ^ 45 + 2 ^ 21 + 8; x", "starts_one"),
    "a wake that is a wait": (TX, "at_function wake_symbol 0x1000001", "at_function wait_symbol 0x1000001", "wakes_one_there"),
    # The build of a linked program that spawns.
    "a build with two words for the thread": (HO, "cond spawns 3 0", "cond spawns 2 0", "has_spawn"),
    "a build with a guard of 32 KiB": (HO, "cond spawns 16384 0;\n            guard_is_pages = elim spawns as (λ b. cond b 16384 0",
        "cond spawns 32768 0;\n            guard_is_pages = elim spawns as (λ b. cond b 32768 0", "has_spawn"),
}
# `map_pages`: the rule for its request, and the routine's words.
MP, CH = "lemmas/Mapping.antt", "specs/Chip.antt"
wrong |= {
    "a start that the mask isn't clear of": (TH, "(start % suc mask ≡ 0)", "(start % 16384 ≡ 0)", "by_start"),
    "pages for the mask instead of the size": (TH, "→ kernel.service_at registers ≡ some (maps (x 2))", "→ kernel.service_at registers ≡ some (maps (x 3))", "both_threads"),
    "an answer in the upper half of X0": (TH, "    (int (after.x 0) ≡ 0) × (after.x map_start ≡ start)", "    (after.x 0 < 2 ^ 32) × (after.x map_start ≡ start)", "by_refusal"),
    "a start that is there before the call": (CH, "→ load 8 (before.registers.x map_place) after.bytes ≡", "→ load 8 (before.registers.x map_place) before.bytes ≡", "after_mapping"),
    "a mapping call that wants a 1 in its bytes": (CH, "× (load 8 place cpu.bytes ≡ 0))", "× (load 8 place cpu.bytes ≡ 1))", "asks"),
    "a size read from the bytes for the start": (MP, "0, 0xF85F0262, 0xD2A00408", "0, 0xF85F8262, 0xD2A00408", "gets_ready"),
    "a page's mask for every size": (MP, "0xD2A00408, 0xD1000503,", "0xD2A00408, 0xD287FFE3,", "gets_ready"),
    "a start read before the call": (MP, "0xD2800065, 0, 0x2A0003E8, 0xD2800000,\n    0xB5000048, 0xF85F8260,", "0xD2800065, 0, 0x2A0003E8, 0xF85F8260,\n    0xB5000048, 0xD2800000,", "reads_answer"),
    # Threads in a program's theorem.
    "a check that lets threads through without their routines": (QU, "  asks = uses.threads;", "  asks = true;", "serves"),
    "a host that closes no page below a thread": (HO, "            guard = cond spawns 16384 0;\n            guard_is_pages = elim spawns as (λ b. cond b 16384 0 % 4096 ≡ 0) [ true ↦ refl | false ↦ refl ];", "            guard = cond spawns 0 0;\n            guard_is_pages = elim spawns as (λ b. cond b 0 0 % 4096 ≡ 0) [ true ↦ refl | false ↦ refl ];", "has_spawn"),
    "a new thread that is handed two words": (HO, "            handed = cond spawns 3 0;", "            handed = cond spawns 2 0;", "has_spawn"),
    # The table's place 10 is what `map_pages` calls for the mapping. That it's this function is said by itself here.
    "the two mapping functions in each other's places": (CO, ("mapping_symbol, task_symbol ]", "to_map = at 10 omega;"),
        ("task_symbol, mapping_symbol ]", "to_map = let is_tenth : get_or thread_names 10 [] ≡ mapping_symbol = refl in\n"
         "                    subst (λ name. IsImported there 128 (process.address_of name)) is_tenth (at 10 omega);"), "imports"),
    "a thread that takes less than its guard and its page": (CO, "cond uses.threads (locals_in layout + 36919)", "cond uses.threads (locals_in layout + 20535)", "covers_too"),
    "a new thread's room that nothing promises": (CO, "λ used. (has_threads used).new_stack_has_room parent child forks",
        "λ _ symbol needs. grind_qf only ((is_darwin.new_stack_has_room parent child forks).of_call, needs)", "keeps_good"),
    "transfers among the services with no number": (f"{TH} lemmas/ToldThreads.antt",
        ("is_transfer (finds_transfer _) = true", "tells_nothing (finds_transfer _) _ never = absurd (cc only never)\n"),
        ("is_transfer (finds_transfer _) = false", "tells_nothing (finds_transfer _) (pos _) never = grind_qf only never\n"
         "tells_nothing (finds_transfer _) (negsuc _) never = grind_qf only never\n"), "tells_nothing"),
    "an object without the routine that wakes": ("lemmas/Joined.antt", "one_of_them 4, one_of_them 5 ]", "one_of_them 4, one_of_them 4 ]", "has_thread_routines"),
}
BH = "specs/Behaves.antt"
wrong |= {
    # `IsDarwin` speaks of `pread` as of a `read` with no room, so its row can't be assumed beside it.
    "a row of pread beside IsDarwin's word": (BH, '\n    && not (same_name row.name "pread" && Pread.asks (word 2) (word 3))', "", "at_call"),
    "proc_pidpath answers as an int": (BH, "| true ↦ zero_answer", "| true ↦ int_answer", "every_function_is_named"),
}
# The two halves of calls by name, `lemmas/Matching.antt` and `runs_row` of `lemmas/Named.antt`.
MT = "lemmas/Matching.antt"
wrong |= {
    # MIR's call is taken to be any that the row without its test allows.
    "a row asked without its test": (MT, "→ (meaning row).footprint header listed operands ≡ some footprint",
        "→ (meaning (record row {test = Table.anything})).footprint header listed operands ≡ some footprint", "is_matched"),
    "a routine that calls another row's function": ("lemmas/Named.antt",
        ("pub runs_row : (row : Table.Row) (name", "    runs_row row name called",
         "                (address_of (Assumed.symbol_of_row row)) quiet.finds_error quiet.adds)\n        → Requests"),
        ("pub runs_row : (row other : Table.Row) (name", "    runs_row row other name called",
         "                (address_of (Assumed.symbol_of_row other)) quiet.finds_error quiet.adds)\n        → Requests"),
        "runs_row"),
}

# The calls by name: what a whole call says of MIR's.
wrong |= {
    # MIR's `read` is said to be answered as its `write`.
    "a call answered by another row": ("lemmas/NamedMoves.antt",
        "values start \"read\" operands\n          (meaning reading)",
        "values start \"read\" operands\n          (meaning writing)", "does_named_read"),
    # A failure's number is said to reach MIR as it stands, a positive result, as if nothing had failed.
    "a failure's number given as it stands": ("lemmas/Named.antt",
        "× Result parameters (negsuc less) last)", "× Result parameters (pos number) last)", "gives_error"),
    # The process ends, but with another status than MIR's call gives.
    "an exit with no status": ("lemmas/NamedExit.antt",
        "(ends_process (exited (Exit.code_of (start.registers.x 7 % 2 ^ 64))))",
        "(ends_process (exited (Exit.code_of 0)))", "ends_by_name"),
}
# T (`lemmas/NamedProgram.antt`): what its routines are put together from.
NS = "lemmas/NamedServing.antt"
wrong |= {
    # A program that may start threads and map pages is taken for one that may not ask.
    "a program of threads with no routines for them": (NS,
        "asks = false }) (inl o)", "asks = true }) (inl o)", "serves"),
    # MIR's `read` is said to be what the table's `write` allows.
    "a read taken for a write": (NS,
        'by_row "read" operands values (meaning reading)', 'by_row "read" operands values (meaning writing)', "by_reading"),
    # There is room for the function of another row than the one that is called.
    "room for another function": (NS,
        "→ may_call (symbol_of_row row) sp ≡ true) where", "→ may_call (symbol_of_row reading) sp ≡ true) where", "by_other"),
    # Of `write$NOCANCEL`'s success only what `IsDarwin` says of a transfer is taken: it is some count. The routine
    # takes a word with its top bit set for a failure.
    "a report whose success has no bound": ("lemmas/NamedReport.antt",
        ("use Returns, argument", "Answered long_answer own (after.x 0)", "Answered long_answer own (now.registers.x 0)"),
        ("use Returns, argument, moves_bytes", "moves_bytes own (after.x 0)", "moves_bytes own (now.registers.x 0)"),
        "answers"),
    # There is room for `_exit` where `write$NOCANCEL` is called.
    "no room for report's function": (NS,
        "→ may_call report_symbol sp ≡ true)", "→ may_call (symbol_of exits) sp ≡ true)", "by_report"),
}
W2, LU2 = "lemmas/ThreadedWhole.antt", "lemmas/Unmapping.antt"
wrong |= {
    # `ADD SP, SP, #0` for the first barrier. SP has the same value after it, but the instruction writes it.
    "a routine that writes SP": (LU2, ("0xCB000021, 0xD5033BBF,", "{i = richer barrier} a.at", "    add, branch, branch_if,"),
                                 ("0xCB000021, 0x910003FF,", "{i = add_stack 31 31 0} a.at", "    add, add_stack, branch, branch_if,"),
                                 "asks_from"),
    # What each routine promises of threads. The word, its instruction and the step's own reason change together, so
    # that what is refused is the claim: the solver has to find where it fails.
    "a wait that is given 0 for the value": ("lemmas/Sleeping.antt lemmas/ShortCode.antt",
        ("0x2A0603E2", "lsl 0 2 31 6)}", "(word_moved _ _ c.has.1.1.1.1.1.1.1.1.1.1.1.1.1.1.1.1.1.1.0)"),
        ("0x2A1F03E2", "lsl 0 2 31 31)}", "(grind_qf only c.has)"), "waits_for"),
    "a thread that reads its stack after it is unmapped": ("lemmas/Ending.antt lemmas/Child.antt lemmas/SpawnCode.antt",
        ("0xD5033BBF, 0, 0xD2800000, 0 ]", "fixed 0x94000018, fixed 0xD2800000,",
         "leaves_one (movz 0 0 0) (word_at at (code 41 omega refl)) (rw at (omega only is_aligned)) refl\n            refl tt\n"),
        ("0xD5033BBF, 0, 0xF8400260, 0 ]", "fixed 0x94000018, fixed 0xF8400260,",
         "leaves_one (ldr bits64 unscaled 0 19 0) (word_at at (code 41 omega refl)) (rw at (omega only is_aligned)) refl\n"
         "            refl (record { each = λ _ above below. grind_qf only (above, below); is_low = grind_qf only tt })\n"), "leaves"),
    "a threaded program that ends with 41": (W2, "      → code ≡ 42\n", "      → code ≡ 41\n", "threaded_ends_with_42"),
}
controls = {"a comment in the writer": (C, "// Only the sixth", "// Just the sixth"), "a comment": (S, "-- `BRK #1`.", "-- `BRK #1`!"), "a comment in the program": (LH, "-- ## The programs", "-- ## The programs!")}
# Where the proof only hands a premise on, a change in the premise is refused because the types differ, and that shows
# nothing. Here the same step is given to the solver, which has to find numbers for which the claim is false.
# "the steps that the solver is given" below makes the same changes to the proofs alone, and has to be accepted.
PR, TF = "lemmas/Promise.antt", "lemmas/Transferring.antt"
solved = {
    "the wrong trap panics": ("lemmas/System.antt", "panics = λ registers has. rw (no_call has, has_all has) refl;", "panics = λ registers has. grind_qf only (no_call has, has_all has);"),
    "a kernel that ignores the fourth byte": ("lemmas/System.antt", "let (three, is_3) = both_true _ _ is in", "let is_3 : byte_is image address wanted 3 ≡ true = grind_qf only is in\n      let three : (byte_is image address wanted 0 && byte_is image address wanted 1 && byte_is image address wanted 2) ≡ true = grind_qf only is in"),
    "a pointer in the first page": ("lemmas/Loading.antt lemmas/Loads.antt", "∙ rw outside refl", "∙ grind_qf only outside"),
    "alignment past a page": ("lemmas/Linked.antt", "(omega, refl) linked.is_aligned (omega", "(omega, refl) (omega only linked.is_aligned) (omega"),
    "an entry point elsewhere": ("lemmas/Linked.antt", "(starts ∙ ap (λ entry. process.slide + first_address + entry) linked.has_sizes.entry)", "(omega only (starts, linked.has_sizes.entry))"),
    "tables twice as large": ("lemmas/Starts.antt", "(rw has_tables refl) (can_be_started", "(ap (λ n. stored 8 (settings_at + 8) n (stored 8 settings_at (settings_at + 128) filled)) (omega only has_tables)) (can_be_started"),
    "leaving from main's first word": ("lemmas/Starts.antt", "sp_is_low (omega only places) at keeps", "sp_is_low (omega only places) (omega only at) keeps"),
    "a `__error` that may change errno": ("lemmas/Transferring.antt", "has = (refl, (rw leaves.number has.0,", "has = (refl, (grind_qf only (leaves.number, has.0),"),
    "an import past the table's page": (LG2, "slot_is_small = imported.is_small;", "slot_is_small = omega only imported.is_small;"),
    "read's import for write": (LC1, "refl (has_names.writes used);", "refl (grind_qf only (has_names.writes used));"),
    "`write`'s import for `__error`": (LC1, "error_symbol refl (has_names.finds_error used);", "error_symbol refl (grind_qf only (has_names.finds_error used));"),
    "thread locals of four pages": ("lemmas/Image.antt", "small.0, small.1)))", "small.0, grind_qf only (small.1))))"),
    "an access that the thread hasn't seen": (LZ3, "λ n _ below. so_far n (omega only below) in", "λ n _ below. grind_qf only (so_far n (omega only below)) in"),
    "a callee that changes SP": (TF, "has_sp = back.keeps_stack ∙ there.has_sp;", "has_sp = grind_qf only (back.keeps_stack, there.has_sp);"),
    "`__error` at the address of `OSAtomicAdd32`": (TF, """      finds_place (gets_number is_add _ _ _) is_error =
          absurd (cc only (darwin_finds.among asks_error adds_zero (sym is_error ∙ is_add)))
""", """      finds_place (gets_number is_add _ leaves is) is_error =
          (leaves, grind_qf only (is, darwin_finds.among asks_error adds_zero (sym is_error ∙ is_add)))
"""),
    "a stack of more than macOS promises": (LC1, "suits.size suits.size_fits.1 high", "suits.size (omega only suits.size_fits) high"),
    "a new thread without room": (LC1, "(is_darwin.new_stack_has_room parent child forks,",
        "(record {\n                    of_call = λ call. grind_qf only ((is_darwin.new_stack_has_room parent child forks).of_call call);"
        "\n                    quietly = grind_qf only ((is_darwin.new_stack_has_room parent child forks).quietly);"
        "\n                    fits = grind_qf only ((is_darwin.new_stack_has_room parent child forks).fits);\n                  },"),
    "a new stack without room": (PR, "          has_threads.new_stack_has_room\n",
        "          (λ parent child forks symbol needs. grind_qf only (has_threads.new_stack_has_room parent child forks symbol needs))\n"),
    "a quiet call in the program's code": (PR, "| inr (inl (_, outside, _)) ↦ elsewhere outside", "| inr (inl (_, outside, _)) ↦ elsewhere (grind_qf only outside)"),
    "a start that the mask isn't clear of": (MP, "by_start (pos _) (_, _, is) = is", "by_start (pos _) (_, _, is) = omega only is"),
    "an answer in the upper half of X0": (MP, "by_refusal (pos _) (is, _, _) isnt = absurd (isnt is)", "by_refusal (pos _) (is, _, _) isnt = absurd (grind_qf only (is, isnt))"),
    "a start that is there before the call": (MP, "(did.start (sym is_low_half ∙ is_zero)) place", "(grind_qf only (did.start (sym is_low_half ∙ is_zero))) place"),
}

# The routine that calls by name (`lemmas/Named.antt`). Each change is followed by the proof's script, so that a refusal is
# about what the routine has to do. The label says what a refusal shows.
NM = "lemmas/Named.antt"
# counts
wrong["an int's failure looked for in 64 bits"] = (NM, ('test_word int_answer = 0x11000411  -- `ADD W17, W0, #1`, which clears the upper half\n', 'tested int_answer word = (word % 2 ^ 32 + 1) % 2 ^ 32\n', '          {value = tested int_answer word} {i = richer (sum_constant false false false 1 17 0)} 13 17 _ knows omega test refl refl refl refl (rw knows.has.0 (omega only tt))\n'),
    ('test_word int_answer = 0x91000411  -- `ADD W17, W0, #1`, which clears the upper half\n', 'tested int_answer word = (word + 1) % 2 ^ 64\n', '          {value = tested int_answer word} {i = richer (sum_constant true false false 1 17 0)} 13 17 _ knows omega test refl refl refl refl (rw knows.has.0 (omega only tt))\n'), 'zero_after_failure')
# counts
wrong["a long's failure looked for in 32 bits"] = (NM, ('test_word long_answer = 0x91000411  -- `ADD X17, X0, #1`\n', 'tested long_answer word = (word + 1) % 2 ^ 64\n', '          {value = tested long_answer word} {i = richer (sum_constant true false false 1 17 0)} 13 17 _ knows omega test refl refl refl refl (rw knows.has.0 (omega only tt))\n'),
    ('test_word long_answer = 0x11000411  -- `ADD X17, X0, #1`\n', 'tested long_answer word = (word % 2 ^ 32 + 1) % 2 ^ 32\n', '          {value = tested long_answer word} {i = richer (sum_constant false false false 1 17 0)} 13 17 _ knows omega test refl refl refl refl (rw knows.has.0 (omega only tt))\n'), 'other_after_success')
# counts
wrong["a long's success zero-extended"] = (NM, ('extend_word long_answer = 0xAA0003E0  -- `MOV X0, X0`\n', '        Library.moves {readable = readable} {writable = writable} Goal base start.registers.sp is_aligned\n          (omega only is_low) {value = count} 15 0 0 knows omega code refl refl\n          (ap some (grind_qf only gives)) (omega only gives) rest\n'),
    ('extend_word long_answer = 0xD3407C00  -- `MOV X0, X0`\n', '        Library.gives {readable = readable} {writable = writable} Goal base start.registers.sp is_aligned\n          (omega only is_low) {value = count} {i = ubfm 0 0 31} 15 0 _ knows omega code refl refl refl refl\n          (rw knows.has.1.0 (omega only gives)) rest\n'), 'widens_answer')
# counts
wrong['an unsigned success sign-extended'] = (NM, ('extend_word unsigned_answer = 0xD3407C00  -- `UBFM X0, X0, #0, #31`\n', '          (omega only is_low) {value = count} {i = ubfm 0 0 31} 15 0 _ knows omega code refl refl refl refl\n          (rw knows.has.1.0 (omega only gives)) rest\n'),
    ('extend_word unsigned_answer = 0x93407C00  -- `UBFM X0, X0, #0, #31`\n', '          (omega only is_low) {value = count} {i = sbfm 0 0 31} 15 0 _ knows omega code refl refl refl refl\n          (grind_qf only (gives, knows.has)) rest\n'), 'widens_answer')
# counts
wrong["an int's success left as libSystem gave it"] = (NM, ('extend_word int_answer = 0x93407C00  -- `SXTW X0, W0`\n', '    widens_answer {readable} {writable} int_answer Goal count word code gives knows rest =\n        Library.gives {readable = readable} {writable = writable} Goal base start.registers.sp is_aligned\n          (omega only is_low) {value = count} {i = sbfm 0 0 31} 15 0 _ knows omega code refl refl refl refl\n          (grind_qf only (gives, knows.has)) rest\n'),
    ('extend_word int_answer = 0xAA0003E0  -- `SXTW X0, W0`\n', '    widens_answer {readable} {writable} int_answer Goal count word code gives knows rest =\n        Library.moves {readable = readable} {writable = writable} Goal base start.registers.sp is_aligned\n          (omega only is_low) {value = count} 15 0 0 knows omega code refl refl\n          (ap some (grind_qf only gives)) (omega only gives) rest\n'), 'widens_answer')
# shows nothing about a result: the script stops where the processor isn't at the word it reads next
wrong['a branch to the failure that is a word short'] = (NM, ('branch_word = 0xB4000171\n', '        → Knows (base + 4 * 25) start.registers.sp (answered w number place) ram now\n', '            → Knows (base + 4 * 25) start.registers.sp ((17, tested answer word) ∷ (0, word) ∷ answered w number place)\n', '            Library.branches {readable = readable} {writable = writable} Goal base sp is_aligned\n              (omega only is_low) 14 17 11 25 summed omega branch refl refl refl (omega only is_low) fails counts\n    looks {readable} {writable} long_answer Goal word number place test branch knows fails counts =\n', '            Library.branches {readable = readable} {writable = writable} Goal base sp is_aligned\n              (omega only is_low) 14 17 11 25 summed omega branch refl refl refl (omega only is_low) fails counts\n    looks {readable} {writable} unsigned_answer Goal word number place test branch knows fails counts =\n', '            Library.branches {readable = readable} {writable = writable} Goal base sp is_aligned\n              (omega only is_low) 14 17 11 25 summed omega branch refl refl refl (omega only is_low) fails counts\n    looks {readable} {writable} zero_answer Goal word number place test branch knows fails counts =\n', '            Library.branches {readable = readable} {writable = writable} Goal base sp is_aligned\n              (omega only is_low) 14 17 11 25 summed omega branch refl refl refl (omega only is_low) fails counts\n\n', '              (Knows (base + 4 * 25) sp (answered w number place) ram) word number place code.tests code.branches_on\n'),
    ('branch_word = 0xB4000151\n', '        → Knows (base + 4 * 24) start.registers.sp (answered w number place) ram now\n', '            → Knows (base + 4 * 24) start.registers.sp ((17, tested answer word) ∷ (0, word) ∷ answered w number place)\n', '            Library.branches {readable = readable} {writable = writable} Goal base sp is_aligned\n              (omega only is_low) 14 17 10 24 summed omega branch refl refl refl (omega only is_low) fails counts\n    looks {readable} {writable} long_answer Goal word number place test branch knows fails counts =\n', '            Library.branches {readable = readable} {writable = writable} Goal base sp is_aligned\n              (omega only is_low) 14 17 10 24 summed omega branch refl refl refl (omega only is_low) fails counts\n    looks {readable} {writable} unsigned_answer Goal word number place test branch knows fails counts =\n', '            Library.branches {readable = readable} {writable = writable} Goal base sp is_aligned\n              (omega only is_low) 14 17 10 24 summed omega branch refl refl refl (omega only is_low) fails counts\n    looks {readable} {writable} zero_answer Goal word number place test branch knows fails counts =\n', '            Library.branches {readable = readable} {writable = writable} Goal base sp is_aligned\n              (omega only is_low) 14 17 10 24 summed omega branch refl refl refl (omega only is_low) fails counts\n\n', '              (Knows (base + 4 * 24) sp (answered w number place) ram) word number place code.tests code.branches_on\n'), 'gives_error')
# counts
wrong["an error number that isn't negated"] = (NM, ('  pub negates : HasWord image (base + 4 * 30) 0xCB0003E0  -- `NEG X0, X0`\n', '                        (Library.gives {readable = readable} {writable = writable}\n                          (Knows (base + 4 * 31) sp ((0, 2 ^ 64 - number) ∷ saved w) ram)\n', '                            Library.gives {readable = readable} {writable = writable}\n                              (Knows (base + 4 * 31) sp ((0, 2 ^ 64 - number) ∷ saved w) ram)\n                              base sp is_aligned (omega only is_low) {value = 2 ^ 64 - number}\n                              {i = sum sub 0 31 0} 30 0 _ widened omega code.negates refl refl refl refl\n                              (rw widened.has.0 (omega only (is_error, is_int)))\n', '                            (2 ^ 64 - number) (omega only (is_error, is_int)) is_i64\n'),
    ('  pub negates : HasWord image (base + 4 * 30) 0xAA0003E0  -- `NEG X0, X0`\n', '                        (Library.gives {readable = readable} {writable = writable}\n                          (Knows (base + 4 * 31) sp ((0, number) ∷ saved w) ram)\n', '                            Library.moves {readable = readable} {writable = writable}\n                              (Knows (base + 4 * 31) sp ((0, number) ∷ saved w) ram) base sp is_aligned\n                              (omega only is_low) {value = number} 30 0 0 widened omega code.negates refl refl\n                              refl (omega only is_int)\n', '                            number (omega only is_int) is_i64\n'), 'gives_error')
# shows that a premise is used
wrong["openat's mode from another register"] = (NM, ('front = [ move 19 4, move 20 3, move 23 5, move 24 12, move 25 13, move 26 14, move 27 15, move 3 1, move 0 7,\n', '              7 3 1 g omega (code.before 7 omega) refl refl refl (fits_all 1) λ _ h.\n', '                              {known = [ (1, w 6), (0, w 7), (2, w 2), (3, w 1), (27, w 15), (26, w 14), (25, w 13),\n'),
    ('front = [ move 19 4, move 20 3, move 23 5, move 24 12, move 25 13, move 26 14, move 27 15, move 3 2, move 0 7,\n', '              7 3 2 g omega (code.before 7 omega) refl refl refl (fits_all 2) λ _ h.\n', '                              {known = [ (1, w 6), (0, w 7), (2, w 2), (3, w 2), (27, w 15), (26, w 14), (25, w 13),\n'), 'runs_named')
# The runtime's words for `report` and for a call by name (`lemmas/NamedWords.antt`), and what the link is to fill in.
# counts, all seven: each is a claim about what the object holds.
NW = "lemmas/NamedWords.antt"
wrong["a report whose call is a word early"] = (NW, "offset = 76; field = Branch26;", "offset = 72; field = Branch26;", "report_refers")
wrong["a report that calls write"] = (NW, 'field = Branch26; target = c_function (codes "write$NOCANCEL")',
    'field = Branch26; target = c_function (codes "write")', "report_refers")
wrong["a report with a word more"] = (NW, "report_layout = report_front ++ [ unfilled ] ++ report_back",
    "report_layout = report_front ++ [ unfilled, 0xD503201F ] ++ report_back", "report_agrees")
wrong["an object whose report calls write"] = (NW, 'field = Kinds.Branch26; target = foreign (codes "write$NOCANCEL")',
    'field = Kinds.Branch26; target = foreign (codes "write")', "report_code")
wrong["a call by name whose second call is a word early"] = (NW, "offset = 100; field = Branch26;",
    "offset = 96; field = Branch26;", "by_name_refers")
wrong["a failed call that asks errno for its number"] = (NW, 'field = Kinds.Branch26; target = foreign (codes "__error")',
    'field = Kinds.Branch26; target = foreign (codes "errno")', "by_name_code")
wrong["a call by name with an address where the adding is called"] = (NW,
    'offset = 112; field = Kinds.Branch26;', 'offset = 112; field = Kinds.AdrpAdd;', "by_name_code")
# T's `keeps` of a program written by hand (`lemmas/NamedWitness.antt`), which isn't a built one.
# counts, both
WN = "lemmas/NamedWitness.antt"
wrong["a witness that reports"] = (WN, 'intrinsic (system_call "getpid") []', 'intrinsic (system_call "report") []', "witness_keeps")
wrong["a witness that may not write"] = (WN, 'witness_called name = same_name name "getpid" || same_name name "write"',
    'witness_called name = same_name name "getpid"', "witness_keeps")
# accepted: another proof of the same bound, so that the file is checked again and nothing is refused
controls["an int's count bounded by another tactic"] = (NM, ('below_2_63 int_answer _ _ is = omega only is\n',),
    ('below_2_63 int_answer _ _ is = grind_qf only is\n',))
steps_at = {"a new stack without room": "keeps_promise", "a quiet call in the program's code": "sp_stays"}
for name, (file, old, new) in solved.items():
    path, before, after, step = wrong[name]
    wrong[name] = (f"{path} {file}", (before, old), (after, new), steps_at.get(name, step))
controls["the steps that the solver is given"] = (" ".join(dict.fromkeys(file for file, *_ in solved.values())),
    tuple(old for _, old, _ in solved.values()), tuple(new for *_, new in solved.values()))
alarms = ["is_loaded", "is_darwin", "has_library", "is_written", "holds_body", "is_plan", "is_linked", "is_linked_small", "is_given", "has_list", "suits", "has_room"]; rings = ["finds_one"]
# Refused because a premise is weaker, and the solver shows a case where the claim is then false: the theorem uses that premise.
premises = {*solved, "a first thread's room that nothing promises",
            "a new thread's room that nothing promises",
            "the code may write the word at its SP", "the code may write C's registers in the frame"}

proof = prove.Proof(prove.OUT + "/tree", prove.OUT + "/proved")
proof.must = lambda *_: None  # It has checked the logic already, and only its words are needed.
proof.logic()

def source(file): return os.path.realpath(f"{crate}/../../macho/{file}") if file.startswith("image/") else f"{crate}/{file}"

def place(file): return f"{proof.src}/{prove.B}macho/{file}" if file.startswith("image/") else f"{proof.src}/{prove.A}darwin/{file}"

stale = False  # Whether the last change to the writer left its proof missing, or wrong.

def restore():
    for step in ("interface", "codegen-interface"):
        proof.step("macho_image", step, [*proof.interfaces("macho_image"), proof.source("macho_image")], f"macho_image.{step}")
    code, said = proof.contracts("macho_image")
    if code: sys.exit("the writer's own proof is refused:\n" + said[:6000])

def image(texts):
    """The writer's own proof, if a file of its crate is changed: all of it for its source, or else up to its lemmas."""
    global stale
    of = [f for f in texts if f.startswith("image/")]
    if not of:
        if stale: restore(); stale = False
        return 0, ""
    stale = True
    if any(f.endswith(".rt") for f in of):
        for step in ("interface", "codegen-interface"):
            code, said = proof.step("macho_image", step, [*proof.interfaces("macho_image"), proof.source("macho_image")], f"macho_image.{step}")
            if code: return code, said
    code, said = proof.contracts("macho_image")
    if code or not any(f.endswith(".rt") for f in of): return code, said
    return proof.step("macho_image", "theorem", [*proof.words("macho_image"), "--contracts", f"{proof.out}/macho_image.contracts",
        *proof.antt("macho_image", "proofs", ""), "--untracked", proof.source("macho_image")], "macho_image.theorem")

def check(texts):
    """With these texts in place of the crates' files, or beside them."""
    put = []
    try:
        for file, text in texts.items():
            at = place(file); put.append((at, file))
            if os.path.lexists(at): os.remove(at)
            open(at, "w").write(text)
        code, said = image(texts)
        if not code and not any(f.endswith(".rt") for f in texts): code, said = proof.contracts("arm64_darwin")
        return code, said, refused(said, texts)
    finally:
        for at, file in put:
            os.remove(at)
            if os.path.exists(source(file)): os.symlink(source(file), at)

def refused(said, texts):
    """The declarations with an error."""
    found = set()
    found |= set(re.findall(r"(?m)^error: (?:the goal |goal )?`([\w-]+)`", said)) if any(f.endswith(".rt") for f in texts) else set()
    for m in re.finditer(r"--> \S*/(darwin|macho)/(\S+?\.antt):(\d+):", said):
        lines = (texts.get(m[2]) or open(source(m[2])).read()).split("\n")
        for n in range(int(m[3]) - 1, -1, -1):
            w = re.match(r"\s*(?:pub |abbrev |unfoldable )*([\w-]+)(?: \{.*\})? :(?: |$)", lines[n])
            if w and not lines[n].lstrip().startswith(("(", "→", "let")): found.add(w[1]); break
    return sorted(found)

def read(file): return open(source(file)).read()

def changed(text, old, new):
    for a, b in zip(old, new) if isinstance(old, tuple) else [(old, new)]: text = text.replace(a, b)
    return text

def shown(said, texts):
    """What `prove.py`'s judge, `refused.py`, says about the refusal. So there is one judge for both."""
    def text_of(at):
        for file, text in texts.items():
            if at.endswith(("darwin/" + file, "macho/" + file)): return text
        return open(f"{prove.REPO}/{at}").read() if os.path.exists(f"{prove.REPO}/{at}") else ""
    return prove.refused.judge(said, text_of)

def keep(name, said):
    """The whole text of a refusal, to be read: it shows something only where it's about what the code does, or what a word
    means, and not where a lemma spells the old word, a name is missing or types no longer fit."""
    os.makedirs(f"{prove.OUT}/refusals", exist_ok=True)
    open(f"{prove.OUT}/refusals/{re.sub(r'[^A-Za-z0-9]+', '-', name).strip('-')}.txt", "w").write(said)

for name, (path, old, *_) in {**wrong, **controls}.items():
    if isinstance(old, tuple):
        for text in old:
            if not any(text in read(file) for file in path.split()): sys.exit(f"{name}: not found in {path}: {text!r}")
        continue
    for file in path.split():
        if old not in read(file): sys.exit(f"{name}: not found in {file}: {old!r}")
bad = 0
# What the last line counts. A row whose refusal only its reason explains counts as a control, not as a refusal.
sum_of = {"refused": 0, "premise": 0, "accepted": 0, "kept": 0}
for name in [n for n in names if n != "alarms"] or [*controls, *(wrong if not names else [])]:
    path, old, new, *step = controls.get(name) or wrong[name]
    texts = {file: changed(read(file), old, new) for file in path.split()}
    code, said, found = check(texts)
    os.makedirs(f"{prove.OUT}/said", exist_ok=True); open(f"{prove.OUT}/said/{name.replace('/', '-')}.txt", "w").write(said)
    kept = False
    if name in controls: good = code == 0; text = "accepted" if good else "REFUSED"
    else:
        # A change that can't even be read shows nothing, as where it names what no `use` line brings in.
        errors = re.findall(r"(?m)^error: (.*)", said)
        unread = [e for e in errors if re.search("not in scope|operand is missing|still open|starts at column|does not have", e)]
        good = code != 0 and any(f == step[0] or path.endswith(".rt") and f.startswith(step[0]) for f in found) and errors and not unread
        text = f"refused in {', '.join(found)}: {(unread or errors or [said])[0][:120]}" if code else "ACCEPTED"
        if unread: text = "NOT READ, " + text
        # A row where the judge can't tell brings its reason, after the name of what refuses it.
        it = shown(said, texts)
        if code and not it.shown:
            if len(step) > 1: kept, text = True, f"held as a control, {text} (read: {step[1]})"
            else: good, text = False, f"SHOWS NOTHING at {it.place}: {it.reason[:160]}; " + text
        if name in premises:
            good = good and "the goal fails" in said; text += " (the premise is used)"
    if good: sum_of["accepted" if name in controls else "kept" if kept else "refused"] += 1; sum_of["premise"] += name in premises and not kept
    bad += not good; print(f"{'ok ' if good else 'BAD'} {name}: {text}", flush=True)
if not names or "alarms" in names:
    code, said, found = check({"lemmas/Alarm.antt": read("tests/Alarm.antt"), "specs/Lemmas.antt": read("specs/Lemmas.antt") + "pub mod Alarm\n"})
    keep("alarms", said)
    # It must be `grind` that gives up at each, and nothing else that is refused.
    errors = re.split(r"(?m)^error: ", said)[1:]
    good = set(found) == set(alarms) and len(errors) == len(alarms) and all("`grind`" in e for e in errors)
    for name in alarms: print(f"{'silent' if name in found else 'ALARM'}: {name}")
    for name in rings: print(f"{'BROKEN' if name in found else 'rings'}: {name}")
    if not good: print(f"{len(errors)} errors", *([e for e in errors if "`grind`" not in e] or [said[:6000]]), sep="\n"); bad += 1
restore(); proof.contracts("arm64_darwin")  # The last of them left none, or wrong ones.
print(f"{'FAILED' if bad else 'passed'}: {bad} surprises; {sum_of['refused']} refusals that show something ({sum_of['premise']} with the premise used); "
      f"controls: {sum_of['accepted']} accepted, {sum_of['kept']} refused where only the row's reason tells what that shows")
sys.exit(bad > 0)
