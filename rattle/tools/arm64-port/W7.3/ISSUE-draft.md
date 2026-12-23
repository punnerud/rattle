<!-- Posted as https://github.com/anthropics/rattle/issues/250 on 2026-12-19. -->
# stage0: every call of `core::mem::discriminant` runs core's `abort()` body (status 132 on x86-64 Linux)

## Summary

stage0's front end (`reference/`) does not expand calls of `core::mem::discriminant`. The function's body
in core is only `abort()`, because the real compiler replaces each call with a read of the variant
(`compiler/elaborate/src/walk/variants.rt`). stage0 compiles the call as an ordinary call, so any program
that calls `mem::discriminant` and is built with stage0 dies with SIGILL (exit status 132), on the default
x86-64 backend as well. The test `tests/language/tags/discriminants/proved` is affected. Stage 1 (the
real compiler, built by stage0) compiles the same programs correctly.

## Affected component

stage0's front end, `rattle/reference/src/Elaboration/Calls.antt`, `call_item` (lines 89-102 at
3237c1496). It is reached from `Operations.antt:172` (`operation_value _ τ (call id arguments) ...`) for
every call of a named function, with no special case for `mem::discriminant`.

Core's side: `rattle/library/core/src/mem/discriminant.rt:15-20` (`pub const fn discriminant<T: IsEnum>`
with body `abort()`, "The compiler reads the variant at each call, so this never runs").

## Reproducer

`main.rt`, crate on `core` only:

```rust
#![dialect(Rust)]

use core::mem::discriminant;

enum Shape {
    Dot,
    Line(u8),
}

fn main() -> u8 {
    let same = discriminant(&Shape::Line(1)) == discriminant(&Shape::Line(2));
    let differ = discriminant(&Shape::Dot) != discriminant(&Shape::Line(1));
    if same && differ { 0 } else { 1 }
}
```

Build it with stage0 and the default backend (on x86-64 Linux, from `rattle/`):

```sh
cat > repro.crates <<EOF
core $PWD/library/core/src/lib.rt
repro /path/to/main.rt core
EOF
reference/stage0/stage0.sh --unproved repro.crates repro
./repro; echo $?
```

## Observed and expected behaviour on x86-64 Linux

Expected: exit status 0 (as rustc gives for the same program, and as stage 1 gives, below).

Observed with stage0 as of 3237c1496: the program writes nothing to stdout and is killed by SIGILL; the
shell reports:

```
Illegal instruction
132
```

The same happens to `tests/language/tags/discriminants/proved`, which wants status 0.

| program | built by | exit status on x86-64 Linux |
|---|---|---|
| reproducer | stage0, front end of 3237c1496 | 132 (SIGILL) |
| reproducer | stage0, with the fix below | 0 |
| reproducer | stage 1 (`bootstrap` built by stage0), `--target x86_64-linux` | 0 |
| reproducer with `Line(2)` changed to `Dot` (negative control; rustc gives 1) | stage0, with the fix below | 1 |
| `tests/language/tags/discriminants/proved` | stage0, front end of 3237c1496 | 132 (SIGILL) |
| `tests/language/tags/discriminants/proved` | stage0, with the fix below | 0 |
| `tests/language/tags/discriminants/proved` | stage 1, `--target x86_64-linux` | 0 |

So only stage0's front end is affected.

How these were run: the executables were built on macOS (arm64) with stage0's default x86-64 backend.
In that tree `reference/` (except `stage0/stage0.sh` and `stage0/README.md`), `bootstrap/backend/`,
`bootstrap/mounts/`, `library/core/` and `x86-model/` are byte-identical to 3237c1496. Only the shell
scripts that drive stage0 (`stage0.sh`, `assemble.sh`, `steps.sh`, `modules.sh`, and two new ones,
`mac-env.sh` and `stage0-cache.sh`) were changed so that they run on macOS, and antt was built natively for macOS (the one change to antt is how it reads its build
id there). The backend proof check was skipped; it does not change the output. The x86-64 ELFs then ran
in an x86-64 Linux container (gVisor, kernel 4.19.0). For reference, rustc 1.97.1 (edition 2021, with
`main` wrapped so that the process exits with its value) gives 0 for the reproducer and 1 for the
negative control.

