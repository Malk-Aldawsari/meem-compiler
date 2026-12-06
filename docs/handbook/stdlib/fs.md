# الوحدة `fs`

**مولَّدة** من تعليقات الشرح في `stdlib/fs.me` (`meem --list-module fs --json`). تُستورد بـ`import fs`
وتُستدعى دوالها `fs.fn(...)`. الشرح الأطول وأمثلته في [../../stdlib.md](../../stdlib.md).

## `read_file`

**التوقيع:** `read_file(path str, a allocator)` ← `!str`

The whole content of the file as text. It fails with: NotFound, PermissionDenied, NotAFile (a
directory), TooLarge (bigger than 1 GB), NotText (bytes that are not UTF-8, or a zero byte),
OutOfMemory, SystemFailure. Line endings stay as they are in the file.
The text comes from the allocator `a` if passed, otherwise from the default; the caller owns it
and frees it with free(text[, a]).
usage: text, err = read_file("data.txt")   or   read_file("data.txt")   (and  if err != nil:  then use "")

المخصص الأخير اختياري: إن تُرك فالافتراضي.

```ميم
import fs
try fs.write_file("ملاحظة.txt", "سطر اول\nسطر ثان\n")
n = try fs.read_file("ملاحظة.txt")
print(len(n), " حرفاً")
ghayb = fs.read_file("غائب.txt") iferr e:
    print("تعذّرت القراءة: ", e)
    ""
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[syntax error] line 2:1 - 'try' was removed in 0.19.0
   2 | try fs.write_file("ملاحظة.txt", "سطر اول\nسطر ثان\n")
     | ^~~
  hint: write:  value, err = f()   and then  if err != nil:  return value, err (scripts/err2go.py converts a 0.18 program)

[syntax error] line 3:5 - 'try' was removed in 0.19.0
   3 | n = try fs.read_file("ملاحظة.txt")
     |     ^~~
  hint: write:  value, err = f()   and then  if err != nil:  return value, err (scripts/err2go.py converts a 0.18 program)

[syntax error] line 5:34 - 'iferr' was removed in 0.19.0
   5 | ghayb = fs.read_file("غائب.txt") iferr e:
     |                                  ^~~~~
  hint: write:  value, err = f()   and then  if err != nil:  (or  match err), or drop the error with  value, _ = f()   (scripts/err2go.py converts a 0.18 program)

could not finish: 3 errors found.
```

## `write_file`

**التوقيع:** `write_file(path str, content str)` ← `!void`

Writes the text into the file: it creates it when it does not exist, and replaces all of its
content when it does. It fails with: NotFound (a missing directory in the path),
PermissionDenied, NotAFile, SystemFailure. It adds no newline at the end.
usage: err = write_file("out.txt", "the first line\n")

```ميم
import fs
try fs.write_file("ناتج.txt", "مرحبا\n")
try fs.write_file("ناتج.txt", "بديل")
print(try fs.read_file("ناتج.txt"))
fs.write_file("لا_مجلد/ناتج.txt", "س") iferr e:
    print("تعذّرت الكتابة: ", e)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[syntax error] line 2:1 - 'try' was removed in 0.19.0
   2 | try fs.write_file("ناتج.txt", "مرحبا\n")
     | ^~~
  hint: write:  value, err = f()   and then  if err != nil:  return value, err (scripts/err2go.py converts a 0.18 program)

[syntax error] line 3:1 - 'try' was removed in 0.19.0
   3 | try fs.write_file("ناتج.txt", "بديل")
     | ^~~
  hint: write:  value, err = f()   and then  if err != nil:  return value, err (scripts/err2go.py converts a 0.18 program)

[syntax error] line 4:7 - 'try' was removed in 0.19.0
   4 | print(try fs.read_file("ناتج.txt"))
     |       ^~~
  hint: write:  value, err = f()   and then  if err != nil:  return value, err (scripts/err2go.py converts a 0.18 program)

[syntax error] line 5:40 - 'iferr' was removed in 0.19.0
   5 | fs.write_file("لا_مجلد/ناتج.txt", "س") iferr e:
     |                                        ^~~~~
  hint: write:  value, err = f()   and then  if err != nil:  (or  match err), or drop the error with  value, _ = f()   (scripts/err2go.py converts a 0.18 program)

could not finish: 4 errors found.
```

## `append_file`

**التوقيع:** `append_file(path str, content str)` ← `!void`

Appends the text to the end of the file, and creates it when it does not exist. Its errors are
those of write_file.
usage: err = append_file("log.txt", "a new event\n")

