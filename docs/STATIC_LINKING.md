# Static linking study

T27 still builds each executable as a single compilation unit. The
[`.tobj` entry](../spec/formats.toml) remains reserved. This document
describes a measurement and a proposed contract for a future experiment.
There is no new file format, command, ABI or loader requirement.

## What can already be reused

Run [bench_codegen.py](../tools/bench_codegen.py) with the project
interpreter. The report covers the bodies emitted from `sw/ulib` and
`sw/wlib`. The first occurrence of a source path and function name is
the template. For each subsequent occurrence the benchmark compares
the reference sites, their targets and the actual executable bytes.

* A target inside the body is identified by its tryte offset from entry.
* A pooled literal is identified by its contents. The compiler can give
  it a different number in each executable.
* Other targets must agree by symbol name, even if their addresses match.
* The benchmark writes the new absolute addresses into a copy of the
  template using the ISA's L-format immediate field. All remaining bytes
  must already match. Local relative branches move with the body.

The `linkage` report counts instructions in whole functions classified as
`first`, `identical`, `relocated` or `different`. The opcode counters count
only changed address fields in successful comparisons. Input order
chooses the first template. No generated file is modified.

Across the 73 system targets at `984b49c`, the first copies accounted for
14,248 instructions. Of the repeats, 993 matched unchanged and 188,353
matched after 12,391 LDI, 7,026 JAL and 7,888 JMP address changes. No
other bytes differed. This comparison uses the final program's layout
and symbol table. It measures reuse potential after assembly. It cannot
establish that an arbitrary future input is compatible before compilation.

Static linking would still place each reachable body in every program
that uses it. The current compiler already drops unreachable functions
and data from closed programs. A linker would primarily target repeated
build work. Sharing resident pages or disk blocks is a separate problem.

## Proposed contract for an in-memory prototype

1. **Inputs.** Keep the manifest's ordered sources. Record the target ISA,
   ABI, feature requirements, compiler version and code generation options.
   Validate all incoming constant values, record layouts, type bindings,
   global shapes and call signatures used by a fragment. Include negative
   lookups. A mismatch requires regeneration. Preserve diagnostics even
   for unreachable declarations.
2. **Sections.** Keep a separate code fragment per function and separate
   data fragments for globals and literals. Record alignment, length and
   offsets in trytes. Preserve initializers and zero-filled extents. Never
   merge distinct writable globals. Pool strings and wide words by kind
   and value using the current unit's first occurrence order.
3. **Symbols.** A definition names a section and an offset. Keep compiler
   labels private to the fragment. Resolve named imports against the
   unit's definitions and declared assembly inputs. Reject duplicate
   definitions and unresolved live imports. Preserve the existing entry
   sequence and the compiler's rules for assembly callbacks.
4. **Selection and layout.** Follow references from the same roots as
   `--prune`. Preserve full units when hand-written assembly could refer
   to arbitrary labels. Place retained fragments in source and declaration
   order, independent of worker completion or cache order. Keep the
   existing code, data, pool and trailing assembly order.
5. **Relocations.** Record the site offset, instruction field, target
   symbol or local offset, and signed tryte addend. Resolve L-format
   immediates to absolute tryte addresses. A word containing an address
   needs a full-word relocation. Relative BR3 offsets use the target
   minus the following PC, divided exactly by the ISA word size. Keep
   branches local and relax long branches before freezing a fragment.
   Reject out-of-section sites, misaligned branches and overflowing
   fields. Use the generated ISA tables for widths and field positions.
6. **Debugging and output.** Rebase source lines and function ranges and
   retain variable locations. Emit today's `.texe`, symbol and line files.
   Verify deterministic results across cold, warm and parallel builds.

Before adopting an object format, compare total cold and incremental build
times, peak memory and guest rebuild work against the current compiler.
Require identical executable bytes, source locations and debugger behavior,
plus a successful guest self-build. A persistent archive would also need
versioning, validation and independent host and guest implementations.
