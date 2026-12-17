# The T27 language

Hand-written; unlike the generated tables in `docs/`, nothing produces this
file, and everything in it has been checked against `tools/tcomp` rather than
remembered.

A small imperative language, compiled by `tools/tcomp` into `.tasm` that `tas`
assembles. It exists because every alternative assumes bytes. Retargeting Zig,
LLVM or gcc means fighting an eight-bit unit of memory through a compiler that
believes in it everywhere — the same trap `PROJECT.md` §7 describes for QEMU
and §6 for LLVM. Writing one is smaller than winning that fight.

The kernel, the window system and every program on the machine are written in
it, and so is the compiler for it that runs on the machine
(`sw/user/comp`). The two compilers accept the same language and `do.py
compiler` compares what they emit character for character, so anything here is
true of both.

---

## 1. A whole program

```
// greet.t27

const TIMES = 3

var name = "world"

func greet(who, times) {
    var i = 0
    while i < times {
        puts("hello, ")
        puts(who)
        newline()
        i = i + 1
    }
}

func main() {
    greet(name, TIMES)
}
```

`func main()` is what makes a unit a program: the compiler emits the entry
sequence that sets the stack pointer, calls `main`, and halts. A unit without a
`main` is a library, compiled alongside something that supplies its own entry.

`puts` and `newline` are not language features. They come from the runtime that
is compiled in beside the program — §10.

---

## 2. Values

One scalar type, `word`: 27 trits, −3812798742493 to +3812798742493. Arrays are
words, pointers are words, characters are words, booleans are words. There is
nothing else to declare, so `-> word` on a function is the only type annotation
the language has, and it exists to say the function returns something at all.

Memory is addressed in trytes and a word is three of them, so `a[i]` is
`a + i * 3` — which is what indexing compiles to, and what pointer arithmetic
has to say by hand.

| literal | | |
|---|---|---|
| `42`, `-7` | decimal | a leading `-` is part of the number only where a value cannot already have ended, so `a -7` is subtraction |
| `0t+0-` | trits, most significant first | `+` is 1, `0` is 0, `-` is −1; this one is 8 |
| `'A'`, `'\n'` | one character, as its code point | escapes: `\n` `\t` `\r` `\0` `\\` `\"` `\'` |
| `"text"` | a string: one word per character, zero-terminated | the expression is its **address** |

There is no character type and no byte: text is one word per character
throughout the system, and a file of binary is one word per byte.

---

## 3. Declarations

Only at the top level. Functions do not nest.

| | |
|---|---|
| `const N = 6` | a compile-time constant; the only thing usable as an array size |
| `var x` | a global word, zero |
| `var x = -5` | a global word with a constant value |
| `var a[16]` | a global array, zero-filled |
| `var a[4] = { 1, 2, 3, 4 }` | with initial values |
| `var a = { 1, 2, 3 }` | size taken from the list |
| `var s = "text"` | a string, with its zero |
| `func f(a, b) -> word { }` | at most six parameters, per `spec/abi.toml` |
| `extern func f` / `extern var v` | a name defined in hand-written assembly |
| `record Pair { left, right }` | a contiguous layout of named word fields |
| `var p:Pair` / `var rows[9]:Pair` | zero-filled record storage, global or local |
| `func f(p:Pair)` / `let p:Pair = address` | a pointer with a declared record layout |

Records and typed globals must be declared before field access uses them;
layouts are shared across source files in compilation order. `p.left` accesses
a field, `rows[i].right` indexes by the record stride, and `sizeof(Pair)` is
the number of **words** in its layout (multiply by three for an address stride).
Fields currently hold words, including pointers; nested layouts and record
values passed or returned by copy are not supported. Typed pointer declarations
are explicit assertions about the pointed-to layout, not memory-safety checks.
Unknown types, unknown fields, empty layouts and duplicate fields are rejected.

