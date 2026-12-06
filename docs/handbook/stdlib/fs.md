# الوحدة `fs`

**مولَّدة** من تعليقات الشرح في `stdlib/fs.me` (`meem --list-module fs --json`). تُستورد بـ`import fs`
وتُستدعى دوالها `fs.fn(...)`. الشرح الأطول وأمثلته في [../../stdlib.md](../../stdlib.md).

## `read_file`

**التوقيع:** `read_file(path str, a allocator)` ← `(str, error?)`

The whole content of the file as text. It fails with: NotFound, PermissionDenied, NotAFile (a
directory), TooLarge (bigger than 1 GB), NotText (bytes that are not UTF-8, or a zero byte),
OutOfMemory, SystemFailure. Line endings stay as they are in the file.
The text comes from the allocator `a` if passed, otherwise from the default; the caller owns it
and frees it with free(text[, a]).
usage: text, err = read_file("data.txt")   or   read_file("data.txt")   (and  if err != nil:  then use "")

المخصص الأخير اختياري: إن تُرك فالافتراضي.

```ميم
import fs
err = fs.write_file("ملاحظة.txt", "سطر اول\nسطر ثان\n")
if err != nil:
    return err
n, err = fs.read_file("ملاحظة.txt")
if err != nil:
    return err
print(len(n), " حرفاً")
ghayb, e = fs.read_file("غائب.txt")
if e != nil:
    print("تعذّرت القراءة: ", e)
    ghayb = ""
```

```الناتج
16 حرفاً
تعذّرت القراءة: NotFound: غائب.txt (system number 2: no file or directory by this name)
```

## `write_file`

**التوقيع:** `write_file(path str, content str)` ← `error?`

Writes the text into the file: it creates it when it does not exist, and replaces all of its
content when it does. It fails with: NotFound (a missing directory in the path),
PermissionDenied, NotAFile, SystemFailure. It adds no newline at the end.
usage: err = write_file("out.txt", "the first line\n")

```ميم
import fs
err = fs.write_file("ناتج.txt", "مرحبا\n")
if err != nil:
    return err
err = fs.write_file("ناتج.txt", "بديل")
if err != nil:
    return err
value, err = fs.read_file("ناتج.txt")
if err != nil:
    return err
print(value)
e = fs.write_file("لا_مجلد/ناتج.txt", "س")
if e != nil:
    print("تعذّرت الكتابة: ", e)
```

```الناتج
بديل
تعذّرت الكتابة: NotFound: لا_مجلد/ناتج.txt (system number 2: no file or directory by this name)
```

## `append_file`

**التوقيع:** `append_file(path str, content str)` ← `error?`

Appends the text to the end of the file, and creates it when it does not exist. Its errors are
those of write_file.
usage: err = append_file("log.txt", "a new event\n")

```ميم
import fs
err = fs.append_file("سجل.txt", "حدث اول\n")
if err != nil:
    return err
err = fs.append_file("سجل.txt", "حدث ثان\n")
if err != nil:
    return err
value, err = fs.read_file("سجل.txt")
if err != nil:
    return err
print(value)
```

```الناتج
حدث اول
حدث ثان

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
err = fs.write_file("هنا.txt", "")
if err != nil:
    return err
print(fs.file_exists("هنا.txt"), " ", fs.file_exists("غائب.txt"), " ", fs.file_exists("."))
```

```الناتج
true false false
```

## `read_lines`

**التوقيع:** `read_lines(path str, a allocator)` ← `(list[str], error?)`

The lines of the file: its content split at every \n, without the ending itself. A last line with
no line ending counts as a line; an empty file gives an empty list. A \r\n ending (Windows) is
removed whole: no \r is left at the end of a line (since 0.8.0).
Its errors are those of read_file. The list and its strings come from the allocator `a` if
passed, otherwise from the default.
usage: items, err = read_lines("data.txt")   then   for line in items:

المخصص الأخير اختياري: إن تُرك فالافتراضي.

```ميم
import fs
err = fs.write_file("قائمة.txt", "خبز\nحليب\nتمر")
if err != nil:
    return err
value, err = fs.read_lines("قائمة.txt")
if err != nil:
    return err
for line in value:
    print("- ", line)
```

```الناتج
- خبز
- حليب
- تمر
```

## `list_dir`

**التوقيع:** `list_dir(path str, a allocator)` ← `(list[str], error?)`

The names of what is in the directory (files and directories) sorted by code point, without "."
and "..". It fails with: NotFound, PermissionDenied, NotADirectory, SystemFailure. The list and
its strings come from the allocator `a` if passed, otherwise from the default.
usage: items, err = list_dir(".")   then   for name in items:

المخصص الأخير اختياري: إن تُرك فالافتراضي.

```ميم
import fs
err = fs.create_dir("صور")
if err != nil:
    return err
err = fs.write_file("صور/ب.png", "")
if err != nil:
    return err
err = fs.write_file("صور/ا.png", "")
if err != nil:
    return err
value, err = fs.list_dir("صور")
if err != nil:
    return err
print(value)
x, e = fs.list_dir("صور/ا.png")
if e != nil:
    print("ليس مجلداً: ", e)
    x = [""]
```

