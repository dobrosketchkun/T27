# The T27 Language

Hand-written; unlike the other files in `docs/`, nothing generates this.

A small imperative language, compiled by `tools/tcomp` into `.tasm` that `tas`
assembles. It exists because every alternative assumes bytes. Retargeting Zig,
LLVM or gcc means fighting an eight-bit unit of memory through a compiler that
believes in it everywhere — the same trap `PROJECT.md` §7 describes for QEMU
and §4 of this file describes for gdb. Writing one is smaller than winning that
fight.

## Shape

```
const SIZE = 6

var table[SIZE] = { 5, 3, 8, 1, 9, 2 }
var counter = 0

func gcd(a, b) -> word {
    while b != 0 {
        var t = b
        b = a % b
        a = t
    }
    return abs(a)
}

func main() {
    putnum(gcd(48, 18))
    newline()
}
```

One scalar type, `word` — 27 trits, ±3,812,798,742,493. Arrays are words;
pointers are words; a character is a word. There is nothing else to declare, so
`-> word` on a function is the only type annotation the language has, and it is
there to say the function returns something at all.

## Declarations

| | |
|---|---|
| `const N = 6` | compile-time constant; usable as an array size |
| `var x = 0` | a global word |
| `var a[16]` | a global array, zero-filled |
| `var a[4] = { 1, 2, 3, 4 }` | with initial values |
| `var s = "text"` | a string: one word per character, zero-terminated |
| `func f(a, b) -> word { }` | up to six parameters, per `spec/abi.toml` |
| `extern func f` / `extern var v` | a name defined in assembly |

Every file compiled together forms one unit and every name in it is visible to
every other, so a program and the runtime it uses need no declarations of each
other. `extern` is only for names that live in hand-written assembly.

## Statements

`let` binds, `var` binds mutably — reassigning a `let` is an error rather than a
style note.

```
let x = 1                 // fixed
var y = 1                 // reassignable
y = y + 1

if a < b { } else if c { } else { }
while a < b { break  continue }
return                    // or `return value`
{ }                       // a bare block
asm "wrsys t0, IE"        // raw assembly, for what the language cannot say
```

## `branch` — the one construct that exists because of the radix

```
branch x {
    neg:  puts("below")
    zero: puts("exactly")
    pos:  puts("above")
}
```

One `BR3`. Not a comparison and a jump, not a chain of tests, and no flags
register anywhere: the instruction reads the sign of the value and goes to one
of three places. Arms may appear in any order, and any may be omitted — a
missing arm falls through to whatever follows, which makes a one-armed
`branch x { neg: return -x }` the natural way to write `abs`.

Ordinary `if` also compiles through `CMP` and `BR3`; `branch` is for when three
outcomes are what you actually mean.

## Operators

| | |
|---|---|
| `+ - * / %` | division rounds to nearest, remainder is centred — see below |
| `== != < <= > >=` | yield 1 or 0 |
| `&& \|\|` | short-circuit |
| `! -` | unary |
| `<< >>` | one shift instruction; `>>` negates the amount |
| `min max consensus any tmul` | tritwise, one instruction each |
| `&x` | address of |
| `@p` | the word at `p`; `@p = v` writes it |

Tritwise operators are words rather than punctuation because there is no
traditional spelling to borrow and invented symbols would read worse.

`@` rather than `*` for dereference: with no declared pointer types, `*p` cannot
be told from multiplication.

## What the arithmetic will do to you

`DIV` rounds to nearest and `REM` is **centred on zero**, so a remainder carries
whatever sign makes it small:

```
48 % 18   ==  -6      // not 12
-48 % 18  ==   6
3 % 2     ==  -1      // so `n % 2 == 0` still tests evenness, but
                      // `n % 2 == 1` never matches anything
```

This is not a quirk to route around; it is what an odd, symmetric radix does,
and it is usually the *better* remainder — `|r| <= |divisor| / 2` always. But
almost every algorithm written on a binary machine quietly assumes a
non-negative remainder. Euclid's algorithm still terminates and still finds the
right divisor, but the answer can come out negative. Digit-extraction loops need
to borrow from the quotient. Check any code that touches `%`.

## Memory

`alloc(trytes)` bumps a pointer and returns it. `free` accepts an address and
does nothing: what a kernel needs is not knowable until E4 has page tables, and
a free list built now would be built against guesses. The *interface* is worth
fixing early; the policy is not.

## What compiled code looks like

Single-accumulator with a stack: a binary operation evaluates its left side into
`a0`, pushes it, evaluates its right side, pops the left into `t0`, and
combines. Verbose and obviously correct, with no register allocator and no
optimisation. That is the right trade for a first compiler on a machine whose
own correctness was established only one epoch ago — when the answer is wrong,
the assembly is right there to read.

The compiler plants `.line` directives, so the debugger stops in the `.t27`
file:

```
(t27) break gcd.t27:26
(t27) run
  breakpoint 0 at .endwhile6 (19839)  gcd.t27:26  (step 1052)
```

## What is still assembly, and why

- `sw/boot/rom.tasm` — runs before anything exists to support it.
- `sw/lib/rt.tasm` — the stack and the heap region, which must exist before
  the first instruction.
- `sw/timer/timer.tasm` — an interrupt handler's save/restore and `TRET`.
- `sw/selftest/selftest.tasm` — deliberately. Its job is to execute every
  instruction in the ISA, including the ones the compiler never emits, so
  rewriting it in the language would defeat the purpose.
