# المدمجات

**مولَّدة** من `builtin_funcs.BUILTINS` بـ`scripts/gen_handbook.py`؛ لا تُحرَّر باليد. المدمجة لا تحتاج استيراداً.
كل مثال يُشغَّل في `tests/test_docs.py`. الأخطاء المذكورة لكل مدمجة هي رسائل مصدرها (الفهرس:
[../errors/catalog.md](../errors/catalog.md)).

## `alloc`

**الصيغة:** `alloc(type, count[, allocator])`

allocates a block of adjacent zeroed items and returns a slice over it (indexing it is bounds-checked); from the allocator if passed and otherwise from the default, and it is freed with free(slice[, allocator])

```ميم
sh = alloc(i32, 3)
sh[0] = 7
print(sh, " ", len(sh))
free(sh)
```

```الناتج
[7, 0, 0] 3
```

## `alloc_raw`

**الصيغة:** `alloc_raw(type, count[, allocator])`

allocates a block and returns a pointer to its start, whose indexing is not bounds-checked (inside danger); it is freed with free(pointer[, allocator])

```ميم
danger:
    m = alloc_raw(i64, 2)
    m[1] = 5
    print(m[0] + m[1])
    free(m)
```

```الناتج
5
```

## `append`

**الصيغة:** `append(list, value)`

appends a value to the end of the list

**أخطاؤها:**

- 'append' cannot be used with the map …
- 'append' only works with lists but the type '…' was found
- 'append' only works with lists but … is of type '…'
- an item cannot be appended to the array … because its size is fixed

```ميم
q = [1]
append(q, 2)
print(q)
```

```الناتج
[1, 2]
```

## `arena`

**الصيغة:** `arena(parent)`

an allocator that takes blocks from its parent and allocates from them in sequence; reset(a) returns them all at once (free alone returns nothing)

```ميم
arena = arena(default)
closure reset(arena)
q = split("ا ب ج", " ", arena)
print(q)
```

```الناتج
[ا, ب, ج]
```

## `byte_at`

**الصيغة:** `byte_at(text, index)`

the byte at that index (from 0) in the text, as a number from 0 to 255; outside the text is a runtime error

**أخطاؤها:**

- the index %lld is out of bounds (the size is %lld)

```ميم
print(byte_at("abc", 1))
```

```الناتج
98
```

## `byte_len`

**الصيغة:** `byte_len(text)`

how many bytes the text holds in UTF-8 (not how many characters, as len gives), at no cost

```ميم
print(len("ميم"), " ", byte_len("ميم"))
```

```الناتج
3 6
```

## `byte_slice`

**الصيغة:** `byte_slice(text, start, end)   or   byte_slice(text, start)`

a part of the text by byte positions, a view with no allocation like sub; both ends must fall on a UTF-8 character boundary or it is a runtime error, so the text stays valid. What falls outside the text is clipped to its ends

```ميم
print(byte_slice("ميم: 3", 0, 6))
```

```الناتج
ميم
```

## `bytes`

**الصيغة:** `bytes(text[, allocator])`

a copy of the text's bytes as a slice[byte] (for binary writing, the network and C); it is freed with free(s[, allocator])

المخصص الأخير اختياري (يُعرف بنوعه): ما تبنيه يُحجز منه، وإلا من الافتراضي.

```ميم
sh = bytes("ab")
print(sh)
free(sh)
```

```الناتج
[97, 98]
```

## `c_str`

**الصيغة:** `c_str(text[, allocator])`

a copy of the text ending in a zero for C functions (char *, the type c_str), allocated from the allocator if passed and otherwise from the default; it is freed with free(s[, allocator])

المخصص الأخير اختياري (يُعرف بنوعه): ما تبنيه يُحجز منه، وإلا من الافتراضي.

**أخطاؤها:**

- 'c_str' on a str whose value is nil (was it freed with free?)
- 'c_str' takes a str but '…' was found

```ميم
e = c_str("ميم")
danger:
    print(from_c_str(e), " ", e[0])
free(e)
```

```الناتج
ميم 217
```

## `cause`

**الصيغة:** `cause(e)`

the earlier error that caused this one (after "from" when it was made), or nil

(لا مثال بعد)

## `chunk`

**الصيغة:** `chunk(slice, from, to)`

