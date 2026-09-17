# Compiler variable locations, version 1

Both compilers emit machine-readable comments in generated assembly:

```
;@var 1 function_name variable_name fp -3
;@var 1 function_name variable_name reg 19
```

The final fields describe a word at a negative frame-pointer byte offset
(in this machine, trytes), or architectural register r19..r26. Parameters and
function-scoped locals are included. Comments do not affect executable layout;
the generated assembly must match the executable and its version-2 source map.

The debugger resolves the current function through that map. Locations describe
storage, not definite assignment: stop after the declaration has executed and
outside the function prologue/epilogue. Optimized register locals remain in
their declared registers while in that function; callers' saved frames and
global/aggregate type inspection are not described by this format.

Load the matching map with `m app.map`, and compiler output with `a .next.tasm`.
`f helper.t27 4` sets a one-shot breakpoint at the first mapped instruction for
that exact path and line; `v answer` prints its current stored value. `n` steps
out of the current source range with a 10,000-instruction limit. Paths must match
the compiler input names. Missing lines and malformed maps are rejected.
