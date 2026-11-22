# الوحدة `path`

**مولَّدة** من تعليقات الشرح في `stdlib/path.meem` (`meem --list-module path --json`). تُستورد بـ`import path`
وتُستدعى دوالها `path.دالة(...)`. الشرح الأطول وأمثلته في [../../stdlib.md](../../stdlib.md).

## `join`

**التوقيع:** `join(first str, second str, a allocator)` ← `str`

The two paths joined by one separator: a "/" between them unless the first already ends in one.
A second path that is absolute (starts with "/") is returned on its own, and an empty first path
returns the second. The text comes from the allocator `a` if passed, otherwise from the default.

المخصص الأخير اختياري: إن تُرك فالافتراضي.

```ميم
استورد path
print(path.join("data", "log.txt"))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد path
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

```ميم
استورد path
print(path.join("data/", "log.txt"))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد path
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

```ميم
استورد path
print(path.join("data", "/tmp/x"))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد path
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `file_name`

**التوقيع:** `file_name(p str)` ← `str?`

The last part of the path, after the last "/": the whole path when it holds no separator, and nil
when it ends in one (since 0.12.0; it used to be the empty string).

```ميم
استورد path
print(path.file_name("data/2026/log.txt") iferr "")
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد path
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

```ميم
استورد path
print(path.file_name("log.txt") iferr "")
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد path
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

```ميم
استورد path
print(path.file_name("data/") == nil)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد path
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `dir_name`

**التوقيع:** `dir_name(p str)` ← `str?`

The directory: what comes before the last "/", nil when the path holds no separator (since
0.12.0; it used to be the empty string), and "/" for a path at the root.

```ميم
استورد path
print(path.dir_name("data/2026/log.txt") iferr "")
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد path
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

```ميم
استورد path
print(path.dir_name("/log.txt") iferr "")
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد path
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

```ميم
استورد path
print(path.dir_name("log.txt") == nil)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد path
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

## `extension`

**التوقيع:** `extension(p str)` ← `str?`

The file name's extension with its dot: from the last "." in the last part; nil when that part
holds no dot, or the dot is its first character (a hidden file such as .bashrc), or the path ends
in a separator (since 0.12.0; it used to be the empty string).

```ميم
استورد path
print(path.extension("images/trip.png") iferr "")
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد path
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

```ميم
استورد path
print(path.extension("backup.tar.gz") iferr "")
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد path
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```

```ميم
استورد path
print(path.extension(".bashrc") == nil)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0538] line 1:1 - the character 'ا' is not supported in a name
   1 | استورد path
     | ^~~~~~
  hint: names are ASCII in Meem: letters, digits and '_' (text inside quotes keeps every letter of every language).
```