**Global initialisers are constant expressions, not code.** `var x = f()` is an
error; anything computed belongs in a function. A constant expression is
literals, constants declared earlier, and `+`, `-` and `*` — no division, no
parentheses, no calls. `const A = (1 + 2) * 3` does not compile.

**`extern` names are labels, so the name is an address.** `extern var heap_end`
followed by `heap_end` gives you where it is, not what is in it; read the word
with `@heap_end`. (Assigning — `heap_end = 0` — writes the word there, which is
the one place the language is inconsistent about this.)

Names are visible across the whole unit and functions may be called before they
are declared, so nothing needs forward declaration. `extern` is only for names
that live in assembly.

A file may begin with `module name` (optionally followed by a semicolon). All
its top-level declarations belong to that namespace. Refer to members explicitly
as `name::member`, including from within the module; locals remain unqualified.
Several files may share a module, and separate modules may reuse member names.
Record type annotations may abbreviate a layout from their own module. A module
does not load files: the compilation source list, or the guest build manifest,
still supplies dependencies. All members are public. Namespaces use dotted
assembly labels, so assembly references must use `name.member`.

---

## 4. Scope, and the rules that come with having none

- **A unit is every file compiled together.** All top-level names are visible in
  all of them, in any order.
- **`const` is the exception**, because an array size has to be known while the
  file is being parsed: a constant must be declared *before* the array that uses
  it, in the same file or an earlier one. Files are compiled in alphabetical
  order, which is why programs here have an `a_state.t27` holding the constants
  and the globals that need them.
- **There is no block scoping and no shadowing.** A name may be bound once per
  function — parameters included — and a second `let` or `var` of the same name
  is an error, even in a different block. It used to be silently miscompiled,
  which is why it is now refused.
- **A local shadows a global** of the same name for the whole function.
- Locals live in the frame, except that the compiler puts the most-used few in
  callee-saved registers; taking the address of one keeps it in the frame.

---

## 5. Statements

```
let x = 1                     // fixed: reassigning is an error
var y = 1                     // reassignable
y = y + 1
a[i] = v                      // element
@p = v                        // the word at an address

if a < b { } else if c { } else { }
while a < b { break  continue }
return                        // or `return value`
{ }                           // a bare block
asm "rdsys t0, SCRATCH"       // raw assembly, for what the language cannot say
```

Semicolons are accepted and never required. Newlines mean nothing to the
parser; two statements may share a line. Conditions take no parentheses and
bodies take mandatory braces.

**Local arrays live in the current stack frame.** `var a[4]` reserves four
words and zeroes them whenever execution reaches the declaration. Each recursive
call has separate storage. Sizes are positive compile-time constants; total
frame storage including saved registers is limited to 88,560 words. The process
stack limit still applies. An array name (including `[1]`) evaluates to its
address; assign to its elements, not its name. Its address must not outlive the
call. Local arrays do not accept an initializer; use element assignments.

**Assignment is a statement, not an expression.** `a = b = c` does not parse,
and neither does `if (x = f())`. There is no `+=`, no `++`, and no `?:`.

**The only loop is `while`.** No `for`, no `do`, no `switch`.

`asm "..."` emits its lines as they are — a multi-line string is a run of
instructions. `a0` holds whatever was last computed; `t0` and `t1` are scratch.
It is an escape hatch, and there is exactly one use of it in the whole system:
the five instructions at the end of the kernel's scheduler that hand a process
the processor, which end in `TRET` and never return.

---

## 6. `branch` — the one construct that exists because of the radix

```
branch x {
    neg:  puts("below")
    zero: puts("exactly")
    pos:  puts("above")
}
```

One `BR3`. Not a comparison and a jump, not a chain of tests, and no flags
register anywhere: the instruction reads the sign of the value and goes to one
of three places. Arms may appear in any order and any may be omitted — a
missing arm falls through to whatever follows, which makes a one-armed
`branch x { neg: return -x }` the natural way to write `abs`.

