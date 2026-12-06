# الوحدة `path`

**مولَّدة** من تعليقات الشرح في `stdlib/path.me` (`meem --list-module path --json`). تُستورد بـ`import path`
وتُستدعى دوالها `path.fn(...)`. الشرح الأطول وأمثلته في [../../stdlib.md](../../stdlib.md).

## `join`

**التوقيع:** `join(first str, second str, a allocator)` ← `str`

The two paths joined by one separator: a "/" between them unless the first already ends in one.
A second path that is absolute (starts with "/") is returned on its own, and an empty first path
returns the second. The text comes from the allocator `a` if passed, otherwise from the default.

المخصص الأخير اختياري: إن تُرك فالافتراضي.

```ميم
import path
print(path.join("data", "log.txt"))
```

```الناتج
data/log.txt
```

```ميم
import path
print(path.join("data/", "log.txt"))
```

```الناتج
data/log.txt
```

```ميم
import path
print(path.join("data", "/tmp/x"))
```

```الناتج
/tmp/x
```

## `file_name`

**التوقيع:** `file_name(p str)` ← `str?`

The last part of the path, after the last "/": the whole path when it holds no separator, and nil
when it ends in one (since 0.12.0; it used to be the empty string).

```ميم
import path
print(path.file_name("data/2026/log.txt")   (and  if err != nil:  then use ""))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[syntax error E0433] line 2:46 - 'and' is a reserved word and cannot be a name
   2 | print(path.file_name("data/2026/log.txt")   (and  if err != nil:  then use ""))
     |                                              ^~~
  hint: name it and_ or a name that says what is in it.
```

```ميم
import path
print(path.file_name("log.txt")   (and  if err != nil:  then use ""))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[syntax error E0433] line 2:36 - 'and' is a reserved word and cannot be a name
   2 | print(path.file_name("log.txt")   (and  if err != nil:  then use ""))
     |                                    ^~~
  hint: name it and_ or a name that says what is in it.
```

```ميم
import path
print(path.file_name("data/") == nil)
```

```الناتج
true
```

## `dir_name`

**التوقيع:** `dir_name(p str)` ← `str?`

The directory: what comes before the last "/", nil when the path holds no separator (since
0.12.0; it used to be the empty string), and "/" for a path at the root.

```ميم
import path
print(path.dir_name("data/2026/log.txt")   (and  if err != nil:  then use ""))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[syntax error E0433] line 2:45 - 'and' is a reserved word and cannot be a name
   2 | print(path.dir_name("data/2026/log.txt")   (and  if err != nil:  then use ""))
     |                                             ^~~
  hint: name it and_ or a name that says what is in it.
```

```ميم
import path
print(path.dir_name("/log.txt")   (and  if err != nil:  then use ""))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[syntax error E0433] line 2:36 - 'and' is a reserved word and cannot be a name
   2 | print(path.dir_name("/log.txt")   (and  if err != nil:  then use ""))
     |                                    ^~~
  hint: name it and_ or a name that says what is in it.
```

```ميم
import path
print(path.dir_name("log.txt") == nil)
```

```الناتج
true
```

## `extension`

**التوقيع:** `extension(p str)` ← `str?`

The file name's extension with its dot: from the last "." in the last part; nil when that part
holds no dot, or the dot is its first character (a hidden file such as .bashrc), or the path ends
in a separator (since 0.12.0; it used to be the empty string).

```ميم
import path
print(path.extension("images/trip.png")   (and  if err != nil:  then use ""))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[syntax error E0433] line 2:44 - 'and' is a reserved word and cannot be a name
   2 | print(path.extension("images/trip.png")   (and  if err != nil:  then use ""))
     |                                            ^~~
  hint: name it and_ or a name that says what is in it.
```

```ميم
import path
print(path.extension("backup.tar.gz")   (and  if err != nil:  then use ""))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[syntax error E0433] line 2:42 - 'and' is a reserved word and cannot be a name
   2 | print(path.extension("backup.tar.gz")   (and  if err != nil:  then use ""))
     |                                          ^~~
  hint: name it and_ or a name that says what is in it.
```

```ميم
import path
print(path.extension(".bashrc") == nil)
```

```الناتج
true
```
