# Meem (ميم)

Meem is a small, statically typed, ahead-of-time compiled programming language
with manual memory management. The compiler is written in Python and emits LLVM
IR through llvmlite; `meem build` links a static executable with mold and musl.
Keywords, types, the standard library and every compiler message are English,
and text inside quotes is full UTF-8, so a program can print any language.

```
errors:
    empty

func first(q list[i64]) (i64, error?):
    if len(q) == 0:
        return error.empty
    return q[0], nil

n, err = first([7, 8])
if err != nil:
    n = -1
print(n)
```

Errors are return values that the compiler makes you check: a function that may
fail returns `(T, error?)` (or `error?` alone), and an error that is neither
checked nor dropped with `_` is a compile error.

## Run it

```sh
python -m my_compiler program.me            # compile and run
python -m my_compiler build program.me      # a static executable
python -m my_compiler --help
```

A release archive (`meem-<version>-linux-x86_64.tar.xz`) is self-contained: it
needs no Python on the machine, only glibc 2.35 or newer.

## Documentation

- [The reference handbook](docs/handbook/README.md) — the single source of truth
  for the language (in Arabic).
- [Release notes](docs/) — `docs/release-<version>.md` per release.
- [docs/cli.md](docs/cli.md) — the command line, and
  [docs/tools-contract.md](docs/tools-contract.md) — the contract for editors
  and other tools.

## Tests

```sh
python -m my_compiler.tests                 # the whole suite
UPDATE_GOLDEN=1 python -m my_compiler.tests # after an intended change
scripts/gate.sh <logs-dir>                  # the merge gate (long)
```

## License

Apache License 2.0 — see [LICENSE](LICENSE) and [NOTICE](NOTICE).

The Meem name and logo are trademarks of Malk Aldawsari and are not licensed by
the Apache License; see [TRADEMARKS.md](TRADEMARKS.md). Third-party components
that ship inside a release archive are listed in
[THIRD_PARTY.md](THIRD_PARTY.md).

Contact and permission requests: meemlang@outlook.sa