Ordinary `if` also compiles through `CMP` and `BR3`; `branch` is for when three
outcomes are what you actually mean.

---

## 7. Operators

Loosest first. Everything is left-associative, and comparisons do not chain:
`1 < 2 < 3` parses as `(1 < 2) < 3`, which is `1 < 3`, which is 1.

| | |
|---|---|
| `\|\|` | short-circuit or |
| `&&` | short-circuit and |
| `== != < <= > >=` | yield 1 or 0 |
| `min max consensus any tmul` | tritwise, one instruction each |
| `+ -` | |
| `* / %` | |
| `<< >>` | shift by trits |
| `- ! & @` | unary, tighter than all of the above |
| `f(x)` `a[i]` | tightest |

Two of those rows are where people get caught, so they are worth saying out
loud:

- **The tritwise operators bind looser than `+`.** `1 + 2 max 5` is
  `(1 + 2) max 5`.
- **The shifts bind tighter than `*` and `-`.** `4 - 1 << 1` is `4 - (1 << 1)`,
  which is 1.

`min`, `max`, `consensus`, `any` and `tmul` are **tritwise**, not arithmetic:
`2 max 5` is 11, because it is the larger of the two trits in each place. They
are spelled as words because there is no traditional punctuation to borrow and
invented symbols would read worse — and because they are reserved words, `max`
and `any` are not available as variable names.

`<<` and `>>` shift by *trits*, which is multiplying or dividing by a power of
three; there is one shift instruction and `>>` is it with a negated amount.
`8 >> 1` is 3, because dividing rounds to nearest.

`&x` is the address of a global, a local or an array element. `@p` is the word
at `p`, and `@p = v` writes it. Dereference is spelled `@` rather than `*`
because with no declared pointer types `*p` could not be told from
multiplication.

`!x` is 1 when `x` is zero and 0 otherwise. Any non-zero value is true.

---

## 8. What the arithmetic will do to you

`DIV` rounds to nearest and `REM` is **centred on zero**, so a remainder
carries whatever sign makes it small. All of these are what the machine
actually prints:

```
5 / 2     ==   3        // to nearest, not toward zero
-5 / 2    ==  -3
5 % 3     ==  -1        // not 2
-5 % 3    ==   1
7 % 2     ==  -1        // so `n % 2 == 0` still tests evenness, but
                        // `n % 2 == 1` never matches anything
```

This is not a quirk to route around; it is what an odd, symmetric radix does,
and it is usually the *better* remainder — `|r| <= |divisor| / 2` always. But
almost every algorithm written on a binary machine quietly assumes a
non-negative remainder. Euclid's algorithm still terminates and still finds the
right divisor, but the answer can come out negative. Digit-extraction loops need
to borrow from the quotient. Check any code that touches `%`.

When what you want is the floor division a binary machine would have given you,
the user runtime has it:

```
divide(a, b)      // floor, so divide(-5, 2) is -3 and divide(5, 2) is 2
modulo(a, b)      // the matching remainder, never negative for positive b
```

Anything that indexes, packs or lays out — pixels, sectors, columns of text —
wants those two rather than `/` and `%`. They are in `sw/ulib/urt.t27`, so
programs under `sw/user` and `sw/app` have them.

---

## 9. Talking to the machine

Three intrinsics, which no sequence of ordinary expressions could express:

```
syscall(SYS_WRITE, fd, buffer, count)     // number must be a constant, ≤ 6 args
sysread(CAUSE)                            // a system register
syswrite(IE, 1)
```

Every name in `spec/` that the assembler knows is also a constant here — device
addresses, system call numbers, register numbers, trap causes, key codes. That
is what keeps `CLAUDE.md`'s rule (no MMIO address or opcode as a literal
outside `spec/`) satisfiable in a high-level language: write `@KBD_EVENT`, not
a number. The names are in `docs/DEVICES.md`, `docs/SYSCALLS.md` and
`docs/TRAPS.md`.