The MIR shows the cause before any backend runs. Every `discriminant(..)` is a call of core's
`mem::discriminant` (`M.call .. (M.function 3859 ..)`: 4 in the reproducer's batch, 6 in `proved`'s),
and that function's own MIR is `M.call 3 (M.function 1088 []) []` (core's `abort`) followed by
`M.unreachable`. With the fix, the program's batch has no call of item 3859, and all 542 of core's MIR
batches are byte-identical to those built without the fix.

## Root cause

`core::mem::discriminant` cannot be compiled from its body: MIR cannot read the variant of a type
parameter, so core's body is `abort()` and the compiler expands every call where the enum is known
(`walk/variants.rt`: `enum_argument`, `discriminant_with`, `bits_behind`). stage0's `call_item` has no such
expansion, so it emits `call` of the function, whose MIR is `call abort` followed by `unreachable`; that
traps at run time.

## Proposed fix

`call_item` checks whether the callee is the function with an `IsEnum` bound (as `reads_variant` does in
the compiler). If so it elaborates the call in place: the place behind the reference, its discriminant as a
`u64` in two's complement (`Discriminants.antt` `discriminant_as`, which `#[derive(Hash)]` already uses),
and a `Discriminant { bits, of: PhantomData }` built with `aggregate`, as
`core::patterns::discriminant_with` returns it. All other calls go through the old code, renamed
`call_plain`. Core has no call of `mem::discriminant`, so core's MIR does not change.

The diff is against 3237c1496 and touches only `Calls.antt`. It applies with `git apply` at the root of a
pristine `git archive 3237c1496`.

