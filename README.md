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

## Install

You need **Python 3.10 or newer** and **llvmlite 0.49 or newer** (tested with
0.49.0 and 0.50.0; 0.44.0 does *not* work — it fails with
`'ModulePassManager' object has no attribute 'add_sroa_pass'`). Linux x86-64 is
the supported platform.

The repository *is* the `my_compiler` package, so pick one of these two ways.

### 1. Install it (recommended)

```sh
git clone https://github.com/Malk-Aldawsari/meem-compiler.git
cd meem-compiler
python3 -m venv .venv
. .venv/bin/activate
pip install .                 # pulls llvmlite, installs the `meem` command
meem --self-test              # should print: the self-check passed
```

Then:

```sh
meem program.me               # compile and run
meem build program.me -o prog # build an executable
meem --help
```

### 2. Run from the source tree without installing

`python -m my_compiler` needs the package to be *named* `my_compiler`, so clone
it under that name and run from the directory **above** it:

```sh
git clone https://github.com/Malk-Aldawsari/meem-compiler.git my_compiler
python3 -m venv .venv
. .venv/bin/activate
pip install "llvmlite>=0.49"
python -m my_compiler my_compiler/examples/memory/2_append.me
```

Cloning under the default name `meem-compiler` and running
`python -m my_compiler` gives `No module named my_compiler`; that is the reason
for the rename.

### Notes

- `meem build` works out of the box and produces a dynamically linked
  executable. For a **static** build with musl and the mold linker, fetch the
  toolchain first: `scripts/fetch-toolchain.sh` (see
  [docs/build.md](docs/build.md)).
- A release archive (`meem-<version>-linux-x86_64.tar.xz`) is self-contained:
  no Python and no llvmlite needed on the machine, only glibc 2.35 or newer.

## Documentation

- [The reference handbook](docs/handbook/README.md) — the single source of truth
  for the language (in Arabic).
- [Release notes](docs/) — `docs/release-<version>.md` per release.
- [docs/cli.md](docs/cli.md) — the command line, and
  [docs/tools-contract.md](docs/tools-contract.md) — the contract for editors
  and other tools.

## Tests

From the directory above a clone named `my_compiler` (see install option 2):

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