```الناتج
[ا.png, ب.png]
ليس مجلداً: NotADirectory: صور/ا.png (system number 20: not a directory)
```

## `create_dir`

**التوقيع:** `create_dir(path str)` ← `error?`

Creates a directory (it does not create the ones above it). It fails with: AlreadyExists,
NotFound (the one above it), PermissionDenied, NotADirectory, SystemFailure.
usage: err = create_dir("out")

```ميم
import fs
err = fs.create_dir("ناتج")
if err != nil:
    return err
e = fs.create_dir("ناتج")
if e != nil:
    print("مرة ثانية: ", e)
e = fs.create_dir("لا/فرعي")
if e != nil:
    print("بلا الأب: ", e)
```

```الناتج
مرة ثانية: AlreadyExists: ناتج (system number 17: it already exists)
بلا الأب: NotFound: لا/فرعي (system number 2: no file or directory by this name)
```

## `remove_file`

**التوقيع:** `remove_file(path str)` ← `error?`

Removes a file (not a directory). It fails with: NotFound, PermissionDenied, NotAFile (a
directory), SystemFailure.
usage: err = remove_file("temp.txt")

```ميم
import fs
err = fs.write_file("مؤقت.txt", "س")
if err != nil:
    return err
err = fs.remove_file("مؤقت.txt")
if err != nil:
    return err
print(fs.file_exists("مؤقت.txt"))
e = fs.remove_file("مؤقت.txt")
if e != nil:
    print("مرة ثانية: ", e)
```

```الناتج
false
مرة ثانية: NotFound: مؤقت.txt (system number 2: no file or directory by this name)
```

## `open_read`

**التوقيع:** `open_read(path str)` ← `(Reader, error?)`

Opens the file for reading line by line or as bytes. It fails with: NotFound, PermissionDenied,
SystemFailure (and the path is in the error).
usage: r, err = fs.open_read("data.csv")  then  closure fs.close(r)

## `open_write`

**التوقيع:** `open_write(path str)` ← `(Writer, error?)`

Opens the file for writing: it creates it, or empties it when it exists. It fails with: NotFound
(a missing directory), PermissionDenied, NotAFile, SystemFailure.
usage: w, err = fs.open_write("out.txt")  then  closure err = fs.close(w)

## `open_append`

**التوقيع:** `open_append(path str)` ← `(Writer, error?)`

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

**التوقيع:** `read_line(r Reader, a allocator)` ← `(str?, error?)`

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

**التوقيع:** `write(w Writer, text str)` ← `error?`

Writes the values into the file joined as concat joins them (strings, numbers, characters,
booleans and enum members), with no separator between them. write_line adds \n at the end. It
fails with: PermissionDenied, SystemFailure (a full disk, say, which may show up at a flush or a
close).
usage: err = fs.write(w, name, ",", count, "\n")   or   err = fs.write_line(w, "total: ", total)

## `write_line`

**التوقيع:** `write_line(w Writer, text str)` ← `error?`

write and then \n at the end of the values.
usage: err = fs.write_line(w, "total: ", total)

## `flush`

**التوقيع:** `flush(w Writer)` ← `error?`

Flushes the writer's buffer to the file now (so what was written is not lost if the program is
killed afterwards). It fails with: SystemFailure.
usage: err = fs.flush(log)

## `read_bytes`

**التوقيع:** `read_bytes(r Reader, bytes slice[byte])` ← `(i64, error?)`

Fills the slice from the file up to its length, and returns how much was read; 0 at the end of
the file. It fails with: SystemFailure.
usage: block = alloc(byte, 65536)  then, err = fs.read_bytes(r, block)

## `write_bytes`

**التوقيع:** `write_bytes(w Writer, bytes slice[byte])` ← `error?`

Writes the whole slice (and a part of it with chunk). It fails with: PermissionDenied,
SystemFailure.
usage: err = fs.write_bytes(w, chunk(block, 0, n))

## `seek`

**التوقيع:** `seek(r Reader, offset i64)` ← `error?`

Moves the reading position to the byte numbered `offset` from the start of the file, and
position(r) is where it is now. Both fail with: SystemFailure.
usage: err = fs.seek(r, 8)

## `position`

**التوقيع:** `position(r Reader)` ← `(i64, error?)`

The reading position now, in bytes from the start of the file.
usage: at, err = fs.position(r)

## `read_file_bytes`

**التوقيع:** `read_file_bytes(path str, a allocator)` ← `(slice[byte], error?)`

The whole file as bytes, with no UTF-8 check (for images and binary files). It fails as read_file
does, except NotText. The slice comes from the allocator `a`, or the default, and the caller
frees it with free(bytes[, a]).
usage: b, err = fs.read_file_bytes("image.png")  then  closure free(b)

المخصص الأخير اختياري: إن تُرك فالافتراضي.

## `write_file_bytes`

**التوقيع:** `write_file_bytes(path str, bytes slice[byte])` ← `error?`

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
