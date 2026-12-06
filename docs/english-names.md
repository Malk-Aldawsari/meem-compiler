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
| `نظام` (module) | `os` | `system` is taken by the allocator constant (`system`) in the specification, and two different things must not share one name. `os` is what a Python programmer reaches for. |
| `ملفات` (module) | `fs` | `std::fs` in Rust and `std.fs` in Zig; `files` reads like a plural variable. |
| `مسارات` (module) | `path` | `os.path` in Python, `std::path` in Rust. Singular, because it is a namespace, not a collection. |
| `عشوائي` (module) | `random` | Python's name. |
| `عشوائي.صحيح` | `random.randint` | Python's `random.randint`, and it returns an integer in an inclusive range exactly as Python does. |
| `عشوائي.نسبة` | `random.float` | `random.random()` would repeat the module's own name; Zig calls it `float`. |
| `نظام.خطأ_النظام` | `os.last_error` | It reports the last system error, so the name says that; `errno` is already a builtin. |
| `نظام.التاريخ` / `نظام.الوقت` / `نظام.مؤقت` | `os.now` / `os.time` / `os.monotonic` | `now` returns the broken-down local time, `time` the seconds since 1970, `monotonic` the steady clock. |
| `ملفات.اقرأ_سطر` | `fs.next_line` | It reads the reader's next line (nil at the end). It was `fs.read_line` until 0.19.0, which shadowed the `read_line` builtin. |
| `نص_مملوك` (extern type) | `owned_str` | It is the C-side owned string; `owned` says who frees it. |
| `رياضيات.نسق` / `نسق_عدد` | `math.format_float` / `math.format_int` | `format` alone would not say which it formats. |
| `مطلق` / `مطلق_صحيح` | `abs` / `abs_int` | Two functions, one per type, as in the Arabic. |
| standard errors | `error.NotFound`, … | PascalCase per rule 6, with the names of `std::io::ErrorKind` in Rust where they match. |

### Standard library modules

| Arabic (0.17) | English (0.18) |
|---|---|
| `رياضيات` | `math` |
| `نظام` | `os` |
| `ملفات` | `fs` |
| `عشوائي` | `random` |
| `مسارات` | `path` |
| `مجموعات` | `collections` |

### Builtin error names

`error.NotFound` and the rest keep their order, so the exit code of each error does not change.

| Arabic (0.17) | English (0.18) |
|---|---|
| `غير_موجود` | `NotFound` |
| `ممنوع` | `PermissionDenied` |
| `موجود` | `AlreadyExists` |
| `ليس_ملفا` | `NotAFile` |
| `ليس_مجلدا` | `NotADirectory` |
| `ليس_نصا` | `NotText` |
| `كبير_جدا` | `TooLarge` |
| `صيغة_خاطئة` | `InvalidFormat` |
| `خارج_المدى` | `OutOfRange` |
| `لا_ذاكرة` | `OutOfMemory` |
| `فشل_النظام` | `SystemFailure` |

### Standard traits and their methods

The trait names are in the specification; `تجزئة` (the `Hashable` method) is not, and becomes `hash`.

| Arabic (0.17) | English (0.18) |
|---|---|
| `قابل_للمساواة` | `Equatable` |
| `قابل_للمقارنة` | `Comparable` |
| `قابل_للتجزئة` | `Hashable` |
| `قابل_للطباعة` | `Printable` |
| `عددي` | `Numeric` |
| `تجزئة` | `hash` |

### Standard library members

Grouped by module in the source; here in one table, longest name first as the converter applies them.

