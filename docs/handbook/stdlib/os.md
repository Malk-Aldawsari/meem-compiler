# الوحدة `os`

**مولَّدة** من تعليقات الشرح في `stdlib/os.meem` (`meem --list-module os --json`). تُستورد بـ`import os`
وتُستدعى دوالها `os.دالة(...)`. الشرح الأطول وأمثلته في [../../stdlib.md](../../stdlib.md).

## `args`

**التوقيع:** `args(a allocator)` ← `list[str]`

The command-line arguments given to the program, without the program's name. An empty list when
nothing was given.
The strings are views over the arguments themselves (not copied, not freed); the list comes from
the allocator `a` if passed, otherwise from the default.
In a direct run they are what follows "--":  meem program.meem -- a b   and in a built file:
./program a b

المخصص الأخير اختياري: إن تُرك فالافتراضي.

```ميم
استورد os
print(len(args()))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد os
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `env`

**التوقيع:** `env(name str)` ← `str?`

The value of an environment variable, or nil when it is not defined. A variable defined with an
empty value gives an empty string, not nil.
The string is a view over the process's own environment (not copied, not freed).

```ميم
استورد os
print(os.env("NO_SUCH_VARIABLE_AT_ALL") == nil)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد os
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `exit`

**التوقيع:** `exit(code i64)` ← `void`

Ends the program at once with the given exit code (0 is success). The code is between 0 and 255;
anything else is a runtime error.
Everything printed before it is written out. A --debug-mem report is not printed after such an end.
usage: exit(2)

```ميم
import os
print("قبل الإنهاء")
os.exit(4)
print("لا يُطبع")
```

```خطأ
رمز الخروج: 4
--- stdout ---
قبل الإنهاء
--- stderr ---
```

## `time`

**التوقيع:** `time()` ← `f64`

The time now: the seconds since the start of 1970 (UTC) with their fraction. A wall clock: it may
be adjusted and jump, so to measure a duration use monotonic.

```ميم
استورد os
print(os.time() > 1700000000.0)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد os
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `monotonic`

**التوقيع:** `monotonic()` ← `f64`

A steady clock in seconds for measuring durations: it never goes backwards and is not affected by
adjusting the system clock. Its value alone means nothing; the meaning is in the difference
between two readings:  start = monotonic()  then  monotonic() - start

```ميم
استورد os
print(os.monotonic() >= 0.0)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد os
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `now`

**التوقيع:** `now()` ← `DateTime`

The date now in the machine's local time (the zone from the TZ environment variable, otherwise
from the system setting). The Gregorian calendar.

```ميم
استورد os
print(os.now().year >= 2026)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد os
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `format_date`

**التوقيع:** `format_date(d DateTime, a allocator)` ← `str`

The date as text in local ISO 8601 with no time zone: year-month-day then T and
hour:minute:second, two digits for every part after the year (since 0.8.0). The text comes from
the allocator `a` if passed, otherwise from the default.

المخصص الأخير اختياري: إن تُرك فالافتراضي.

```ميم
استورد os
print(os.format_date(DateTime(2026, 3, 7, 9, 5, 0)))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد os
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `sleep`

**التوقيع:** `sleep(milliseconds i64)` ← `void`

Waits for a duration in milliseconds and then the program carries on (since 0.8.0). 0 does not
wait; a negative duration is a runtime error. A signal that interrupts the wait does not shorten
it: what is left of it is waited out.
usage: sleep(250)

```ميم
import os
start = os.monotonic()
os.sleep(50)
print(os.monotonic() - start >= 0.05)
```

```الناتج
true
```

## `last_error`

**التوقيع:** `last_error()` ← `error`

The standard error matching the last error from a C function (errno), with the system's number
and its description (read with errno(e)), since 0.14.0:
NotFound, PermissionDenied, AlreadyExists, NotAFile, NotADirectory, OutOfMemory, and anything
else is SystemFailure. Call it right after an `extern` function failed, before any print or
allocation (either may overwrite errno).
usage: f = fopen(path, "r")  then  if f == nil: return os.last_error() with "fopen ", path

## `DateTime` (struct)

`year i64`، `month i64`، `day i64`، `hour i64`، `minute i64`، `second i64`

The local date and time in parts: the year (2026), the month (1 to 12), the day (1 to 31), the
hour (0 to 23), the minute (0 to 59), and the second (0 to 60, sixty for a leap second).

```ميم
import os
tt = os.now()
print(tt.month >= 1 and tt.month <= 12, " ", tt.day >= 1 and tt.day <= 31, " ",
     ت.ساعة < 24, " ", ت.دقيقة < 60)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 4:6 - the character 'ت' is not supported in a name
   4 |      ت.ساعة < 24, " ", ت.دقيقة < 60)
     |      ^
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```