a part of a slice: from the index `from` up to but not including `to`, over the same memory (bounds-checked)

**أخطاؤها:**

- 'piece' takes a slice but '…' was found
- a piece's two bounds are integers, not '…'
- the piece from %lld to %lld is outside the slice (its length is %lld)

```ميم
sh = alloc(i64, 5)
sh[3] = 3
print(chunk(sh, 2, 4))
free(sh)
```

```الناتج
[0, 3]
```

## `concat`

**الصيغة:** `concat(part, part, ...[, allocator])`

builds a new string from single values (strings, integers, fractions, booleans and characters) as '+' joins them, from the allocator if passed and otherwise from the default (0.7.0)

المخصص الأخير اختياري (يُعرف بنوعه): ما تبنيه يُحجز منه، وإلا من الافتراضي.

**أخطاؤها:**

- argument number … to 'concat' is of type '…' and is not joined into a str

```ميم
n = concat("س = ", 3, "، ص = ", 4.5)
print(n)
```

```الناتج
س = 3، ص = 4.5
```

## `contains`

**الصيغة:** `contains(text, part)   or   contains(list, value)   or   contains(map, key)`

does the part appear in the text, or the value in the list, or the key in the map (as has)?

```ميم
print(contains("ميم", "ي"), " ", contains([1, 2], 3), " ", contains({"ا": 1}, "ا"))
```

```الناتج
true false true
```

## `convert`

**الصيغة:** `convert(value, type)`

صيغ أخرى للاسم: `convert`

reinterprets a pointer or a slice as another type: pointer[A] to pointer[B] or raw_pointer, slice[A] to slice[B] (inside danger)

**أخطاؤها:**

- cast: the slice's size of %lld bytes does not divide by the new item's size %lld
- no cast from '…' to '…'

```ميم
danger:
    m = alloc_raw(u8, 8)
    m[0] = 1
    z = convert(m, pointer[i64])
    print(z[0])
    free(m)
```

```الناتج
1
```

## `copy`

**الصيغة:** `copy(value[, allocator])`

an independent deep copy of a list, a map, a struct or an array (with every container inside it), or a copy of a str (since 0.13.0), from the allocator if passed and otherwise from the default; strings inside containers are shared, not copied

المخصص الأخير اختياري (يُعرف بنوعه): ما تبنيه يُحجز منه، وإلا من الافتراضي.

**أخطاؤها:**

- 'copy' does not work with the type '…'
- 'copy' works with lists, maps, structs, arrays and strings but the type '…' was found

```ميم
a = [[1], [2]]
b = copy(a)
append(b[0], 9)
print(a, " ", b)
```

```الناتج
[[1], [2]] [[1, 9], [2]]
```

## `deref`

**الصيغة:** `deref(pointer)`

the slot the pointer points at: it is read and assigned to (deref(p) = value)

```ميم
m = new("نص")
print(deref(m))
free(m)
```

```الناتج
نص
```

## `ends_with`

**الصيغة:** `ends_with(text, suffix)`

does the text end with the suffix? (an empty suffix: true)

```ميم
print(ends_with("ملف.txt", ".txt"), " ", ends_with("ملف.txt", ".م"))
```

```الناتج
true false
```

## `eof`

**الصيغة:** `eof()`

has standard input ended (so read_line has no further line to read)?

```ميم
lines = 0
while true:
    if eof():
        stop
    x = read_line()
    lines += 1
print("اسطر: ", lines)
```

```الناتج
اسطر: 0
```

## `errno`

**الصيغة:** `errno(e)`

the system error number (errno) carried by the error, or 0

(لا مثال بعد)

## `error_name`

**الصيغة:** `error_name(e)`

the error's name alone as text (without its message and cause), with no allocation: for a map key or a comparison

(لا مثال بعد)

## `f32`

**الصيغة:** `f32(value)`

the value in the type 'f32': widening never fails, narrowing outside the range is a runtime error, and inside unchecked it wraps; and a fraction to an integer needs a named rounding (math.trunc ...)

```ميم
print(f32(0.1))
```

```الناتج
0.1
```

## `f64`

**الصيغة:** `f64(value)`

the value in the type 'f64': widening never fails, narrowing outside the range is a runtime error, and inside unchecked it wraps; and a fraction to an integer needs a named rounding (math.trunc ...)

