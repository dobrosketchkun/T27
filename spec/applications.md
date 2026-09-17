# Desktop application manifests, version 1

The guest policy launcher `runapp [--scope /workspace] /system/name [args]`
also accepts `/apps/name`. Paths must have exactly one leaf consisting of
lowercase ASCII letters, decimal digits, underscores and hyphens. Other paths
and traversal spellings are rejected. A manifest is the executable path plus
`.app`. Missing manifests select restricted, offline, private defaults.
Unreadable, oversized or malformed manifests fail closed.

A manifest contains exactly eight whitespace-separated fields, at most 241
words of text (one character per machine word), with optional trailing newline:

```
app 1 offline 486 9 6 private restricted
```

Fields are signature, version, `offline|network`, maximum shared heap pages,
maximum descriptors, maximum shared processes, `private|workspace`, and
`restricted|trusted`. Ceilings are positive decimal integers no greater than
100000, clamped to inherited limits and subject to kernel limits. Unknown or
additional fields are errors. Network is an explicit requested authority;
the launcher cannot grant rights absent from its own inherited authority.

Restricted launches retain only AUTH_SANDBOX plus explicitly requested network
authority. Private data and cwd are `/data/system/name` or `/data/apps/name`;
these namespaces prevent installed names from sharing base-application state.
Workspace manifests can instead use the caller-supplied absolute scope. Root
scope falls back to private storage. The launcher creates private directories
before dropping authority, then applies ceilings before spawning. Arguments
retain their original quoting. The launcher waits and returns the child status.

Network authority also permits read access to the exact root `/resolver` file,
so confined applications use the administrator's network configuration. It does
not permit writing that file or reading other files in the root directory.

Only an exact `/system/name` path may use `trusted`. Its protected system
manifest explicitly identifies desktop administration tools. Trusted launches
retain inherited rights and limits; no elevation occurs. A same-named `/apps`
program never acquires this exception. Shell launches are still administrative
unless the caller explicitly uses `runapp`, `sandbox` or `pkg run`.