```ميم
import fs
try fs.append_file("سجل.txt", "حدث اول\n")
try fs.append_file("سجل.txt", "حدث ثان\n")
print(try fs.read_file("سجل.txt"))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[syntax error] line 2:1 - 'try' was removed in 0.19.0
   2 | try fs.append_file("سجل.txt", "حدث اول\n")
     | ^~~
  hint: write:  value, err = f()   and then  if err != nil:  return value, err (scripts/err2go.py converts a 0.18 program)

[syntax error] line 3:1 - 'try' was removed in 0.19.0
   3 | try fs.append_file("سجل.txt", "حدث ثان\n")
     | ^~~
  hint: write:  value, err = f()   and then  if err != nil:  return value, err (scripts/err2go.py converts a 0.18 program)

[syntax error] line 4:7 - 'try' was removed in 0.19.0
   4 | print(try fs.read_file("سجل.txt"))
     |       ^~~
  hint: write:  value, err = f()   and then  if err != nil:  return value, err (scripts/err2go.py converts a 0.18 program)

could not finish: 3 errors found.
```

## `file_exists`

**التوقيع:** `file_exists(path str)` ← `bool`

Is there a file at the path that opens for reading? false when there is nothing there, for a
directory, and when there is no permission to read it. It does not fail.

```ميم
import fs
print(fs.file_exists("/no/such/path/at/all"))
```

```الناتج
false
```

```ميم
import fs
try fs.write_file("هنا.txt", "")
print(fs.file_exists("هنا.txt"), " ", fs.file_exists("غائب.txt"), " ", fs.file_exists("."))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[syntax error] line 2:1 - 'try' was removed in 0.19.0
   2 | try fs.write_file("هنا.txt", "")
     | ^~~
  hint: write:  value, err = f()   and then  if err != nil:  return value, err (scripts/err2go.py converts a 0.18 program)
```

## `read_lines`

**التوقيع:** `read_lines(path str, a allocator)` ← `!list[str]`

The lines of the file: its content split at every \n, without the ending itself. A last line with
no line ending counts as a line; an empty file gives an empty list. A \r\n ending (Windows) is
removed whole: no \r is left at the end of a line (since 0.8.0).
Its errors are those of read_file. The list and its strings come from the allocator `a` if
passed, otherwise from the default.
usage: items, err = read_lines("data.txt")   then   for line in items:

المخصص الأخير اختياري: إن تُرك فالافتراضي.

```ميم
import fs
try fs.write_file("قائمة.txt", "خبز\nحليب\nتمر")
for line in try fs.read_lines("قائمة.txt"):
    print("- ", line)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[syntax error] line 2:1 - 'try' was removed in 0.19.0
   2 | try fs.write_file("قائمة.txt", "خبز\nحليب\nتمر")
     | ^~~
  hint: write:  value, err = f()   and then  if err != nil:  return value, err (scripts/err2go.py converts a 0.18 program)

[syntax error] line 3:13 - 'try' was removed in 0.19.0
   3 | for line in try fs.read_lines("قائمة.txt"):
     |             ^~~
  hint: write:  value, err = f()   and then  if err != nil:  return value, err (scripts/err2go.py converts a 0.18 program)

could not finish: 2 errors found.
```

## `list_dir`

**التوقيع:** `list_dir(path str, a allocator)` ← `!list[str]`

The names of what is in the directory (files and directories) sorted by code point, without "."
and "..". It fails with: NotFound, PermissionDenied, NotADirectory, SystemFailure. The list and
its strings come from the allocator `a` if passed, otherwise from the default.
usage: items, err = list_dir(".")   then   for name in items:

المخصص الأخير اختياري: إن تُرك فالافتراضي.

```ميم
import fs
try fs.create_dir("صور")
try fs.write_file("صور/ب.png", "")
try fs.write_file("صور/ا.png", "")
print(try fs.list_dir("صور"))
x = fs.list_dir("صور/ا.png") iferr e:
    print("ليس مجلداً: ", e)
    [""]
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[syntax error] line 2:1 - 'try' was removed in 0.19.0
   2 | try fs.create_dir("صور")
     | ^~~
  hint: write:  value, err = f()   and then  if err != nil:  return value, err (scripts/err2go.py converts a 0.18 program)

[syntax error] line 3:1 - 'try' was removed in 0.19.0
   3 | try fs.write_file("صور/ب.png", "")
     | ^~~
  hint: write:  value, err = f()   and then  if err != nil:  return value, err (scripts/err2go.py converts a 0.18 program)

[syntax error] line 4:1 - 'try' was removed in 0.19.0
   4 | try fs.write_file("صور/ا.png", "")
     | ^~~
  hint: write:  value, err = f()   and then  if err != nil:  return value, err (scripts/err2go.py converts a 0.18 program)

[syntax error] line 5:7 - 'try' was removed in 0.19.0
   5 | print(try fs.list_dir("صور"))
     |       ^~~
  hint: write:  value, err = f()   and then  if err != nil:  return value, err (scripts/err2go.py converts a 0.18 program)

[syntax error] line 6:30 - 'iferr' was removed in 0.19.0
   6 | x = fs.list_dir("صور/ا.png") iferr e:
     |                              ^~~~~
  hint: write:  value, err = f()   and then  if err != nil:  (or  match err), or drop the error with  value, _ = f()   (scripts/err2go.py converts a 0.18 program)

could not finish: 5 errors found.
```

