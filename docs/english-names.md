# English names chosen outside the specification

`.specs/english-syntax.md` is the authority. It fixes the keywords, the types, the constants,
the builtins, the standard traits, and `collections`. Rule 8 leaves the rest to this agent:
**the standard-library modules, their members, and the builtin error names.** This file is the
complete record of those choices, with the reason where a choice was not obvious.

The rules followed (rule 6): types, traits, enums and error names in **PascalCase**; modules,
functions and fields in **snake_case**; words a Python, Rust or Zig programmer already knows.

## Decisions that needed a judgement call

| Arabic | English | Why |
|---|---|---|
| `os` (module) | `os` | `system` is taken by the allocator constant (`system`) in the specification, and two different things must not share one name. `os` is what a Python programmer reaches for. |
| `fs` (module) | `fs` | `std::fs` in Rust and `std.fs` in Zig; `files` reads like a plural variable. |
| `path` (module) | `path` | `os.path` in Python, `std::path` in Rust. Singular, because it is a namespace, not a collection. |
| `random` (module) | `random` | Python's name. |
| `random.randint` | `random.randint` | Python's `random.randint`, and it returns an integer in an inclusive range exactly as Python does. |
| `random.float` | `random.float` | `random.random()` would repeat the module's own name; Zig calls it `float`. |
| `os.last_error` | `os.last_error` | It reports the last system error, so the name says that; `errno` is already a builtin. |
| `os.now` / `os.time` / `os.monotonic` | `os.now` / `os.time` / `os.monotonic` | `now` returns the broken-down local time, `time` the seconds since 1970, `monotonic` the steady clock. |
| `fs.read_line` | `fs.read_line` | Same word as the `read_line` builtin, but qualified by its module, so no name is shadowed. |
| `owned_str` (extern type) | `owned_str` | It is the C-side owned string; `owned` says who frees it. |
| `math.format_float` / `format_int` | `math.format_float` / `math.format_int` | `format` alone would not say which it formats. |
| `abs` / `abs_int` | `abs` / `abs_int` | Two functions, one per type, as in the Arabic. |
| standard errors | `error.NotFound`, … | PascalCase per rule 6, with the names of `std::io::ErrorKind` in Rust where they match. |

### Standard library modules

| Arabic (0.17) | English (0.18) |
|---|---|
| `math` | `math` |
| `os` | `os` |
| `fs` | `fs` |
| `random` | `random` |
| `path` | `path` |
| `collections` | `collections` |

### Builtin error names

`error.NotFound` and the rest keep their order, so the exit code of each error does not change.

| Arabic (0.17) | English (0.18) |
|---|---|
| `NotFound` | `NotFound` |
| `PermissionDenied` | `PermissionDenied` |
| `AlreadyExists` | `AlreadyExists` |
| `NotAFile` | `NotAFile` |
| `NotADirectory` | `NotADirectory` |
| `NotText` | `NotText` |
| `TooLarge` | `TooLarge` |
| `InvalidFormat` | `InvalidFormat` |
| `OutOfRange` | `OutOfRange` |
| `OutOfMemory` | `OutOfMemory` |
| `SystemFailure` | `SystemFailure` |

### Standard traits and their methods

The trait names are in the specification; `hash` (the `Hashable` method) is not, and becomes `hash`.

| Arabic (0.17) | English (0.18) |
|---|---|
| `Equatable` | `Equatable` |
| `Comparable` | `Comparable` |
| `Hashable` | `Hashable` |
| `Printable` | `Printable` |
| `Numeric` | `Numeric` |
| `hash` | `hash` |

### Standard library members

Grouped by module in the source; here in one table, longest name first as the converter applies them.