```diff
diff --git a/rattle/reference/src/Elaboration/Calls.antt b/rattle/reference/src/Elaboration/Calls.antt
index b7d2fd81d..fe922612e 100644
--- a/rattle/reference/src/Elaboration/Calls.antt
+++ b/rattle/reference/src/Elaboration/Calls.antt
@@ -7,12 +7,15 @@ use Rattle.body.specs.Syntax as Code
 from Rattle.body.specs.Syntax use Variable
 from Rattle.body.specs.Types use Access, owning, owning_pinned, shared, unique
 from Rattle.syntax.specs.Ast use Ast
+use RattleLanguage.Syntax as Mir
 from RattleReference.Elaboration.Builder use
-    Build, DropScope, Steps, a_scope, all_items, as_body, compute, emit, end_of_body, entry_of,
-    in_table, last_draft, new_local, pack, store
-from RattleReference.Elaboration.Fields use code_place
+    Build, DropScope, Steps, a_scope, aggregate, all_items, as_body, compute, emit, end_of_body,
+    entry_of, in_table, last_draft, new_local, pack, store
+from RattleReference.Elaboration.Discriminants use discriminant_as
+from RattleReference.Elaboration.Fields use code_place, field_types
 from RattleReference.Elaboration.Jumps use leave, variables_in
-from RattleReference.Elaboration.Places use Place, contents, moving, project, type_at, use_for
+from RattleReference.Elaboration.Places use
+    Place, contents, deref_place, moving, project, type_at, use_for
 from RattleReference.Elaboration.Temporaries use
     Elaborator, as_operand, as_operands, as_place, ordinary
 from RattleReference.Elaboration.Uses use borrow, borrow_type, copy_or_move
@@ -21,13 +24,14 @@ from RattleReference.Names.Items use
 from RattleReference.Names.Queries use
     call_traits, callable_traits, is_alias, is_among, lang_bound, trait_of
 from RattleReference.Prelude use
-    List, Option, String, [], done, false, filter, filter_map, find, flat_map, get, get_or,
-    is_empty, is_some, length, lift, map, modify, none, numbered, only_if, pure, some, true,
-    try_filter, try_map, undecided, unwrap_or, when, without, zip, ℕ, if◌then◌else◌, ◌&&◌, ◌++◌,
-    ◌+◌, ◌==◌, ◌>>=◌, ◌>>◌, ◌∷◌
+    Bool, List, Option, String, [], any, done, false, filter, filter_map, find, flat_map, get,
+    get_or, is_empty, is_some, length, lift, map, modify, none, not, numbered, only_if, pure, some,
+    true, try_filter, try_map, undecided, unwrap_or, when, without, zip, ℕ, if◌then◌else◌, ◌&&◌,
+    ◌++◌, ◌+◌, ◌==◌, ◌>>=◌, ◌>>◌, ◌∷◌
 use RattleReference.Traits.Solving
 from RattleReference.Types use
-    Ty, array_ty, has_head, inner_tuples, of_dyn, of_named, parts, shape, slice_ty, tuple_of, unit
+    Bound, Ty, array_ty, has_head, head, inner_tuples, leaf, of_dyn, of_named, of_scalar, of_trait,
+    parts, shape, slice_ty, tuple_of, unit
 from RattleReference.Typing.Tree use Expr, type_of
 
 abbrev pub callee_of : Id → (arguments : List Ty) → Build Code.Callee
@@ -84,10 +88,33 @@ check_sized trait self = do
   when (has_head of_dyn self && trait == lang (← all_items) "fn_once")
       (undecided "a `dyn` inherits `FnOnce`")
 
+-- `mem::discriminant`, which is the one function that `IsEnum` bounds. MIR can't read the variant of a type
+-- parameter, so each call reads it where the enum is known (as the compiler's elaborate/src/walk/variants.rt
+-- does), and the function's own body, an `abort()`, never runs.
+abbrev reads_variant : Items → (function : Id) → Bool
+reads_variant items id =
+    let is_enum = lang items "is_enum" in
+    not (is_enum == 0)
+    && any (λ (bound : Bound). elim (head bound) [ of_trait it ↦ it == is_enum | _ ↦ false ])
+      (item items id).generics.bounds
+
+abbrev u64 : Ty
+u64 = leaf (of_scalar (Mir.int Mir.u64))
+
 mod _ ⦃inner : Elaborator⦄ where
+  -- `mem::discriminant(reference)`: a `Discriminant` of the bits of the variant's discriminant, in two's
+  -- complement, as `core::patterns::discriminant_with` makes it.
+  abbrev read_variant : Ty → List Expr → DropScope → Build Variable
+  read_variant τ [ operand ] scope = do
+    reference ← as_operand scope ordinary operand
+    bits ← discriminant_as u64 (deref_place reference)
+    marker ← field_types τ 0 >>= λ fields. aggregate (get_or fields 1 unit) 0 []
+    aggregate τ 0 [ bits, marker ]
+  read_variant _ _ _ = undecided "`mem::discriminant` with other than one argument"
+
   -- A `pin` argument stays where it is, and a `Box<dyn FnOnce()>` already has an address.
-  abbrev pub call_item : Ty → Id → List Ty → List Expr → DropScope → Build Variable
-  call_item τ id arguments operands scope = do
+  abbrev call_plain : Ty → Id → List Ty → List Expr → DropScope → Build Variable
+  call_plain τ id arguments operands scope = do
     items ← all_items
     check_sized (item items id).parent (get_or arguments 0 unit)
     let is_boxed =
@@ -101,6 +128,11 @@ mod _ ⦃inner : Elaborator⦄ where
     values ← try_map (zip accesses waiting) λ (access, place). pass access place
     emit_call τ (← callee_of id arguments) values
 
+  abbrev pub call_item : Ty → Id → List Ty → List Expr → DropScope → Build Variable
+  call_item τ id arguments operands scope = all_items >>= λ items.
+      if reads_variant items id then read_variant τ operands scope
+      else call_plain τ id arguments operands scope
+
   abbrev pub call_pointer : Ty → (pointer : Expr) → List Expr → DropScope → Build Variable
   call_pointer τ pointer operands scope = do
     waiting ← as_operand scope ordinary pointer
```

## Not covered

- `discriminant` used as a function value (`map(discriminant)`,
  `let f: fn(&T) -> Discriminant<T> = discriminant;`) or in a `const` initializer. The fix only changes
  direct calls in `call_item`, so these are left as they were (not tested here; they would still name
  the function whose body is `abort()`). `tests/language/tags/discriminants/main.rt` (the std test, not
  `proved`) has both, at lines 65, 119 and 121, so it needs more front-end work.
- The real compiler is not changed; it already expands the call.

## How it was found

While porting Rattle to arm64 macOS (fork: https://github.com/punnerud/rattle-mpe/tree/arm64-macos), the
test ladder built `tests/language/tags/discriminants/proved` with stage0 and an arm64 backend, and it
exited 132. The MIR that stage0's front end makes, which the backends share, already calls core's
`abort()` body at each `discriminant(..)`, so the fault is not in the backend. The runs above check the
same on x86-64 Linux with stage0's default backend.