## `create_dir`

**التوقيع:** `create_dir(path str)` ← `!void`

Creates a directory (it does not create the ones above it). It fails with: AlreadyExists,
NotFound (the one above it), PermissionDenied, NotADirectory, SystemFailure.
usage: err = create_dir("out")

```ميم
import fs
try fs.create_dir("ناتج")
fs.create_dir("ناتج") iferr e:
    print("مرة ثانية: ", e)
fs.create_dir("لا/فرعي") iferr e:
    print("بلا الأب: ", e)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[syntax error] line 2:1 - 'try' was removed in 0.19.0
   2 | try fs.create_dir("ناتج")
     | ^~~
  hint: write:  value, err = f()   and then  if err != nil:  return value, err (scripts/err2go.py converts a 0.18 program)

[syntax error] line 3:23 - 'iferr' was removed in 0.19.0
   3 | fs.create_dir("ناتج") iferr e:
     |                       ^~~~~
  hint: write:  value, err = f()   and then  if err != nil:  (or  match err), or drop the error with  value, _ = f()   (scripts/err2go.py converts a 0.18 program)

[syntax error] line 5:26 - 'iferr' was removed in 0.19.0
   5 | fs.create_dir("لا/فرعي") iferr e:
     |                          ^~~~~
  hint: write:  value, err = f()   and then  if err != nil:  (or  match err), or drop the error with  value, _ = f()   (scripts/err2go.py converts a 0.18 program)

could not finish: 3 errors found.
```

## `remove_file`

**التوقيع:** `remove_file(path str)` ← `!void`

Removes a file (not a directory). It fails with: NotFound, PermissionDenied, NotAFile (a
directory), SystemFailure.
usage: err = remove_file("temp.txt")

```ميم
import fs
try fs.write_file("مؤقت.txt", "س")
try fs.remove_file("مؤقت.txt")
print(fs.file_exists("مؤقت.txt"))
fs.remove_file("مؤقت.txt") iferr e:
    print("مرة ثانية: ", e)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[syntax error] line 2:1 - 'try' was removed in 0.19.0
   2 | try fs.write_file("مؤقت.txt", "س")
     | ^~~
  hint: write:  value, err = f()   and then  if err != nil:  return value, err (scripts/err2go.py converts a 0.18 program)

[syntax error] line 3:1 - 'try' was removed in 0.19.0
   3 | try fs.remove_file("مؤقت.txt")
     | ^~~
  hint: write:  value, err = f()   and then  if err != nil:  return value, err (scripts/err2go.py converts a 0.18 program)

[syntax error] line 5:28 - 'iferr' was removed in 0.19.0
   5 | fs.remove_file("مؤقت.txt") iferr e:
     |                            ^~~~~
  hint: write:  value, err = f()   and then  if err != nil:  (or  match err), or drop the error with  value, _ = f()   (scripts/err2go.py converts a 0.18 program)

could not finish: 3 errors found.
```

## `open_read`

**التوقيع:** `open_read(path str)` ← `!Reader`

Opens the file for reading line by line or as bytes. It fails with: NotFound, PermissionDenied,
SystemFailure (and the path is in the error).
usage: r, err = fs.open_read("data.csv")  then  closure fs.close(r)

## `open_write`

**التوقيع:** `open_write(path str)` ← `!Writer`

Opens the file for writing: it creates it, or empties it when it exists. It fails with: NotFound
(a missing directory), PermissionDenied, NotAFile, SystemFailure.
usage: w, err = fs.open_write("out.txt")  then  closure err = fs.close(w)

## `open_append`

**التوقيع:** `open_append(path str)` ← `!Writer`

Opens the file to append to its end, and creates it when it does not exist. Its errors are those
of open_write.
usage: log, err = fs.open_append("server.log")  then  closure err = fs.close(log)

## `stdin`