(لا مثال بعد)

## `find`

**الصيغة:** `find(text, part)   or   find(list, value)`

the index of the part's first occurrence in the text (counted in characters, from 0), or the index of the first item equal to the value in the list; nil when it is not there (i64? since 0.11.0, it used to be -1)

```ميم
print(find("مرحبا بالعالم", "بال"), " ", find([5, 7, 9], 9), " ", find([1], 4))
```

```الناتج
6 2 nil
```

## `find_byte`

**الصيغة:** `find_byte(text, part)   or   find_byte(text, part, from)`

the index of the part's first occurrence in the text in bytes (from the index `from` if passed), or nil when it is not there

```ميم
print(find_byte("ميم: 3", ":"), " ", find_byte("ميم", "x"))
```

```الناتج
6 nil
```

## `fixed_buffer`

**الصيغة:** `fixed_buffer(byte_slice)`

an allocator that allocates in sequence from the bytes of a given slice, with no system call; allocating from it after it fills is a runtime error (or error.OutOfMemory with try_alloc). free on it returns nothing

**أخطاؤها:**

- 'fixed_buffer' takes a slice[byte], not '…'

```ميم
danger:
    raw = alloc(byte, 256)
    m = fixed_buffer(raw)
    e = new(7, m)
    print(deref(e))
    reset(m)
    free(raw)
```

```الناتج
7
```

## `free`

**الصيغة:** `free(pointer[, allocator])`

frees the slot the pointer points at and makes the pointer nil (with the allocator that allocated it; if left out, the default)

**أخطاؤها:**

- the constant '…' cannot be freed: 'free' makes the pointer nil, which changes the constant

```ميم
m = new(1)
free(m)
print(m == nil)
```

```الناتج
true
```

## `from_c_str`

**الصيغة:** `from_c_str(s)`

a str viewing the bytes of a c_str with no copy, its length up to the first zero (inside danger); it stays valid as long as the memory does. A c_str whose value is nil gives nil (str? since 0.11.0)

**أخطاؤها:**

- 'from_c_str' takes a c_str (pointer[u8]) but '…' was found

```ميم
e = c_str("سي")
danger:
    print(len(from_c_str(e)))
free(e)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0440] line 3:15 - argument number 1 to 'len' is of type 'str?' and may be nil
   3 |     print(len(from_c_str(e)))
     |               ^
  hint: the value may be nil: check it first with  if x != nil:  (inside the block it has its own type), or give it a value before using it
```

## `has`

**الصيغة:** `has(map, key)`

is the key in the map?

```ميم
q = {"ا": 1}
print(has(q, "ا"), " ", has(q, "ب"))
```

```الناتج
true false
```

## `i16`

**الصيغة:** `i16(value)`

the value in the type 'i16': widening never fails, narrowing outside the range is a runtime error, and inside unchecked it wraps; and a fraction to an integer needs a named rounding (math.trunc ...)

```ميم
print(i16(-30000))
```

```الناتج
-30000
```

## `i32`

**الصيغة:** `i32(value)`

the value in the type 'i32': widening never fails, narrowing outside the range is a runtime error, and inside unchecked it wraps; and a fraction to an integer needs a named rounding (math.trunc ...)

```ميم
print(i32(2000000000))
```

```الناتج
2000000000
```

## `i64`

**الصيغة:** `i64(value)`

the value in the type 'i64': widening never fails, narrowing outside the range is a runtime error, and inside unchecked it wraps; and a fraction to an integer needs a named rounding (math.trunc ...)

(لا مثال بعد)

## `i8`

**الصيغة:** `i8(value)`

the value in the type 'i8': widening never fails, narrowing outside the range is a runtime error, and inside unchecked it wraps; and a fraction to an integer needs a named rounding (math.trunc ...)

```ميم
print(i8(100), " ", u8(255))
```

```الناتج
100 255
```

## `insert`

**الصيغة:** `insert(list, index, value)`

