# Using T27

This is for sitting down at the machine. Nothing here is about building it.

## Turning it on

```
python do.py boot
```

You get a prompt:

```
T27. `help` for what there is.
$
```

The disk stays in the drive between sessions: a file you write now is there
next time. `python do.py boot --fresh` throws that away and starts again from
the image the build produced.

`python do.py run sw/kernel` also boots the system, but with a fresh disk every
time and no writing back. That is what the tests use.

## The prompt

Type a program's name and it runs. `ls` shows what there is:

```
$ ls
run  4374    cat
run  4617    cp
run  4131    crash
run  4131    echo
run  4131    ls
run  4374    ps
run  4131    rm
run  5589    sh
```

`run` in the first column means the file is a program. The number is its size
in words.

Three things the shell does itself rather than running a program for:

| | |
|---|---|
| `help` | the short version of this page |
| `exit` | stop, and turn the machine off |
| `kill <pid>` | end a process |

Everything else is a program name followed by its arguments.

## Files

There is one directory and no paths — a file is a name.

```
$ echo the disk remembers > note
$ cat note
the disk remembers
$ cp note second
$ rm note
$ cat note
cat: note: no such file
[1]
```

`> name` sends a program's output to a file instead of the screen. It replaces
whatever was in that file; there is no way to append yet.

`[1]` is an exit status. The shell only prints one when it is not zero, so
silence means it worked.

| | |
|---|---|
| `cat <file>...` | show a file |
| `cp <from> <to>` | copy one |
| `rm <file>...` | remove one. Programs are refused |
| `echo <words>` | print its arguments |

## Processes

`ps` shows what is running:

```
$ ps
pid  state  name
0    wait   sh
1    ready  ps
```

| state | |
|---|---|
| `ready` | running, or waiting only for its turn |
| `input` | blocked until somebody types |
| `wait` | blocked until another process ends |
| `done` | finished, and nobody has collected its status yet |

A trailing `&` starts a program without waiting for it:

```
$ echo one &
one
[1]
[1 done]
```

`one` arrives before the pid does, which is the point: the two were running at
the same time. The shell collects the finished job at the next prompt.
`kill 1` ends it early.

Eight processes can exist at once, the shell among them.

## When a program misbehaves

Nothing a program does can take the machine down. `crash` reaches for memory
that was never given to it:

```
$ crash
about to touch what is not mine
kernel: crash died: bad address
[-1]
```

The hardware faults, the kernel ends that process and says why, and the prompt
comes back.

## Feeding it a script

Anything piped in is typed at the shell, and the shell stops when the input
runs out:

```
printf 'echo hello > greeting\ncat greeting\n' | python do.py run sw/kernel
```

This is how the conformance suite drives the whole system, so it behaves
exactly the way it does when a person is at the keyboard.

## What is not here yet

Enough that it is worth being exact about. All of it is E7 in `ROADMAP.md`.

**Files.** One directory: no subdirectories, no paths, no `.` or `..`, and no
working directory to be in. A file is read from its start or written from its
start — there is no append, no seek, and no truncate. Nothing can be renamed.
Nothing carries a date, although the machine has had a clock since E2. There is
no way to ask how much room is left. If the power goes out between two writes,
the disk is quietly wrong and nothing will tell you.

**Programs talking to each other.** No pipes. `> file` is the only redirection
— no `<`, no `>>`, and no way to send errors somewhere separate. Redirection is
something the shell arranges when it starts a program, not a thing a program
holds, which is why a pipe cannot be expressed at all yet.

**Room.** Eight processes and eight open files, for the whole machine.

**Writing.** No editor. `echo ... > file` is how a file gets written, which is
not a way to write a file.