| Arabic (0.17) | English (0.18) |
|---|---|
| `pi` | `pi` |
| `e` | `e` |
| `sqrt` | `sqrt` |
| `pow` | `pow` |
| `abs_int` | `abs_int` |
| `abs` | `abs` |
| `floor` | `floor` |
| `ceil` | `ceil` |
| `round_to` | `round_to` |
| `round` | `round` |
| `trunc` | `trunc` |
| `min_int` | `min_int` |
| `max_int` | `max_int` |
| `min` | `min` |
| `max` | `max` |
| `acos` | `acos` |
| `cos` | `cos` |
| `asin` | `asin` |
| `sin` | `sin` |
| `atan2` | `atan2` |
| `atan` | `atan` |
| `tan` | `tan` |
| `to_radians` | `to_radians` |
| `to_degrees` | `to_degrees` |
| `log10` | `log10` |
| `log2` | `log2` |
| `log` | `log` |
| `exp` | `exp` |
| `gcd` | `gcd` |
| `lcm` | `lcm` |
| `is_nan` | `is_nan` |
| `is_inf` | `is_inf` |
| `format_int` | `format_int` |
| `format_float` | `format_float` |
| `DateTime` | `DateTime` |
| `year` | `year` |
| `month` | `month` |
| `day` | `day` |
| `hour` | `hour` |
| `minute` | `minute` |
| `second` | `second` |
| `args` | `args` |
| `env` | `env` |
| `exit` | `exit` |
| `time` | `time` |
| `monotonic` | `monotonic` |
| `now` | `now` |
| `format_date` | `format_date` |
| `sleep` | `sleep` |
| `last_error` | `last_error` |
| `Reader` | `Reader` |
| `Writer` | `Writer` |
| `read_file_bytes` | `read_file_bytes` |
| `write_file_bytes` | `write_file_bytes` |
| `read_file` | `read_file` |
| `write_file` | `write_file` |
| `append_file` | `append_file` |
| `file_exists` | `file_exists` |
| `read_lines` | `read_lines` |
| `list_dir` | `list_dir` |
| `create_dir` | `create_dir` |
| `remove_file` | `remove_file` |
| `open_read` | `open_read` |
| `open_write` | `open_write` |
| `open_append` | `open_append` |
| `stdin` | `stdin` |
| `stdout` | `stdout` |
| `stderr` | `stderr` |
| `read_line` | `read_line` |
| `close` | `close` |
| `write_line` | `write_line` |
| `write` | `write` |
| `flush` | `flush` |
| `read_bytes` | `read_bytes` |
| `write_bytes` | `write_bytes` |
| `seek` | `seek` |
| `position` | `position` |
| `seed` | `seed` |
| `randint` | `randint` |
| `float` | `float` |
| `join` | `join` |
| `file_name` | `file_name` |
| `dir_name` | `dir_name` |
| `extension` | `extension` |
| `stack_of` | `stack_of` |
| `queue_of` | `queue_of` |
| `set_of` | `set_of` |
| `Stack` | `Stack` |
| `Queue` | `Queue` |
| `Set` | `Set` |
| `push_back` | `push_back` |
| `push` | `push` |
| `pop_front` | `pop_front` |
| `pop` | `pop` |
| `top` | `top` |
| `stack_len` | `stack_len` |
| `free_stack` | `free_stack` |
| `queue_len` | `queue_len` |
| `free_queue` | `free_queue` |
| `set_add` | `set_add` |
| `set_has` | `set_has` |
| `set_remove` | `set_remove` |
| `set_len` | `set_len` |
| `free_set` | `free_set` |

## Names the specification already fixes

Keywords, types, constants and builtins are **not** repeated here: they are in
`.specs/english-syntax.md`, and `scripts/ar2en.py` holds exactly the same tables (KEYWORDS, TYPES, CONSTANTS, BUILTINS).

## Identifiers inside a program

Identifiers are ASCII in 0.18 (rule 4). `scripts/ar2en.py` transliterates an Arabic
identifier letter by letter (`total` -> `mjmwa`), which is correct but rarely pretty: the
tool reports every identifier it transliterated so a human can rename it. Every identifier
in this repository's own tests, examples and standard library was renamed by hand to a real
English word; transliteration is there for other people's code.