The calling convention is `spec/abi.toml`: arguments in `a0`–`a5`, result in
`a0`, `ra` and `fp` saved by the callee, the stack growing down. Six arguments
is a hard limit in both directions — there is no spill to the stack.

---

## 10. What a program is compiled with

There is no linker. A program is a directory of `.t27` files (and optionally
`.tasm`), compiled as one unit together with one of three runtimes, chosen by
where the directory is:

| the program lives in | it gets | which means |
|---|---|---|
| `sw/user/<name>/` | `sw/ulib` | user mode: the console and the disk through system calls |
| `sw/app/<name>/` | `sw/wlib` and `sw/ulib` | the above plus windows, widgets and drawing |
| anywhere else | `sw/lib` | kernel mode: writes to the devices directly |

`sw/ulib/urt.t27` is a hundred functions: files, processes, the clipboard,
windows, text, the network, `alloc`. `sw/wlib` is the widget toolkit.
`sw/lib/rt.t27` is eight functions and exists so that a standalone experiment
can print something.

`alloc(trytes)` bumps a pointer and returns it; `free` accepts an address and
does nothing. The *interface* is worth fixing early; a free list built now
would be built against guesses. There is no garbage collection, and the stack
is a fixed slab — deep recursion runs off the bottom of it and the damage looks
like anything at all.

---

## 11. Building and running

```
python do.py run sw/hello           # a standalone program, on the terminal
python do.py boot --screen          # the whole system, with sw/user and sw/app in it
python -m tcomp greet.t27 -o greet.tasm     # just the assembly, to read
```

A program under `sw/user` or `sw/app` is installed on the disk by any build of
`sw/kernel` and started by name from the shell. Anything else — `sw/hello`,
`sw/gcd`, a scratch directory — is standalone and runs with `do.py run`.

### Removing unused code and data

For a complete program entered only through `main`, use `comp --prune` on
the guest or `python -m tcomp --prune` on the host. Give the compiler all
language sources together. Keep the default when another assembly file
calls into the program or references any of its data by name or address.

Both compilers check every function before following calls from `main`.
They retain reachable functions in declaration order, including recursive
groups, and remove the other bodies and their local debug records before
branch relaxation. They retain globals used by those functions, including
stores and address-taking, and keep shared strings and wide constants if
any reachable function uses them. Literal labels stay in their original
order and can have gaps. Do not assume independent globals are adjacent.
Units without `main` and units containing inline assembly keep all code
and data.

`do.py` selects this mode for user and desktop programs whose assembly
inputs are limited to runtime storage, the assembler and compiler tables,
and debug trap instructions. Additional assembly files disable it. Keep
those four inputs free of references to language functions or remove the
affected path from `closed_program`. The same restriction applies to data.

Errors name the file and the line:

```
tcomp: sw/app/paint/d_bars.t27:111: i is already a local in this function
```

The compiler plants `.line` directives, so the debugger stops in the `.t27`
file rather than in the generated assembly:

```
(t27) break gcd.t27:26
(t27) run
  breakpoint 0 at .endwhile6 (19839)  gcd.t27:26  (step 1052)
```

`sw/lang/lang.t27` is the conformance test for the language itself —
recursion, arrays, pointers, the tritwise operators, `branch` — and is the
place to look for a worked example of anything here.

---

## 12. What the language does not have

Deliberately, and worth knowing before writing rather than after:

- No nested records, unions, or record values copied by assignment.
- No function pointers. A call names a function at compile time. Dispatch is a
  number and an `if`, or a table of numbers.
- No import statements or private module members.
- No floating point or unsigned arithmetic. `sizeof` accepts record layouts only.
- No block scoping, no shadowing, no re-declaration.
- No compound assignment, no increment, no conditional expression, no
  assignment inside an expression.