| Arabic (0.17) | English (0.18) |
|---|---|
| `باي` | `pi` |
| `اويلر` | `e` |
| `جذر` | `sqrt` |
| `اس` | `pow` |
| `مطلق_صحيح` | `abs_int` |
| `مطلق` | `abs` |
| `ارضيه` | `floor` |
| `سقف` | `ceil` |
| `قرب_الى` | `round_to` |
| `قرب` | `round` |
| `بتر` | `trunc` |
| `اصغر_صحيح` | `min_int` |
| `اكبر_صحيح` | `max_int` |
| `اصغر` | `min` |
| `اكبر` | `max` |
| `جيب_تمام_عكسي` | `acos` |
| `جيب_تمام` | `cos` |
| `جيب_عكسي` | `asin` |
| `جيب` | `sin` |
| `ظل_عكسي2` | `atan2` |
| `ظل_عكسي` | `atan` |
| `ظل` | `tan` |
| `الى_راديان` | `to_radians` |
| `الى_درجات` | `to_degrees` |
| `لوغاريتم10` | `log10` |
| `لوغاريتم2` | `log2` |
| `لوغاريتم` | `log` |
| `اسي` | `exp` |
| `قاسم_مشترك` | `gcd` |
| `مضاعف_مشترك` | `lcm` |
| `ليس_عددا` | `is_nan` |
| `لا_نهائي` | `is_inf` |
| `نسق_عدد` | `format_int` |
| `نسق` | `format_float` |
| `تاريخ` | `DateTime` |
| `سنة` | `year` |
| `شهر` | `month` |
| `يوم` | `day` |
| `ساعة` | `hour` |
| `دقيقة` | `minute` |
| `ثانية` | `second` |
| `وسائط` | `args` |
| `بيئة` | `env` |
| `انهِ` | `exit` |
| `الوقت` | `time` |
| `مؤقت` | `monotonic` |
| `التاريخ` | `now` |
| `نص_التاريخ` | `format_date` |
| `نم` | `sleep` |
| `خطأ_النظام` | `last_error` |
| `قارئ` | `Reader` |
| `كاتب` | `Writer` |
| `اقرأ_ملف_بايتات` | `read_file_bytes` |
| `اكتب_ملف_بايتات` | `write_file_bytes` |
| `اقرأ_ملف` | `read_file` |
| `اكتب_ملف` | `write_file` |
| `الحق_بملف` | `append_file` |
| `يوجد_ملف` | `file_exists` |
| `اقرأ_سطور` | `read_lines` |
| `سرد_مجلد` | `list_dir` |
| `انشئ_مجلد` | `create_dir` |
| `احذف_ملف` | `remove_file` |
| `افتح_للقراءة` | `open_read` |
| `افتح_للكتابة` | `open_write` |
| `افتح_للالحاق` | `open_append` |
| `الدخل` | `stdin` |
| `الخرج` | `stdout` |
| `الخطأ` | `stderr` |
| `اقرأ_سطر` | `read_line` |
| `اغلق` | `close` |
| `اكتب_سطر` | `write_line` |
| `اكتب` | `write` |
| `فرّغ` | `flush` |
| `اقرأ_بايتات` | `read_bytes` |
| `اكتب_بايتات` | `write_bytes` |
| `انتقل` | `seek` |
| `الموضع` | `position` |
| `بذرة` | `seed` |
| `صحيح` | `randint` |
| `نسبة` | `float` |
| `ضم` | `join` |
| `اسم_الملف` | `file_name` |
| `المجلد` | `dir_name` |
| `الامتداد` | `extension` |
| `كومة_من` | `stack_of` |
| `طابور_من` | `queue_of` |
| `مجموعة_من` | `set_of` |
| `كومة` | `Stack` |
| `طابور` | `Queue` |
| `مجموعة` | `Set` |
| `ادفع_خلفاً` | `push_back` |
| `ادفع` | `push` |
| `اسحب_اماماً` | `pop_front` |
| `اسحب` | `pop` |
| `اعلى` | `top` |
| `طول_كومة` | `stack_len` |
| `حرر_كومة` | `free_stack` |
| `طول_طابور` | `queue_len` |
| `حرر_طابور` | `free_queue` |
| `اضف_اليها` | `set_add` |
| `يحوي_عنصر` | `set_has` |
| `احذف_منها` | `set_remove` |
| `طول_مجموعة` | `set_len` |
| `حرر_مجموعة` | `free_set` |

## Names the specification already fixes

Keywords, types, constants and builtins are **not** repeated here: they are in
`.specs/english-syntax.md`, and `scripts/ar2en.py` holds exactly the same tables (KEYWORDS, TYPES, CONSTANTS, BUILTINS).

## Identifiers inside a program