**التوقيع:** `stdin()` ← `Reader`

The standard input as a reader. close does not close it, and the output shares print's own
buffer so their order never mixes.
usage: line, err = fs.read_line(fs.stdin())

## `stdout`

**التوقيع:** `stdout()` ← `Writer`

The standard output as a writer (print's own buffer).
usage: err = fs.write_line(fs.stdout(), "done")

## `stderr`

**التوقيع:** `stderr()` ← `Writer`

The standard error stream as a writer.
usage: err = fs.write_line(fs.stderr(), "warning: ", detail)

## `read_line`

**التوقيع:** `read_line(r Reader, a allocator)` ← `!str?`

The next line without its \n or \r\n, or nil at the end of the file; and a last line with no line
ending is an ordinary line. It fails with: NotText (bytes that are not UTF-8, or a zero byte),
TooLarge (longer than 1 GB), SystemFailure. The text comes from the allocator `a`, or the default.
usage:  line, err = fs.read_line(r)  then  if line == nil: stop

المخصص الأخير اختياري: إن تُرك فالافتراضي.

## `close`

**التوقيع:** `close(r Reader)` ← `void`

Closes the file. For a reader it does not fail; for a writer it flushes what is left in its
buffer first, so it may fail (error?): write  closure _ = fs.close(w)  or check it before the end.
Closing twice, and using it after closing under any name, is a runtime error. The standard input,
output and error are not closed (a writer is flushed).
usage: closure fs.close(r)   or for a writer   closure err = fs.close(w)

## `write`

**التوقيع:** `write(w Writer, text str)` ← `!void`

Writes the values into the file joined as concat joins them (strings, numbers, characters,
booleans and enum members), with no separator between them. write_line adds \n at the end. It
fails with: PermissionDenied, SystemFailure (a full disk, say, which may show up at a flush or a
close).
usage: err = fs.write(w, name, ",", count, "\n")   or   err = fs.write_line(w, "total: ", total)

## `write_line`

**التوقيع:** `write_line(w Writer, text str)` ← `!void`

write and then \n at the end of the values.
usage: err = fs.write_line(w, "total: ", total)

## `flush`

**التوقيع:** `flush(w Writer)` ← `!void`

Flushes the writer's buffer to the file now (so what was written is not lost if the program is
killed afterwards). It fails with: SystemFailure.
usage: err = fs.flush(log)

## `read_bytes`

**التوقيع:** `read_bytes(r Reader, bytes slice[byte])` ← `!i64`

Fills the slice from the file up to its length, and returns how much was read; 0 at the end of
the file. It fails with: SystemFailure.
usage: block = alloc(byte, 65536)  then, err = fs.read_bytes(r, block)

## `write_bytes`

**التوقيع:** `write_bytes(w Writer, bytes slice[byte])` ← `!void`

Writes the whole slice (and a part of it with chunk). It fails with: PermissionDenied,
SystemFailure.
usage: err = fs.write_bytes(w, chunk(block, 0, n))

## `seek`

**التوقيع:** `seek(r Reader, offset i64)` ← `!void`

Moves the reading position to the byte numbered `offset` from the start of the file, and
position(r) is where it is now. Both fail with: SystemFailure.
usage: err = fs.seek(r, 8)

## `position`

**التوقيع:** `position(r Reader)` ← `!i64`

The reading position now, in bytes from the start of the file.
usage: at, err = fs.position(r)

## `read_file_bytes`

**التوقيع:** `read_file_bytes(path str, a allocator)` ← `!slice[byte]`

The whole file as bytes, with no UTF-8 check (for images and binary files). It fails as read_file
does, except NotText. The slice comes from the allocator `a`, or the default, and the caller
frees it with free(bytes[, a]).
usage: b, err = fs.read_file_bytes("image.png")  then  closure free(b)

المخصص الأخير اختياري: إن تُرك فالافتراضي.

## `write_file_bytes`

**التوقيع:** `write_file_bytes(path str, bytes slice[byte])` ← `!void`

Writes the slice into the file: it creates it or replaces its content. Its errors are those of
write_file.
usage: err = fs.write_file_bytes("out.bin", bytes)

## `Reader` (struct)

`_box pointer[_file_box]`

A file open for reading (from open_read or stdin()). It is closed with close(r), and better with
closure fs.close(r) right after opening it.
usage: r, err = fs.open_read("data.txt")

## `Writer` (struct)

`_box pointer[_file_box]`

A file open for writing (from open_write or open_append or stdout() or stderr()). close(w)
flushes what is left and may fail.
usage: w, err = fs.open_write("out.txt")