- No `for`, `do`, `switch`, or `goto`.
- No string type beyond a zero-terminated array of words, and no operator that
  works on one.
- No varargs.
- Return statements must match the function's result annotation, and a void
  function cannot be used as a value. Exhaustive control-flow return analysis
  is not performed; assembly bodies and fallthrough remain the author's responsibility.

Argument counts, duplicate top-level declarations, local-name capacity and
frame size are checked. `let` is fixed, and assigning to an array name is refused.

---

## 13. Explicit layouts

Existing code also uses the following two representations. Named records are
available for new ordinary data structures; explicit offsets remain appropriate
for layouts defined by the hardware and file-format specifications.

**A column per field**, when the count is fixed and small. The kernel's process
table is twelve parallel arrays and an index:

```
const NPROC = 27

var proc_state[NPROC]
var proc_parent[NPROC]
var proc_name[NPROC]

func kill_children(parent) {
    var slot = 0
    while slot < NPROC {
        if proc_parent[slot] == parent {
            proc_state[slot] = FINISHED
        }
        slot = slot + 1
    }
}
```

Reading `proc_state[slot]` says what it is at the point of use, which a
`p[SLOT_STATE]` does not, and adding a field is one more declaration rather
than a change to every stride in the file.

**A stride and named offsets**, when the rows are allocated at run time or
there are many of them. A saved register context is one block, `REGS` words a
row:

```
const SLOT_EPC = 0
const SLOT_SP  = 2

saved[slot * REGS + SLOT_EPC] = start
```

The same shape with `alloc` gives a growable table: `@(base + (row * FIELDS +
FIELD_NAME) * 3)`. It is worth writing the two or three accessor functions
(`field_of(row)`, `set_field(row, v)`) rather than repeating that expression —
the compiler inlines nothing, but a wrong stride written out forty times is a
bug that moves.

---

## 14. When the compiler says no

Most messages name the file, the line and the thing. Three are worth
translating:

| | |
|---|---|
| `A is not defined`, on a line that assigns to `A` | `A` is a `const`; constants are values, not storage |
| `expected a declaration, found /` | a `const` initialiser tried to divide — only `+`, `-` and `*` are allowed there |
| `expected a name, found max` | `min`, `max`, `any`, `consensus` and `tmul` are operators, and `word`, `neg`, `zero`, `pos`, `asm` and `extern` are keywords: none of them can be a variable |

---

## 15. What compiled code looks like

Single-accumulator with a stack: a binary operation evaluates its left side
into `a0`, pushes it, evaluates its right side, pops the left into `t0`, and
combines. Verbose and obviously correct, with no register allocator in the
usual sense and no optimisation. That is the right trade for a first compiler
on a machine whose own correctness was established only one epoch ago — when
the answer is wrong, the assembly is right there to read.

Four things have been added since, each because a measurement asked for it:

- An operand that is a variable, a constant or a literal is loaded straight
  into the other register instead of going through the stack.
- Multiplying by a power of three is a shift — which is what a shift *is* here,
  and every array access is one.
- The most-used locals of a function live in callee-saved registers, if they
  are used at least four times and their address is never taken.
- A three-way branch reaches 364 words, so an arm that cannot reach goes to a
  jump beside the branch instead, and the jump goes the whole way. Only long
  functions pay for it.

---

## 16. What is still assembly, and why

- `sw/boot/rom.tasm` — runs before anything exists to support it.
- `sw/lib/rt.tasm` — the stack and the heap region, which must exist before
  the first instruction.
- `sw/timer/timer.tasm` — an interrupt handler's save/restore and `TRET`.
- `sw/selftest/selftest.tasm` — deliberately. Its job is to execute every
  instruction in the ISA, including the ones the compiler never emits, so
  rewriting it in the language would defeat the purpose.
- `sw/user/asm/isa.tasm`, `sw/user/comp/spec.tasm` — the tables from `spec/`,
  emitted as data for the assembler and the compiler that run on the machine.
