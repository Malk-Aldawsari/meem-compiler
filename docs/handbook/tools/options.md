# خيارات سطر الأوامر

**مولَّدة** من `meem --list-options --json` (العقد 2); alshrh in
[../../cli.md](../../cli.md) و[../../tools-contract.md](../../tools-contract.md).

| الخيار | القيمة | النطاق | منذ | الوصف |
|---|---|---|---|---|
| `--check` | — | tool | — | check the file without running it |
| `--fix` | — | tool | — | write a copy in the new forms (file_fixed.meem) beside the original |
| `--json` | — | any | — | structured JSON output for the command it accompanies |
| `--stdin` | — | check | — | read the code from standard input; the named file only sets the name and the import directory |
| `--overlay` | path=file | check | — | the imported file 'path' is read from 'file' (a copy not yet saved) |
| `--strict` | — | run | — | every warning is an error that stops the run (except advisory warnings) |
| `--warn-unproven` | — | run | 0.17.0 | show what the compiler cannot prove (no evidence of a free, may be used before assignment, how many generic instances): outside the default mode (my_compiler/warning_policy.py) |
| `--strict-memory` | — | run | 0.17.0 | memory level two: every allocation needs a proven free in the same unit. The default for the standard library only, and optional for a user program |
| `--debug-mem` | fail | run | — | the tracker and a report of what was never freed at the end (the tracker alone is the default in a direct run since 0.10.0); and --debug-mem=fail (since 0.13.0): whatever is left at exit fails the run with code 4 |
| `--release` | — | run | 0.10.0 | no memory tracker: faster and lighter, and use after free is undefined behaviour (the default with build) |
| `--fast` | — | run | 0.12.0 | a fast build: no tracker, overflow wraps (defined), and no bounds checks when indexing lists and arrays (indexing outside them is undefined behaviour) |
| `--check-overflow` | — | run | — | accepted for compatibility and does nothing (overflow checking is on by default) |
| `--no-ffi` | — | run | — | reject any 'extern' declaration outside the standard library |
| `--no-default-allocator` | — | run | 0.7.0 | no_default mode for the whole program except the standard library: every allocation names its allocator |
| `--no-system` | — | run | 0.7.0 | reject importing the fs and os modules in a user program (no files, no environment, no arguments), for the playground |
| `--no-unsafe` | — | run | 0.7.0 | reject the 'danger' region (the low-level layer) outside the standard library, for the playground |
| `--emit-ir` | file | run | — | save the LLVM IR in the named file, or beside the source with a .ll extension |
| `--full-buffered` | — | run | — | do not flush the output on every line when it goes to a file or a pipe |
| `--debug` | — | run | — | debugging: the memory tracker (since 0.10.0, which is what build needs), and full details on an internal compiler error |
| `--` | args... | run | 0.5.1 | what follows are the program's own arguments (os.args), not compiler options |
| `-o` | out | build | 0.5.0 | the output file's name |
| `-O` | — | build | 0.5.2 | accepted for compatibility and does nothing: a build is optimized (O2) by default since 0.6.0 |
| `-O0` | — | build | 0.6.0 | build with no O2 optimization: faster to build and slower to run (the same light optimization as a direct run) |
| `--cpu=native` | — | build | 0.6.0 | this machine's processor instructions: faster, and the file may not run on an older processor (for a local build) |
| `--static` | — | build | 0.5.0 | static linking: a file with no dependency |
| `--dynamic` | — | build | 0.5.0 | dynamic linking against the system C library |
| `--emit-obj` | — | build | 0.5.0 | stop at the object file without linking |
| `--target` | target | build | 0.5.0 | build for another target (x86_64-linux-musl, x86_64-linux-gnu) |
| `--link-arg` | arg | build | 0.5.0 | an extra argument for the linker |
| `--version` | — | tool | — | the version number |
| `--help` | — | tool | — | the help |
| `--self-test` | — | tool | 0.4.0 | a quick self-check of the installation |
| `--list-keywords` | — | tool | — | the language's keywords, types, constants, builtins and operators |
| `--list-types` | — | tool | — | the types, their forms, and the types allowed in extern signatures |
| `--list-modules` | — | tool | — | the modules 'import' can find from the file's directory or the current one |
| `--list-module` | — | tool | — | a module's interface: its functions, structs and constants with their signatures and doc comments (the name or the path is a positional argument) |
| `--list-options` | — | tool | 0.5.2 | these command-line options, with what each takes and when it was added |