inserts the value before the item at that index (0 to the list's length; the length means at its end, as append does)

**أخطاؤها:**

- the insert position %lld is outside the list (0 to %lld)

```ميم
q = [1, 3]
insert(q, 1, 2)
insert(q, 3, 4)
print(q)
```

```الناتج
[1, 2, 3, 4]
```

## `join`

**الصيغة:** `join(strings, separator[, allocator])`

joins a list of strings into one string with the separator between them

المخصص الأخير اختياري (يُعرف بنوعه): ما تبنيه يُحجز منه، وإلا من الافتراضي.

**أخطاؤها:**

- argument number 1 to 'join' must be a list of strings but the type '…' was found

```ميم
print(join(["ا", "ب", "ج"], " - "))
```

```الناتج
ا - ب - ج
```

## `keys`

**الصيغة:** `keys(map[, allocator])`

a new list of the map's keys in insertion order, from the allocator (if left out, the default); string keys are copies

المخصص الأخير اختياري (يُعرف بنوعه): ما تبنيه يُحجز منه، وإلا من الافتراضي.

```ميم
q = {"ا": 1, "ب": 2}
print(keys(q))
```

```الناتج
[ا, ب]
```

## `len`

**الصيغة:** `len(collection)`

how many items a list, an array or a map holds, or how many characters a str holds

**أخطاؤها:**

- 'len' does not work with the type '…'
- 'len' only works with lists, arrays, maps and strings but the type '…' was found

```ميم
print(len("مرحبا"), " ", len([1, 2, 3]), " ", len({"ا": 1}))
```

```الناتج
5 3 1
```

## `list_of`

**الصيغة:** `list_of(list, allocator)`

a new list from the allocator with the same items as the list (a one-level copy: the containers and strings in it are shared); it grows from its allocator and is freed with free (0.7.0)

المخصص الأخير اختياري (يُعرف بنوعه): ما تبنيه يُحجز منه، وإلا من الافتراضي.

**أخطاؤها:**

- 'list_of' takes a list, not '…'

```ميم
arena = arena(default)
q = list_of([1, 2, 3], arena)
print(q)
reset(arena)
```

```الناتج
[1, 2, 3]
```

## `lower`

**الصيغة:** `lower(text[, allocator])`

turns Latin letters into lower case

المخصص الأخير اختياري (يُعرف بنوعه): ما تبنيه يُحجز منه، وإلا من الافتراضي.

```ميم
print(lower("MEEM ميم"))
```

```الناتج
meem ميم
```

## `message`

**الصيغة:** `message(e[, allocator])`

a copy of the error's message (what followed 'with' when it was made) as text from the allocator, or nil when it has no message or its context was overwritten (since 0.12.0; it used to be an empty string). An empty message is nil too

المخصص الأخير اختياري (يُعرف بنوعه): ما تبنيه يُحجز منه، وإلا من الافتراضي.

(لا مثال بعد)

## `new`

**الصيغة:** `new(value[, allocator])`

allocates a new slot on the heap holding the value and returns a pointer to it (from the allocator if passed, otherwise from the default)

```ميم
m = new(41)
print(deref(m) + 1)
free(m)
```

```الناتج
42
```

## `panic`

**الصيغة:** `panic(message)`

ends the program with a runtime error (exit code 3) and its message: for a programmer's mistake that cannot be carried on from

```ميم
print("قبل")
panic("توقف هنا")
```

```خطأ
رمز الخروج: 3
--- stdout ---
قبل
--- stderr ---
[runtime error] line 2:1 - توقف هنا
  panic("توقف هنا")
```

## `parse`

**الصيغة:** `parse(text, type)`

reads the text as a number of the written type (i64, u8, f64...): !type, with error.InvalidFormat for text that is not a number, and error.OutOfRange for a number that does not fit in it

**أخطاؤها:**

- 'parse' reads a number of the numeric types, not '…'
- 'parse' reads text, not '…'

```ميم
print((parse("42", i64) iferr 0) + 1, " ", parse("س", i64) iferr -1, " ", parse("300", byte) iferr 0, " ", parse("2.5", f64) iferr 0.0)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[syntax error] line 1:25 - 'iferr' was removed in 0.19.0
   1 | print((parse("42", i64) iferr 0) + 1, " ", parse("س", i64) iferr -1, " ", parse("300", byte) iferr 0…
     |                         ^~~~~
  hint: write:  value, err = f()   and then  if err != nil:  (or  match err), or drop the error with  value, _ = f()   (scripts/err2go.py converts a 0.18 program)
```

## `print`

**الصيغة:** `print(value, value, ...)`

prints the values one after another with no separator, then a newline

```ميم
print("س = ", 3, " ", [1, 2], " ", true)
```

```الناتج
س = 3 [1, 2] true
```

## `range`

**الصيغة:** `for i in range(end):   or   range(start, end)   or   range(start, end, step)`

consecutive numbers for a for loop, from start up to but not including end

**أخطاؤها:**

- 'range' is only used in the head of a 'for' loop
- the bounds of 'range' must be integers but the type '…' was found
- the step of 'range' cannot be zero

```ميم
for z in range(0, 3):
    print(z)
```

```الناتج
0
1
2
```

## `raw_slice`

**الصيغة:** `raw_slice(raw_pointer, type, length)`

a slice over memory that came from a C library (inside danger; the length is the writer's responsibility)

**أخطاؤها:**

- 'raw_slice' takes a raw_pointer but '…' was found
- raw_slice: a negative length, or a nil pointer with the length %lld

```ميم
extern func copy(n str) raw_pointer as "strdup"
extern func free_c(m raw_pointer) void as "free"
raw = copy("abc")
danger:
    sh = raw_slice(raw, byte, 3)
    print(sh)
free_c(raw)
```

```الناتج
[97, 98, 99]
```

## `read_line`

**الصيغة:** `read_line()   or   read_line("message", value, ...)`

صيغ أخرى للاسم: `read_line`

reads a line from the user's input (after showing an optional message); nil at the end of the input (str? since 0.11.0, it used to be an empty string indistinguishable from an empty line)

المخصص الأخير اختياري (يُعرف بنوعه): ما تبنيه يُحجز منه، وإلا من الافتراضي.

**أخطاؤها:**

- argument number … to '…' is of type '…' and cannot be put in a message

```ميم
x = read_line()
print("[", x, "]")
```

```الناتج
[nil]
```

## `remove`

**الصيغة:** `remove(map, key)   or   remove(list, index)`

removes a key from the map and returns its value (since 0.13.0; a runtime error when it is not there, and the value is yours: free it if it is a string or a container you do not need), or the item at that index from the list (outside it is a runtime error)

```ميم
q = {"ا": 1, "ب": 2}
remove(q, "ا")
l = [10, 20, 30]
remove(l, 1)
print(q, " ", l)
```

```الناتج
{ب: 2} [10, 30]
```

## `replace`

**الصيغة:** `replace(text, old, new[, allocator])`

replaces every occurrence of the old text with the new one

المخصص الأخير اختياري (يُعرف بنوعه): ما تبنيه يُحجز منه، وإلا من الافتراضي.

**أخطاؤها:**

- the text to replace in 'replace' cannot be empty

```ميم
print(replace("قطة وقطة", "قطة", "كلب"))
```

```الناتج
كلب وكلب
```

## `reset`

**الصيغة:** `reset(allocator)`

ends an arena (returning all of its blocks to its parent) or a tracker (reporting whatever was not freed); the allocator is not used afterwards

**أخطاؤها:**

- system and default are not reset: 'reset' is for an arena and a tracker
- the allocator was already ended with 'reset'

```ميم
arena = arena(default)
q = list_of([1, 2], arena)
print(len(q))
reset(arena)
```

```الناتج
2
```

## `reverse`

**الصيغة:** `reverse(list)`

reverses the order of the list's items in place

```ميم
q = [1, 2, 3]
reverse(q)
print(q)
```

```الناتج
[3, 2, 1]
```

## `size_of`

**الصيغة:** `size_of(type)`

how many bytes one item of this type takes in a block or a slice

```ميم
print(size_of(i64), " ", size_of(i32), " ", size_of(byte))
```

```الناتج
8 4 1
```

## `slice`

**الصيغة:** `slice(pointer, length)`

a slice over a block: a pointer and a length that do not own the block; indexing it is bounds-checked (made inside danger)

**أخطاؤها:**

- 'slice' takes a pointer to a block but '…' was found
- a slice's length is an integer, not '…'
- the slice is longer than its block: its length is %lld items and the block is %lld bytes
- the slice's length %lld is negative

```ميم
danger:
    m = alloc_raw(i64, 3)
    sh = slice(m, 3)
    sh[2] = 9
    print(sh)
    free(m)
```

```الناتج
[0, 0, 9]
```

## `sort`

**الصيغة:** `sort(list)`

sorts a list of integers, fractions or strings in place, ascending. A not-a-number fraction goes last; strings go by code point (not Arabic dictionary order)

**أخطاؤها:**

- 'sort' on a list whose items are '…' is not supported

```ميم
q = [3, 1, 2]
sort(q)
n = ["ب", "ا"]
sort(n)
print(q, " ", n)
```

```الناتج
[1, 2, 3] [ا, ب]
```

## `sort_by`

**الصيغة:** `sort_by(list, before)`

sorts the list in place with a comparator: before(a, b) is true when a comes before b. A stable sort (equals keep their order), and for any item type (since 0.8.0)

**أخطاؤها:**

- the comparator of 'sort_by' is of type '…' but '…' was found

```ميم
struct person:
    name str
    age i64
func min(a person, b person) bool:
    return a.age < b.age
n = [person("علي", 30), person("منى", 25), person("سارة", 30)]
sort_by(n, min)
for sh in n:
    print(sh.name, " ", sh.age)
```

```الناتج
منى 25
علي 30
سارة 30
```

## `split`

**الصيغة:** `split(text, separator[, allocator])`

splits the text at every occurrence of the separator into a list of strings

المخصص الأخير اختياري (يُعرف بنوعه): ما تبنيه يُحجز منه، وإلا من الافتراضي.

**أخطاؤها:**

- the separator of 'split' cannot be an empty string

```ميم
print(split("ا,ب,,ج", ","))
```

```الناتج
[ا, ب, , ج]
```

## `starts_with`

**الصيغة:** `starts_with(text, prefix)`

does the text start with the prefix? (an empty prefix: true)

```ميم
print(starts_with("مرحبا", "مر"), " ", starts_with("مرحبا", "حبا"))
```

```الناتج
true false
```

## `str`

**الصيغة:** `str(value[, allocator])`

turns one single value (i64 and its siblings, f64, bool, char, nil) into text; a str stays as it is

المخصص الأخير اختياري (يُعرف بنوعه): ما تبنيه يُحجز منه، وإلا من الافتراضي.

**أخطاؤها:**

- cannot convert … into a str

```ميم
print(str(12) + str(0.5) + str(true))
```

```الناتج
120.5true
```

## `str_from_bytes`

**الصيغة:** `str_from_bytes(slice[, allocator])`

an independent str from the bytes of a slice[byte] after a UTF-8 check; NotText when they are not UTF-8 or hold a zero byte. The caller owns it and frees it with free

المخصص الأخير اختياري (يُعرف بنوعه): ما تبنيه يُحجز منه، وإلا من الافتراضي.

**أخطاؤها:**

- 'str_from_bytes' takes a slice[byte], not '…'

```ميم
sh = bytes("ميم")
print(str_from_bytes(sh) iferr "؟")
free(sh)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[syntax error] line 2:26 - 'iferr' was removed in 0.19.0
   2 | print(str_from_bytes(sh) iferr "؟")
     |                          ^~~~~
  hint: write:  value, err = f()   and then  if err != nil:  (or  match err), or drop the error with  value, _ = f()   (scripts/err2go.py converts a 0.18 program)
```

## `sub`

**الصيغة:** `sub(text, start, end)   or   sub(text, start)`

a part of the text (counted in characters) as a view over its own bytes, with no allocation and no copy (0.7.0); it lives as long as the original text does, and is never freed

```ميم
n = "مرحبا بالعالم"
print(sub(n, 6), "|", sub(n, 0, 5))
```

```الناتج
بالعالم|مرحبا
```

## `substr`

**الصيغة:** `substr(text, start, end[, allocator])   or   substr(text, start)`

a part of the text from start up to but not including end (counted in characters)

المخصص الأخير اختياري (يُعرف بنوعه): ما تبنيه يُحجز منه، وإلا من الافتراضي.

```ميم
print(substr("مرحبا بالعالم", 0, 5), "|", substr("مرحبا", 2))
```

```الناتج
مرحبا|حبا
```

## `tracker`

**الصيغة:** `tracker(parent)`

an allocator that wraps its parent and records every block: it catches a double free and a free with another allocator, and reports whatever was not freed at reset or at the end of the program

```ميم
k = tracker(default)
m = new(1, k)
free(m, k)
reset(k)
print("لا تسريب")
```

```الناتج
لا تسريب
```

## `trim`

**الصيغة:** `trim(text)`

the text without the spaces at its start and end (space, \t, \n, \r, \v, \f), as a view over its own bytes with no allocation (like sub)

```ميم
print("[", trim("  نص  \n"), "]")
```

```الناتج
[نص]
```

## `try_alloc`

**الصيغة:** `try_alloc(type, count[, allocator])`

like alloc, but it returns !slice: error.OutOfMemory when the allocation fails, instead of the runtime error

```ميم
sh = try_alloc(i64, 4) iferr e:
    panic("لا ذاكرة")
print(len(sh))
free(sh)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[syntax error] line 1:24 - 'iferr' was removed in 0.19.0
   1 | sh = try_alloc(i64, 4) iferr e:
     |                        ^~~~~
  hint: write:  value, err = f()   and then  if err != nil:  (or  match err), or drop the error with  value, _ = f()   (scripts/err2go.py converts a 0.18 program)
```

## `u16`

**الصيغة:** `u16(value)`

the value in the type 'u16': widening never fails, narrowing outside the range is a runtime error, and inside unchecked it wraps; and a fraction to an integer needs a named rounding (math.trunc ...)

```ميم
print(u16(65535))
```

```الناتج
65535
```

## `u32`

**الصيغة:** `u32(value)`

the value in the type 'u32': widening never fails, narrowing outside the range is a runtime error, and inside unchecked it wraps; and a fraction to an integer needs a named rounding (math.trunc ...)

```ميم
print(u32(4000000000))
```

```الناتج
4000000000
```

## `u64`

**الصيغة:** `u64(value)`

the value in the type 'u64': widening never fails, narrowing outside the range is a runtime error, and inside unchecked it wraps; and a fraction to an integer needs a named rounding (math.trunc ...)

```ميم
print(u64(9223372036854775807))
```

```الناتج
9223372036854775807
```

## `u8`

**الصيغة:** `u8(value)`

صيغ أخرى للاسم: `byte`

the value in the type 'u8': widening never fails, narrowing outside the range is a runtime error, and inside unchecked it wraps; and a fraction to an integer needs a named rounding (math.trunc ...)

```ميم
danger:
    print(unchecked u8(256 + 7))
```

```الناتج
7
```

## `upper`

**الصيغة:** `upper(text[, allocator])`

turns Latin letters into upper case

المخصص الأخير اختياري (يُعرف بنوعه): ما تبنيه يُحجز منه، وإلا من الافتراضي.

```ميم
print(upper("Meem ميم"))
```

```الناتج
MEEM ميم
```

## `values`

**الصيغة:** `values(map[, allocator])`

a new list of the map's values in insertion order, from the allocator (if left out, the default); the values themselves are not copied (a list in the map is that same list)

المخصص الأخير اختياري (يُعرف بنوعه): ما تبنيه يُحجز منه، وإلا من الافتراضي.

```ميم
q = {"ا": 1, "ب": 2}
print(values(q))
```

```الناتج
[1, 2]
```

## `wrapping`

**الصيغة:** `wrapping(value, type)`

the value in the written integer type by cutting its bits (defined wrapping): wrapping(300, byte) is 44

**أخطاؤها:**

- 'wrapping' converts an integer into an integer type

```ميم
print(wrapping(300, byte), " ", wrapping(-1, u16))
```

```الناتج
44 65535
```

## `wrapping_add`

**الصيغة:** `wrapping_add(a, b)`

adds two integers with defined wrapping on overflow (two's complement at their type's width), with no runtime error

```ميم
print(wrapping_add(i8(127), i8(1)), " ", wrapping_add(u8(250), 10))
```

```الناتج
-128 4
```

## `wrapping_mul`

**الصيغة:** `wrapping_mul(a, b)`

multiplies two integers with defined wrapping on overflow (two's complement at their type's width), with no runtime error

```ميم
print(wrapping_mul(u8(16), 16), " ", wrapping_mul(i64(4611686018427387904), 2))
```

```الناتج
0 -9223372036854775808
```

## `wrapping_sub`

**الصيغة:** `wrapping_sub(a, b)`

subtracts two integers with defined wrapping on overflow (two's complement at their type's width), with no runtime error

```ميم
print(wrapping_sub(u8(0), 1))
```

```الناتج
255
```
