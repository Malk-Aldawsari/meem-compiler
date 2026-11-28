# المفردات

**مولَّدة** من `language.describe_language()` (ما يطبعه `meem --list-keywords --json`)؛ والاختبار
`tests/test_language.py` يتحقق أنها تطابق ما يعرفه المحلل اللفظي والنحوي.

- امتداد الملفات: `.me`. التعليق: `//` إلى آخر السطر، و`/* ... */` لعدة أسطر (متداخلة مسموحة)، و`#!` في أول سطر الملف وحده.
- الكتل بالمسافة البادئة بعد `:`، لا بأقواس: المستوى 4 مسافات، والجدولة تُعدّ 4.
- النص بين `"` و`"`، والرمز (حرف واحد) بين `'` و`'`. الصيغ داخل النص والرمز: `\n` `\r` `\t` `\\` `\'` `\"` `\0` (`lexer._ESCAPES`)، و`\xHH` برقمين ست عشريين و`\uHHHH` بأربعة: الحرف بنقطة ترميزه (`\x41` هو `A`، و`\u0628` هو `ب`) (منذ 0.8.0). صيغة رقمية ناقصة خطأ لفظي، وأي صيغة أخرى تبقى كما كُتبت.
- الاسم تتابع أحرف ASCII (ومنها الأرقام و`_`) ينتهي عند مسافة أو أحد هذه: `!` `"` `#` `$` `%` `&` `'` `(` `)` `*` `+` `,` `-` `.` `/` `:` `;` `<` `=` `>` `?` `@` `[` `\` `]` `^` `{` `|` `}` `~` `،` `؛` `؟`.

## الكلمات المفتاحية

«سياقية» تبقى اسماً عادياً خارج صيغتها؛ وغيرها محجوز.

| الكلمة | صيغ أخرى | الصنف | سياقية | الوصف |
|---|---|---|---|---|
| `if` | — | control | — | a condition:  if condition: |
| `elif` | — | control | — | an alternative condition:  elif condition: |
| `else` | — | control | — | the branch taken when the condition fails:  else: |
| `match` | — | control | — | match a value:  match expression: |
| `case` | — | control | — | a branch inside match:  case value:   or   case value or value:   or   case _: |
| `_` | — | control | — | the default branch in match:  case _: |
| `while` | — | loop | — | a conditional loop:  while condition: |
| `for` | — | loop | — | a loop over items:  for item in items: |
| `in` | — | loop | — | separates the loop variable from the items:  for item in items: |
| `stop` | — | jump | — | leave the current loop |
| `skip` | — | jump | — | go on to the loop's next turn |
| `return` | — | jump | — | return a value from the function:  return value |
| `closure` | — | jump | — | defer a call or an assignment to the exit of the block (its end, or return or stop or skip):  closure free(p) |
| `try` | — | jump | — | pass the error of a !T expression to the function's caller, and otherwise its successful value:  x = try f(...) |
| `iferr` | — | control | — | handle the error of a !T expression:  f(...) iferr fallback   or   f(...) iferr e:  then a block that has the error "e" |
| `err_closure` | — | jump | — | like closure, and only runs if the function left with an error:  err_closure free(p) |
| `error` | — | declaration | — | an error value:  error.NotFound   (and the type of a variable holding an error) |
| `from` | — | control | — | the error's cause (since 0.11.0):  return error.name from e   (the earlier error is kept and printed after it) |
| `with` | — | control | — | the error's message (since 0.11.0):  return error.name with "detail", value   (the values are print's arguments) |
| `enum` | — | definition | — | define an enum:  enum Color:  then one member per line; the value is Color.red |
| `trait` | — | definition | — | define a trait (a capability as functions with no body):  trait Comparable[T]:  then  func <(a T, b T) bool |
| `impl` | — | definition | — | declare that a trait is implemented:  struct Point impl Comparable:   or a type-parameter constraint:  func max[T impl Comparable](...) |
| `errors` | — | declaration | — | define the program's errors:  errors:  then one error name per line |
| `unchecked` | — | control | نعم | inside danger: indexing with no bounds check, and a numeric conversion that truncates with no range check:  unchecked a[i], unchecked u8(x) |
| `no_default` | — | declaration | نعم | a header at the top of the unit: every allocation in it names its allocator (no default, no omitted allocator argument, no + on two non-constant strings, and no [...] or {} except inside list_of and copy with an allocator) |
| `danger` | — | definition | — | the low-level region:  danger:  then a block, or  danger func name(...) type: |
| `func` | — | definition | — | define a function:  func name(parameter type, ...) return_type: |
| `struct` | — | definition | — | define a struct:  struct Name:  then one field per line:  field_name type [= default value] |
| `cstruct` | — | definition | نعم | a struct with C layout (field order and the platform's alignment) whose fields are C types, and whose pointer is passed to extern:  cstruct Name:   and with no padding:  cstruct packed Name: |
| `packed` | — | declaration | نعم | after cstruct: a struct with no padding between the fields:  cstruct packed Name: |
| `const` | — | declaration | — | define a constant that never changes:  const name = value |
| `global` | — | declaration | — | inside a function: assigning to the name changes the global variable:  global name, name |
| `import` | — | declaration | — | import a module or a file:  import math   or   import "tools/text"   (at the top of the file) |
| `as` | — | declaration | نعم | a qualified name for the imported module:  import library as lib   then   lib.function(...); and the function's name in C after an extern declaration |
| `extern` | — | definition | — | declare a function from a C library:  extern "m" func sqrt(x f64) f64 as "sqrt"   (with no body) |
| `private` | — | declaration | — | before a function, a struct or a const: whoever imports the file does not see it:  private func helper(...) |
| `and` | — | logic | — | true when both sides hold (the right side is not evaluated if the left is false) |
| `or` | — | logic | — | true when either side holds (the right side is not evaluated if the left is true) |

## القيم الثابتة

| الاسم | النوع | الوصف |
|---|---|---|
| `true` | bool | the true boolean value |
| `false` | bool | the false boolean value |
| `nil` | nil | the absence of a value |
| `system` | allocator | the system allocator (malloc/free) — since 0.7.0 |
| `default` | allocator | the program's default allocator: system, with a tracker around it in a direct run (since 0.10.0) and with --debug — since 0.7.0 |

## الأنواع

| النوع | الوصف |
|---|---|
| `str` | text between double quotes |
| `char` | a single character between single quotes |
| `i8` | a signed 8-bit integer (-128 to 127) |
| `i16` | a signed 16-bit integer |
| `i32` | a signed 32-bit integer (int in C) |
| `i64` | a signed 64-bit integer (the type of an integer literal, and of lengths and indexes) |
| `u8` | an unsigned 8-bit integer (0 to 255), also named byte |
| `u16` | an unsigned 16-bit integer |
| `u32` | an unsigned 32-bit integer |
| `u64` | an unsigned 64-bit integer (size_t in C) |
| `f32` | a 32-bit fraction (float) |
| `f64` | a 64-bit fraction (double; the type of a fraction literal) |
| `bool` | true or false |
| `void` | the return type of a function that returns no value |
| `nil` | the type of the value nil |
| `map` | a map {key: value} |
| `list` | a list [items] that can grow |
| `array` | a fixed-size array, copied on assignment:  name array[item_type, size] = [items] |
| `pointer` | a pointer to a slot on the heap, made with new(value) and freed with free(p) by hand; what is in it is read with deref(p), and its value is nil when it points at nothing:  name pointer[pointee_type] = new(value) |
| `raw_pointer` | a pointer from the C library (void *): it is stored, passed and compared with nil, and never dereferenced or freed with free |
| `allocator` | a memory allocator passed explicitly to whatever allocates (since 0.7.0): system, default, arena(parent), tracker(parent); an allocator parameter in last place may be left out and the default is passed |
| `slice` | a pointer and a length over a block it does not own (from alloc or chunk or raw_slice): indexing it is bounds-checked, and len(s) is how many items it holds:  s = alloc(byte, 16) |
| `error` | an error value by its name (error.NotFound, or a name from errors:): compared with == and printed by name; and it is "e" in  f() iferr e: |

صيغ الأنواع المركّبة:

| الصيغة | مثال |
|---|---|
| `list[item_type]` | `names list[str] = []` |
| `map[key_type, value_type]` | `ages map[str, i64] = {}` |
| `array[item_type, size]` | `table array[i64, 3] = [1, 2, 3]` |
| `pointer[pointee_type]` | `p pointer[i64] = new(42)` |
| `func(parameter_types) return_type` | `f func(i64) i64 = double` |

أنواع تواقيع `خارجي` وما يقابلها في C:

| النوع | C |
|---|---|
| `bool` | bool |
| `char` | uint32_t (a code point) |
| `str` | const char * (UTF-8, copied on return; never NULL) |
| `str?` | const char * accepting NULL (nil) |
| `owned_str` | char * copied and then freed with free (on return) |
| `raw_pointer` | void * |
| `c_str` | char * ending in a zero, passed as it is (no copy) |
| `void` | void (on return) |
| `i8` | int8_t |
| `i16` | int16_t |
| `i32` | int32_t (int) |
| `i64` | int64_t (long on Linux x86-64 only; long on Windows is 4 bytes: i32) |
| `u8` | uint8_t |
| `u16` | uint16_t |
| `u32` | uint32_t |
| `u64` | uint64_t (size_t) |
| `f32` | float |
| `f64` | double |
| `byte` | uint8_t |

## المعاملات

| الرمز | الصنف | الوصف |
|---|---|---|
| `+=` | assignment | add to a number, or append a str to a str |
| `-=` | assignment | subtract and assign |
| `*=` | assignment | multiply and assign |
| `/=` | assignment | divide and assign |
| `%=` | assignment | take the remainder and assign |
| `==` | comparison | equal to |
| `!=` | comparison | not equal to |
| `<=` | comparison | less than or equal to |
| `>=` | comparison | greater than or equal to |
| `+` | arithmetic | add two numbers, or join two strings into a new str (it does not add two different types) |
| `-` | arithmetic | subtract, or negate |
| `*` | arithmetic | multiply |
| `/` | arithmetic | divide |
| `%` | arithmetic | the remainder of a division |
| `!` | logical | logical not |
| `<` | comparison | less than |
| `>` | comparison | greater than |
| `=` | assignment | assignment |
| `&` | bitwise | bitwise and |
| `\|` | bitwise | bitwise or |
| `^` | bitwise | bitwise exclusive or |
| `~` | bitwise | bitwise not |
| `<<` | bitwise | shift left (by 0 to the type's width minus one; what leaves is dropped) |
| `>>` | bitwise | arithmetic shift right, keeping the sign (by 0 to the type's width minus one) |
| `and` | logical | true when both sides hold (the right side is not evaluated if the left is false) |
| `or` | logical | true when either side holds (the right side is not evaluated if the left is true) |

علامات الترقيم: `[` `]` `{` `}` `,` `:` `.` `?` `(` `)`.

المدمجات في [../stdlib/builtins.md](../stdlib/builtins.md).
