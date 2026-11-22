# الوحدة `random`

**مولَّدة** من تعليقات الشرح في `stdlib/random.meem` (`meem --list-module random --json`). تُستورد بـ`import random`
وتُستدعى دوالها `random.دالة(...)`. الشرح الأطول وأمثلته في [../../stdlib.md](../../stdlib.md).

## `seed`

**التوقيع:** `seed(n i64)` ← `void`

Fixes the generator's seed: what is drawn after it is one known sequence for that seed. Call it
once at the start of the program for results that repeat.
usage: seed(42)

```ميم
import random
random.seed(42)
a = random.randint(1, 100)
random.seed(42)
b = random.randint(1, 100)
print(a == b)
```

```الناتج
true
```

## `randint`

**التوقيع:** `randint(from_ i64, to i64)` ← `i64`

A random integer between `from_` and `to`, **both included**, each value equally likely.
`from_` greater than `to` is a runtime error.
(Unlike range(from_, to), which excludes its end: for a random index in a list write
randint(0, len(items) - 1).)

```ميم
استورد random
print(random.randint(5, 5))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد random
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `float`

**التوقيع:** `float()` ← `f64`

A random fraction greater than or equal to 0 and less than 1, with the full precision of the
fraction (53 bits).

```ميم
استورد random
print(random.float() < 1.0)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد random
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```