Identifiers are ASCII in 0.18 (rule 4), and they are the program's own names, so the
specification leaves them to whoever writes the program. `scripts/ar2en.py` gives a name a
real English word when it knows it (755 words: `مجموع` -> `total`, `س` -> `x`) and
transliterates it otherwise (`اجزاء` -> `ajzaa`), reporting every name it transliterated so a
human can rename it. The standard library and the examples were renamed by hand, word by
word; the 409 test programs were converted by the tool, so a few of their variables keep a
transliterated name where the table did not know the word.

## Added in the conversion (0.18.0)

| Name | Choice | Why |
|---|---|---|
| the LLVM module | `meem_module` | it was `arabic_language_module`; the language is no longer Arabic-named. |
| `E0538` | `the character '…' is not supported in a name` | a new lexical message: rule 4 makes identifiers ASCII, so an Arabic letter in a name is an error with a hint, not an obscure syntax error. |
| the `--fix` output file | `name_fixed.me` | it was `الاسم_مصحح.م`. |
| `tzamn` | kept | the one Arabic word, reserved for concurrency after 1.0 and not implemented yet, exactly as `تزامن` was in 0.17. |
| the identifier table in `scripts/ar2en.py` | 755 words | the names a program gives its own variables are not in the specification. The tool gives the common ones a real English word (`اسم` → `name`, `س` → `x`) and transliterates the rest, so a converted program reads like English instead of like `asm`.
| Arabic-Indic digits in a number | still read | `٤٢` and `۷` are numerals, not names: rule 4 is about identifiers, so the lexer keeps reading both blocks (U+0660 and U+06F0) and `all_language.me` still covers it. `scripts/ar2en.py` writes them in ASCII in a converted program. |
| a struct or enum a *program* defines | keeps the case of its Arabic original (`point`, `rect`, `stage`) | rule 6 fixes the names of the language and its standard library (`DateTime`, `Reader`, `Stack`, `NotFound` — all PascalCase). A program's own type is the program's own name, like its variables, and renaming 409 test programs' structs would say nothing about the language. |
| the file extension | `.me` (0.18.1) | the owner's item 3: `.m` is taken by Objective-C and MATLAB, and `.meem` (0.18.0) was long for an extension typed on every command line. `.meem` and `.م` are refused by `E0435`, whose hint names the new one. |
| a comment | `//`, and `/* ... */` nested (0.18.1) | the owner's item 3b. `#` is gone, and `#!` is read on the first line only. The two markers are text inside quotes, and an unclosed `/*` is `E0539` at its opening. |
| `block_comment` in the editor's JSON | a new field | `comment` stays a single string (`"//"`) so a reader that expects a string still works, and the block form goes in a field of its own: adding a name is not a break, so `contract` stays 2. |
| a name that collided only after the Arabic article was dropped | renamed by hand | Arabic told `افتراضي` (a variable) from `الافتراضي` (the allocator constant), and `حلّل` from `حلل`; English does not. Where the two met in one file the local name changed (`from_default`, `parse_number`, `show`, `secrets`, `generic`, `linked_list`), never the language's name. |

## What stayed Arabic, and why

- **Text inside quotes** — the specification says so (rule 4): a Meem program prints Arabic exactly as before.
- **Comments** in programs and tests, and **the prose of the book and the documentation** — prose, not syntax. The book explains the English syntax in Arabic.
- **The Python comments and docstrings inside the compiler** — developer documentation for whoever reads the compiler, not a surface the language user ever sees. (A question for the owner: should these be translated too? It is a large, purely internal change.)
- **`scripts/migrate-numerics.py`** — the 0.12.0 migration tool reads Arabic sources by design, so its Arabic names are the input format.
- **The fence tags of the documentation's code blocks** — ```ميم, ```الناتج, ```خطأ and ```ميم-مقترح: they are part of the Arabic prose of the book, read by `tests/test_docs.py`, and no program ever sees them.
- **The names discussed inside the design records** (`docs/design-*.md`, `docs/release-0.1x.md`, the experiment logs) — those documents record decisions taken when the syntax was Arabic, and a candidate name they weigh (`هذا`, `قالب`, `طابق`, `اين`) is the Arabic word that was weighed. Translating it would rewrite what happened. Where such a document names something the language has **today**, it uses today's English name.
