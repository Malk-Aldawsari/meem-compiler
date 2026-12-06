# فهرس رسائل الأخطاء والتحذيرات

**مولَّد** من مصادر المجمّع والمكتبة القياسية بـ`scripts/gen_handbook.py` (كل نداء يبلّغ رسالة ثابتة النص؛ `…`
موضع جزء متغير). لا يُحرَّر باليد.

- **defined** const (mndh 0.8.0): ytbah almjma in tag alrsala (`[error semantic E0123]`) wfy `--check --json`
  (الحقل `id`)، وسجلّه الواحد `message_ids.py`. لا يتغير بتحسين نص الرسالة، ولا يُعاد استعمال معرّف رسالة حُذفت.
  رسالة يكتبها البرنامج نفسه (`panic` في شيفرتك) بلا معرّف.
- **رمز الخروج:** 2 لأخطاء الترجمة (لا يُنفَّذ شيء)، 3 لأخطاء التشغيل، 1 لسطر الأوامر، 0 للتحذير (يصير 2 مع
  `--strict` إلا الاستشاري). ([cli.md](../../cli.md))
- **ما في قسم «تحذير» ورمز خروجه 2** تحذير صار **خطأ ترجمة** بسياسة التحذيرات (منذ 0.17.0،
  `my_compiler/warning_policy.py`): مرحلته في السجلّ تبقى «تحذير» لأن معرّفه لا يتغير. وما بقي منها برمز 0
  إمّا خلف `--warn-unproven` فلا يُعرض افتراضياً، وإمّا تحذير افتراضي.
- **مثال يسببها:** أول برنامج مرجعي في `tests/programs/` يطبع معرّفها؛ «—» حين لا برنامج يطبعها بعد. الأخطاء الشائعة
  بسببها وإصلاحها مشغَّلين في [common.md](common.md).
- رسائل `توليد الكود` غير رمز خارجي مفقود شبكة أمان: لا يبلغها برنامج يمرّ من الفحص الدلالي.

## أكثر الرسائل ظهوراً، بمثال

عُدّت في مخرجات البرامج المرجعية. ما ليس منها في [common.md](common.md) (هناك بسببه وإصلاحه):

### وسيط مدمجة من نوع آخر

```ميم
print(len(5))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0193] line 1:7 - 'len' only works with lists, arrays, maps and strings but the type 'i64' was found
   1 | print(len(5))
     |       ^
```

### وسيط دالة من نوع آخر

```ميم
func twice(x i64) i64:
    return x * 2
print(twice("اثنان"))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0179] line 3:13 - the argument for the parameter 'x' in the function 'twice' must be of type 'i64' but 'str' was passed
   3 | print(twice("اثنان"))
     |             ^
```

### هيكل غير معرَّف

```ميم
n = point(1, 2)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0125] line 1:5 - the function or struct 'point' is not defined
   1 | n = point(1, 2)
     |     ^~~~~
  hint: did you mean 'print'?
```

### متوقع شيء ووُجد غيره (نحوي)

```ميم
print(1 2)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[syntax error E0035] line 1:9 - expected ')' but found '2'
   1 | print(1 2)
     |         ^
  hint: did you forget to close the call bracket of 'print', or a comma ',' between the arguments?
```

### عملية لا تدعمها الأنواع

```ميم
print(true * 2)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0130] line 1:12 - the operation '*' is not supported for the types 'bool' and 'i64'
   1 | print(true * 2)
     |            ^
  hint: boolean values do not take part in arithmetic.
```

### خطأ لم يُعالَج في المستوى الأعلى

```ميم
n = try parse("ليس عدداً", i64)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[syntax error] line 1:5 - 'try' was removed in 0.19.0
   1 | n = try parse("ليس عدداً", i64)
     |     ^~~
  hint: write:  value, err = f()   and then  if err != nil:  return value, err (scripts/err2go.py converts a 0.18 program)
```

### وضع بلا_افتراضي

```ميم
no_default
q = [1, 2]
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0258] line 2:5 - a literal value that allocates from the default allocator: the unit is in no_default mode (nothing allocates from the default allocator)
   2 | q = [1, 2]
     |     ^
  hint: write it as list_of([...], a) with an explicit allocator, so it is built there directly.
```

### مفتاح غائب (تشغيل)

```ميم
q = {"ا": 1}
print(q["ب"])
```

```خطأ
رمز الخروج: 3
--- stdout ---
--- stderr ---
[runtime error E0337] line 2:8 - the key 'ب' is not in the map
  print(q["ب"])
```

### وسيط مدمجة يجب أن يكون نصاً

```ميم
print(upper(5))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0177] line 1:13 - argument number 1 to 'upper' must be a str but the type 'i64' was found
   1 | print(upper(5))
     |             ^
```

### اسم خاص بوحدة

```ميم
import math
print(math.root_c(4.0))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0168] example.me:2:12 - the module 'math' does not hold 'root_c'
   2 | print(math.root_c(4.0))
     |            ^~~~~~
  hint: what it holds: sqrt, pow, abs, abs_int, floor, ceil, round, trunc, round_to, min, max, min_int, max_int, sin, cos, tan, asin, acos, atan, atan2, to_radians, to_degrees, log, log10, log2, exp, gcd, lcm, is_nan, is_inf, format_float, format_int, pi, e
```

### حقل بلا نوع (صيغة مُزالة)

```ميم
struct point:
    x
    y i64
n = point(1, 2)
print(n.y)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0391] line 2:5 - the field 'x' in the struct 'point' has no type
   2 |     x
     |     ^
  hint: write the field's type, like: x i64 (or run --fix and it writes them for you)
```

### تعبير بلا عمل (خطأ)

```ميم
x = 1
x + 1
print(x)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0274] line 2:3 - this expression does no work as a statement of its own
   2 | x + 1
     |   ^
  hint: use print(...) to show the value, or assign it to a variable.
```

### نوع غير مسموح في توقيع خارجي

```ميم
extern "c" func length_c(n list[i64]) i64 as "strlen"
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0155] line 1:28 - the type 'list[i64]' in the parameter 'n' of the extern function 'length_c': is not passed to C
   1 | extern "c" func length_c(n list[i64]) i64 as "strlen"
     |                            ^~~~~~~~~
  hint: the types of an extern function's signature: bool, char, str, str?, owned_str, raw_pointer, c_str, void, i8, i16, i32, i64, u8, u16, u32, u64, f32, f64, byte, and pointer[a C type] (cstruct, i32...)
```

### تعريف يحجب اسماً مستورداً (خطأ)

```ميم
import math
func sqrt(x f64) f64:
    return x
print(sqrt(4.0))
```

```خطأ
رمز الخروج: 0
--- stdout ---
4.0
--- stderr ---

[semantic warning E0271] example.me:2:1 - defining the function 'sqrt' here shadows 'sqrt' imported from 'math'
   2 | func sqrt(x f64) f64:
     | ^
  hint: inside this file 'sqrt' is your definition; the imported one stays available under the qualified name math.sqrt
```

### حقل هيكل_سي بلا تخطيط C

```ميم
cstruct window:
    address str
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0108] line 2:13 - the field 'address' in the cstruct 'window' is of type 'str': it has no layout in C
   2 |     address str
     |             ^~~
  hint: a cstruct's fields are C types: i8..i32, u8..u64, i64 (int64_t), f64 and f32, pointer[...], raw_pointer and c_str, an array of those, and another cstruct. A str, a list, a map and a bool are not put in one.
```

### كسر خارج مدى العدد (تشغيل)

```ميم
import math
x = 1.0
for z in range(0, 30):
    x = x * 10000000000.0
print(math.trunc(x))
```

```خطأ
رمز الخروج: 3
--- stdout ---
--- stderr ---
[runtime error E0370] <stdlib>/math.me:88:25 - cannot convert the fraction 9.999999999999998e+299 to an integer: outside the integer range, or not a number
      return _trunc_float(x)
  the call's place in your program: example.me:5:12
  print(math.trunc(x))
```

### نص قيمته لاشيء (تشغيل)

```ميم
n = "ا" + str(1)
free(n)
print(len(n))
```

```خطأ
رمز الخروج: 3
--- stdout ---
--- stderr ---
[runtime error E0369] line 3:11 - a str whose value is nil cannot be used here (was it freed with free?)
  print(len(n))
```

### تجاوز حدود 64 بت (تشغيل)

```ميم
x = 9223372036854775807
print(x + 1)
```

```خطأ
رمز الخروج: 3
--- stdout ---
--- stderr ---
[runtime error E0341] line 2:9 - the type 'i64' overflowed in the operation '+'
  print(x + 1)
```

### قيمة حقل من نوع آخر

```ميم
struct person:
    name str
    age i64
sh = person("سارة", "ثلاثون")
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0202] line 4:21 - the value of the field 'age' is of type 'str' but the field in the struct 'person' is of type 'i64'
   4 | sh = person("سارة", "ثلاثون")
     |                     ^
```

### حقل غير موجود

```ميم
struct point:
    x i64
n = point(1)
print(n.z)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0162] line 4:9 - the struct 'point' has no field named 'z'
   4 | print(n.z)
     |         ^
  hint: the available fields: x
```

### نوع القيمة المرجعة

```ميم
func half(x i64) i64:
    return "نصف"
print(half(4))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0246] line 2:12 - the returned value's type 'str' does not match the declared return type 'i64' of the function 'half'
   2 |     return "نصف"
     |            ^
  hint: strings are not turned into numbers on their own.
```

### قيمة لا تُطبع

```ميم
func log_line() void:
    x = 1
print("الناتج: ", log_line())
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0173] line 3:19 - argument number 2 to 'print' cannot be printed: the function 'log_line' is of type 'void' and returns no value
   3 | print("الناتج: ", log_line())
     |                   ^~~
  hint: call it on a line of its own before this line, or change its return type if you want to print its result.
```

### تعديل ثابت

```ميم
const limit = 10
limit = 20
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0225] line 2:1 - the value of the constant 'limit' cannot be changed
   2 | limit = 20
     | ^~~~~
  hint: constants do not change after they are defined; use an ordinary variable if you want to change the value.
```

### مخصص من نوع آخر

```ميم
m = new(1, 5)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0256] line 1:12 - the second argument to 'new' is an allocator (of type 'allocator'), not 'i64'
   1 | m = new(1, 5)
     |            ^
  hint: the allocators: system, default, arena(parent), tracker(parent), fixed_buffer(slice).
```

### فك مؤشر قيمته لاشيء (تشغيل)

```ميم
m pointer[i64] = nil
print(deref(m))
```

```خطأ
رمز الخروج: 3
--- stdout ---
--- stderr ---
[runtime error E0368] line 2:7 - dereferencing a pointer whose value is nil (check it first: pointer != nil)
  print(deref(m))
```

### جملة غير بسيطة بعد خاتمه

```ميم
closure if true:
    print(1)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[syntax error E0022] line 1:1 - after 'closure' comes one simple statement: a function call or an assignment
   1 | closure if true:
     | ^~~~~~~
  hint: the form is:  closure free(p)   or   closure x = 0   or, for a cleanup that may fail, closure _ = f()  (its error is dropped on purpose) or  closure cleanup(...)  where 'cleanup' checks the error itself
```

### تعديل متغير عام في دالة

```ميم
counter list[i64] = [0]
x = 0
func inc() void:
    x += 1
inc()
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0084] line 4:5 - 'x' is a global variable and cannot be changed inside the function 'inc' without declaring that
   4 |     x += 1
     |     ^
  hint: add the line "global x" at the start of the function to change the global variable, or pick another name if you want a local one.
```

### نوع غير معروف

```ميم
x Numeric = 1
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0249] line 1:3 - unknown type 'Numeric'
   1 | x Numeric = 1
     |   ^~~~~~~
  hint: the available types: i64, f64 (and the other widths), str, char, bool, map, list, array, or the name of a defined struct.
```

### صيغة نوع غير صحيحة

```ميم
q list[i64, str] = []
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0195] line 1:3 - the form of the type 'list[i64, str]' is not correct
   1 | q list[i64, str] = []
     |   ^~~~
  hint: the form is: list[item_type]
```

### حقل إلزامي متروك

```ميم
struct point:
    x i64
    y i64
n = point(x = 1)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0110] line 4:5 - the field 'y' of the struct 'point' has no default value and its value must be passed
   4 | n = point(x = 1)
     |     ^~~~~
  hint: pass its value in order or by name (point(y = ...)), or give it a default value in the definition: y i64 = ...
```

### قيم مسمّاة لغير هيكل

```ميم
func add(a i64, b i64) i64:
    return a + b
print(add(a = 1, b = 2))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0135] line 3:11 - named values (name = value) are only for building structs, and 'add' is not a struct
   3 | print(add(a = 1, b = 2))
     |           ^
  hint: pass the arguments in order, or use '==' if you meant a comparison.
```

### نتيجة جديد مهملة (خطأ)

```ميم
new(5)
print("تم")
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0272] line 1:1 - the result of 'new' is dropped: the slot cannot be reached or freed after this line
   1 | new(5)
     | ^~~
  hint: assign the pointer to a variable: p = new(...)
```

### عملية بتات على غير عدد64

```ميم
print(1.5 & 1)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0198] line 1:11 - the bitwise operation '&' is only for integers but the type 'f64' was found
   1 | print(1.5 & 1)
     |           ^
  hint: the bitwise operations are on integers (in two's complement).
```

### مدمجة تحجز بلا مخصص في بلا_افتراضي

```ميم
no_default
n = str(5)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0258] line 2:5 - 'str' with no allocator allocates from the default one (or frees to it): the unit is in no_default mode (nothing allocates from the default allocator)
   2 | n = str(5)
     |     ^~~
  hint: pass the allocator last: str(..., a).
```

### نسخ على غير حاوية

```ميم
print(copy(5))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0063] line 1:12 - 'copy' works with lists, maps, structs, arrays and strings but the type 'i64' was found
   1 | print(copy(5))
     |            ^
  hint: single values are copied on assignment on their own.
```

### الوحدة لا تحوي الاسم

```ميم
import math
print(math.root_of(4.0))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0168] example.me:2:12 - the module 'math' does not hold 'root_of'
   2 | print(math.root_of(4.0))
     |            ^~~~~
  hint: what it holds: sqrt, pow, abs, abs_int, floor, ceil, round, trunc, round_to, min, max, min_int, max_int, sin, cos, tan, asin, acos, atan, atan2, to_radians, to_degrees, log, log10, log2, exp, gcd, lcm, is_nan, is_inf, format_float, format_int, pi, e
```

### العامل .. ملغى

```ميم
print("ا" .. "ب")
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0005] line 1:11 - the '..' operator was removed from the language: use "+" between two strings, or a comma inside print
   1 | print("ا" .. "ب")
     |           ^~
  hint: "the number " + str(5) or print("the number ", 5)
```

### نص غير مغلق

```ميم
print("mrhba)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0007] line 1:7 - an unclosed double quote
   1 | print("mrhba)
     |       ^~~~~~~
  hint: add a " at the end of the text.
```

### تعبير غير مكتمل

```ميم
x = 1 +
print(x)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[syntax error E0024] line 1:8 - an incomplete expression: expected a value but found the end of the line
   1 | x = 1 +
     |        ^
  hint: complete the expression with a value or a variable (after '=' or '+', say).
```

### وحدة في موضع قيمة

```ميم
import math
x = math
print(x)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0090] example.me:2:5 - 'math' is an imported module, not a value
   2 | x = math
     |     ^~~~
  hint: write what you want from it after the dot: math.name or math.function(...)
```

### نوع بلا أنواع عناصر يأخذها

```ميم
x i64[str] = 1
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0156] line 1:3 - the type 'i64' does not take item types in brackets
   1 | x i64[str] = 1
     |   ^~~
  hint: the brackets are for containers and pointers only: list[i64] map[str, i64] array[i64, 3] pointer[i64]
```

### مقارنة غير مدعومة

```ميم
enum color:
    red
    green
print(color.red < color.green)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0146] line 4:17 - the comparison '<' is not supported for the type 'color'
   4 | print(color.red < color.green)
     |                 ^
  hint: declare 'impl Comparable' in the type's definition and define  func <(a color, b color) bool
```

### هيكل معرّف مرتين

```ميم
struct point:
    x i64
struct point:
    y i64
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0165] line 3:1 - the struct 'point' is already defined (line 1)
   3 | struct point:
     | ^
  hint: struct names are unique in the whole program even when they are defined inside different functions; pick another name.
```

### مقارنة نوعين مختلفين

```ميم
print(1 == "1")
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0229] line 1:9 - cannot compare the different types 'i64' and 'str'
   1 | print(1 == "1")
     |         ^~
```

### عناصر من أنواع مختلفة

```ميم
q = [1, "اثنان", 3]
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0187] line 1:5 - every item of the list must be of the same type (expected 'i64' and found 'str')
   1 | q = [1, "اثنان", 3]
     |     ^
```

### مصفوفة بحجم مخالف

```ميم
m array[i64, 3] = [1, 2]
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0143] line 1:19 - the array is declared with size 3 but the value holds 2 items
   1 | m array[i64, 3] = [1, 2]
     |                   ^
  hint: how many items are in the brackets must equal the size written in the type.
```

### متغير الحلقة بنوع آخر

```ميم
z = "نص"
for z in range(0, 3):
    print(z)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0232] line 2:5 - the loop variable 'z' was defined earlier with the type 'str' and cannot take items of type 'i64'
   2 | for z in range(0, 3):
     |     ^
  hint: pick another name for the loop variable.
```

### هيكل يحوي نفسه

```ميم
struct node:
    value i64
    next node
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0166] line 3:10 - the struct 'node' holds itself by value in the field 'next' (its size would be infinite)
   3 |     next node
     |          ^~~~
  hint: to refer to a struct of the same type use pointer[node], and for several of them list[node].
```

### دمج على غير قائمة نصوص

```ميم
print(join([1, 2], ","))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0171] line 1:12 - argument number 1 to 'join' must be a list of strings but the type 'list[i64]' was found
   1 | print(join([1, 2], ","))
     |            ^
  hint: convert the items into strings first with str() and add them to a list of strings.
```

### اضف على غير قائمة

```ميم
n = "نص"
append(n, "س")
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0042] line 2:1 - 'append' only works with lists but 'n' is of type 'str'
   2 | append(n, "س")
     | ^
```

### خطوة مدى صفر

```ميم
for z in range(0, 10, 0):
    print(z)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0192] line 1:23 - the step of 'range' cannot be zero
   1 | for z in range(0, 10, 0):
     |                       ^
  hint: use a positive step to count up, or a negative one to count down.
```

### أمر في موضع قيمة

```ميم
x = print("ا")
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0068] line 1:5 - 'print' is a command, not a function that returns a value
   1 | x = print("ا")
     |     ^~~~~
  hint: use it as a statement of its own only.
```


## lexical

| المعرّف | الرسالة | رمز الخروج | المصدر | مثال يسببها |
|---|---|---|---|---|
| `E0001` | '\u…' is half a surrogate pair, not a character | 2 | `lexer.py (unescape)` | — |
| `E0002` | the character '…' is not supported | 2 | `lexer.py (tokenize)` | `tests/programs/errors/comment_hash_removed.me` |
| `E0003` | a single-quoted character must hold exactly one character | 2 | `lexer.py (tokenize)` | — |
| `E0004` | the form '\…' needs … hex digits after it | 2 | `lexer.py (unescape)` | `tests/programs/errors/lexical_form_numeric.me` |
| `E0005` | the '..' operator was removed from the language: use "+" between two strings, or a comma inside print | 2 | `lexer.py (tokenize)` | `tests/programs/errors/colon_cancelled.me` |
| `E0006` | the indentation (…) does not match any earlier level | 2 | `lexer.py (tokenize)` | `tests/programs/errors/lexical_indent_leading.me` |
| `E0007` | an unclosed double quote | 2 | `lexer.py (tokenize)` | `tests/programs/errors/lexical_str_not_closed.me` |
| `E0008` | an unclosed single quote | 2 | `lexer.py (tokenize)` | — |
| `E0384` | the file … is not UTF-8 (an invalid byte 0x… at position …) | 2 | `main.py (decode_source)` | `tests/programs/safety/encoding_not_valid.me` |
| `E0432` | '...' (a variable number of arguments) is not supported: Meem has no variadic functions, and neither does an "extern" declaration | 2 | `lexer.py (tokenize)` | `tests/programs/errors/lexical_three_dots.me` |
| `E0434` | the bracket '…' was opened on line … and never closed | 2 | `lexer.py (tokenize)` | `tests/programs/errors/bracket_not_closes.me` |
| `E0475` | the … literal '…' is incomplete or holds something that is not one of its digits | 2 | `lexer.py (tokenize)` | `tests/programs/errors/literal_hex_missing.me` |
| `E0538` | the character '…' is not supported in a name | 2 | `lexer.py (tokenize)` | — |
| `E0539` | an unclosed '/*' comment | 2 | `lexer.py (tokenize)` | `tests/programs/errors/comment_not_closed.me` |

## syntax

| المعرّف | الرسالة | رمز الخروج | المصدر | مثال يسببها |
|---|---|---|---|---|
| `E0009` | 'errors:' needs at least one error name on a following line | 2 | `parser.py (_parse_statement)` | — |
| `E0010` | 'iferr' does not chain: handle the error once | 2 | `parser.py (parse_catch)` | — |
| `E0011` | one error name per line | 2 | `parser.py (_parse_statement)` | — |
| `E0012` | the expression is deeper than the compiler supports (more than … levels of brackets or chained operations) | 2 | `parser.py (too_complex)` | `tests/programs/safety/brackets_deeper_from_limit.me` |
| `E0013` | the enum '…' needs at least one member on a following line | 2 | `parser.py (_parse_statement)` | — |
| `E0014` | an extern function is a declaration with no body: no ':' after it | 2 | `parser.py (_parse_statement)` | `tests/programs/errors/syntax_extern.me` |
| `E0015` | nested functions are not supported: a function defined inside the function '…' | 2 | `parser.py (_parse_statement)` | `tests/programs/errors/function_inside_function.me` |
| `E0016` | the left side of '=' cannot be assigned to | 2 | `parser.py (_parse_statement)` | — |
| `E0017` | the left side of '…' cannot be modified | 2 | `parser.py (_parse_statement)` | `tests/programs/errors/syntax_builtin.me` |
| `E0018` | named values (name = value) are only for building structs, not for calling a function pointer | 2 | `parser.py (parse_primary)` | — |
| `E0019` | the line ended abruptly: expected … | 2 | `parser.py (consume)` | `tests/programs/errors/syntax_builtin.me` |
| `E0020` | the file ended before the expression was complete: expected a value or an expression | 2 | `parser.py (parse_primary)` | — |
| `E0021` | the file ended before the statement was complete: expected … | 2 | `parser.py (consume)` | — |
| `E0022` | after 'closure' comes one simple statement: a function call or an assignment | 2 | `parser.py (_parse_statement)` | `tests/programs/errors/closure_errors.me` |
| `E0023` | the blocks nest deeper than the compiler supports (more than … levels) | 2 | `parser.py (parse_block)` | `tests/programs/safety/blocks_deeper_from_limit.me` |
| `E0024` | an incomplete expression: expected a value but found … | 2 | `parser.py (parse_primary)` | `tests/programs/errors/syntax_multi.me` |
| `E0025` | an invalid field definition inside the struct | 2 | `parser.py (parse_struct_field)` | — |
| `E0026` | a token that is not valid in this place: … | 2 | `parser.py (parse_primary)` | — |
| `E0027` | an unexpected token … after the end of the statement | 2 | `parser.py (parse_statement)` | `tests/programs/extern/str_c.me` |
| `E0028` | one member per line: name, or name(field type), or name = value | 2 | `parser.py (_parse_statement)` | — |
| `E0029` | expected 'case' inside a 'match' block but found … | 2 | `parser.py (_parse_statement)` | — |
| `E0030` | expected a call or an assignment after 'closure' | 2 | `parser.py (_parse_statement)` | `tests/programs/errors/closure_errors.me` |
| `E0031` | expected the function's name in C between quotes after 'as' | 2 | `parser.py (_parse_statement)` | `tests/programs/errors/syntax_extern3.me` |
| `E0032` | expected a module name or a file path after 'import' | 2 | `parser.py (_parse_statement)` | — |
| `E0034` | expected a fallback value or "name:" after 'iferr' | 2 | `parser.py (parse_catch)` | — |
| `E0035` | expected … but found … | 2 | `parser.py (consume)` | `tests/programs/errors/bracket_no_matches.me` |
| `E0036` | … needs a body (a block) after the colon | 2 | `parser.py (_parse_block)` | — |
| `E0385` | the program is deeper than the compiler supports (very deep nesting in the expressions or the blocks) | 2 | `main.py (too_deep_error)` | — |
| `E0386` | an extra comma in the arguments of '…': there is no value after it | 2 | `parser.py (extra_comma_error)` | `tests/programs/errors/syntax_comma_trailing.me` |
| `E0387` | an extra comma in the arguments of '…': there is no value before it | 2 | `parser.py (extra_comma_error)` | `tests/programs/errors/syntax_comma_trailing.me` |
| `E0433` | '…' is a reserved word and cannot be a name | 2 | `parser.py (check_name)` | `tests/programs/errors/context_stderr.me` |
| `E0442` | '?' once: an optional type is not optional again | 2 | `parser.py (parse_type)` | — |
| `E0448` | 'from' comes before 'with': error.name from e with values | 2 | `parser.py (parse_error_context)` | `tests/programs/errors/context_errors_sort.me` |
| `E0474` | '…' is a builtin's name and cannot be the name of a variable or a parameter | 2 | `parser.py (binding)` | `tests/programs/errors/name_builtin_as_param.me` |
| `E0479` | an opaque struct with no fields cannot be packed | 2 | `parser.py (_parse_statement)` | — |
| `E0483` | the value of the enum member '…' is an integer literal | 2 | `parser.py (_parse_statement)` | — |
| `E0484` | a tuple has two fields or more | 2 | `parser.py (parse_tuple_type)` | `tests/programs/errors/tuple_with_field_one.me` |
| `E0485` | the field '…' is repeated in the tuple | 2 | `parser.py (parse_tuple_type)` | — |
| `E0505` | expected ',' or ']' after the type-parameter name | 2 | `parser.py (parse_type_params)` | `tests/programs/errors/generic_errors.me` |
| `E0511` | the cstruct '…' cannot be generic | 2 | `parser.py (_parse_statement)` | `tests/programs/errors/struct_c_generic.me` |
| `E0515` | the extern function '…' cannot be generic | 2 | `parser.py (_parse_statement)` | `tests/programs/errors/extern_generic.me` |
| `E0525` | the trait '…' takes one type parameter | 2 | `parser.py (_parse_statement)` | — |
| `E0526` | the trait '…' needs a function signature on a following line | 2 | `parser.py (_parse_statement)` | — |
| `E0527` | a trait's lines are function signatures with no body | 2 | `parser.py (_parse_statement)` | — |
| `E0528` | one signature per line, with no ':' and no body | 2 | `parser.py (_parse_statement)` | — |
| `E0529` | the trait '…' has no signatures | 2 | `parser.py (_parse_statement)` | — |
| `E0530` | the cstruct '…' does not implement traits | 2 | `parser.py (_parse_statement)` | — |
| `—` | 'iferr' was removed in 0.19.0 | 2 | `parser.py (parse_catch)` | — |
| `—` | the '!T' return type was removed in 0.19.0 | 2 | `parser.py (_parse_type_base)` | — |
| `—` | 'err_closure' was removed in 0.19.0 | 2 | `parser.py (_parse_statement)` | — |
| `—` | 'try' was removed in 0.19.0 | 2 | `parser.py (parse_unary)` | — |
| `—` | every field of a tuple has a name | 2 | `parser.py (parse_return_type)` | — |
| `—` | 'error?' comes last in the return type | 2 | `parser.py (parse_return_type)` | — |
| `—` | the field '…' is repeated in the return type | 2 | `parser.py (parse_return_type)` | — |
| `—` | with two values or more every one of them has a name | 2 | `parser.py (parse_return_type)` | — |

## semantic

| المعرّف | الرسالة | رمز الخروج | المصدر | مثال يسببها |
|---|---|---|---|---|
| `E0037` | '+' on two non-constant strings allocates from the default allocator | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | — |
| `E0038` | '+=' on a str allocates from the default allocator | 2 | `semantic_analyzer.py (visit_AugAssignNode)` | — |
| `E0039` | 'errors:' is only at the top level of the file | 2 | `semantic_analyzer.py (visit_ErrorSetNode)` | — |
| `E0040` | 'return' cannot be used outside a function | 2 | `semantic_analyzer.py (visit_ReturnNode)` | `tests/programs/errors/error_not_handles.me` |
| `E0041` | 'append' only works with lists but the type '…' was found | 2 | `builtin_funcs.py (emit)` | — |
| `E0042` | 'append' only works with lists but … is of type '…' | 2 | `builtin_funcs.py (check)` | `tests/programs/errors/semantic_builtin.me` |
| `E0043` | 'default' is named | 2 | `semantic_analyzer.py (visit_VarNode)` | — |
| `E0044` | 'no_default' is a header written at the top of the file before any statement | 2 | `semantic_analyzer.py (visit_NoDefaultNode)` | `tests/programs/errors/no_default_errors.me` |
| `E0045` | 'unchecked' comes before an assignment to an item: unchecked container[index] = value | 2 | `semantic_analyzer.py (analyze_statement)` | — |
| `E0046` | 'unchecked' comes before an indexing or a conversion to a fixed-size type: unchecked container[index], unchecked i8(x) | 2 | `semantic_analyzer.py (visit_UncheckedNode)` | `tests/programs/errors/layer_low_errors.me` |
| `E0047` | 'skip' cannot be used outside a loop | 2 | `semantic_analyzer.py (visit_ContinueNode)` | — |
| `E0048` | 'enum' is only at the top level of the file | 2 | `semantic_analyzer.py (visit_EnumDefNode)` | — |
| `E0049` | 'stop' cannot be used outside a loop | 2 | `semantic_analyzer.py (visit_BreakNode)` | `tests/programs/errors/semantic_multi.me` |
| `E0050` | 'new' with no allocator allocates from the default one | 2 | `semantic_analyzer.py (analyze_new)` | — |
| `E0051` | 'try' on an expression that cannot fail (its type is '…') | 2 | `semantic_analyzer.py (visit_TryNode)` | — |
| `E0052` | 'try' in the function '…', which does not return an error (its type is '…') | 2 | `semantic_analyzer.py (visit_TryNode)` | — |
| `E0053` | 'err_closure' in the function '…', which does not return an error | 2 | `semantic_analyzer.py (visit_DeferNode)` | — |
| `E0054` | 'sort' on a list whose items are '…' is not supported | 2 | `collection_builtins.py (check)` | `tests/programs/errors/functions_main_errors.me` |
| `E0055` | 'slice' takes a pointer to a block but '…' was found | 2 | `lowlevel.py (check)` | `tests/programs/errors/layer_low_errors.me` |
| `E0056` | 'raw_slice' takes a raw_pointer but '…' was found | 2 | `lowlevel.py (check)` | — |
| `E0057` | 'global' is only used inside functions | 2 | `semantic_analyzer.py (visit_GlobalDeclNode)` | `tests/programs/errors/semantic_batch_a.me` |
| `E0058` | 'list_of' takes a list, not '…' | 2 | `builtin_funcs.py (check)` | `tests/programs/errors/containers_with_allocator_errors.me` |
| `E0059` | 'piece' takes a slice but '…' was found | 2 | `lowlevel.py (check)` | `tests/programs/errors/layer_low_errors.me` |
| `E0060` | 'fixed_buffer' takes a slice[byte], not '…' | 2 | `allocators.py (check)` | `tests/programs/errors/layer_low_errors.me` |
| `E0061` | 'range' is only used in the head of a 'for' loop | 2 | `builtin_funcs.py (emit)` | `tests/programs/errors/semantic_builtin.me` |
| `E0062` | 'from_c_str' takes a c_str (pointer[u8]) but '…' was found | 2 | `lowlevel.py (check)` | `tests/programs/errors/str_c_errors.me` |
| `E0063` | 'copy' works with lists, maps, structs, arrays and strings but the type '…' was found | 2 | `builtin_funcs.py (check)` | `tests/programs/errors/containers_with_allocator_errors.me` |
| `E0064` | 'copy' does not work with the type '…' | 2 | `builtin_funcs.py (emit)` | — |
| `E0065` | 'c_str' takes a str but '…' was found | 2 | `lowlevel.py (check)` | `tests/programs/errors/str_c_errors.me` |
| `E0066` | 'iferr value' on a '!void' expression, which has no result | 2 | `semantic_analyzer.py (visit_CatchNode)` | — |
| `E0067` | 'iferr' after an expression that cannot fail and is never nil (its type is '…') | 2 | `semantic_analyzer.py (visit_CatchNode)` | — |
| `E0068` | '…' is a command, not a function that returns a value | 2 | `semantic_analyzer.py (analyze_value)` | `tests/programs/errors/semantic_builtin.me` |
| `E0069` | '…' is a function's name, not a variable | 2 | `semantic_analyzer.py (undefined_name_error)` | — |
| `E0070` | '…' is a struct's name, not a variable | 2 | `semantic_analyzer.py (undefined_name_error)` | — |
| `E0071` | '…' is a standard module's name, and the project has a file with the same name: … | 2 | `modules.py (locate)` | — |
| `E0072` | '…' with no allocator allocates from the default one (or frees to it) | 2 | `semantic_analyzer.py (analyze_builtin)` | — |
| `E0073` | '…' takes … but the type '…' was found | 2 | `collection_builtins.py (_check_container_search)` | `tests/programs/errors/functions_main_errors.me` |
| `E0074` | '…' needs a pointer but the argument is of type '…' | 2 | `builtin_funcs.py (_require_pointer)` | `tests/programs/errors/semantic_extern.me` |
| `E0075` | '…' converts a number, not '…' | 2 | `lowlevel.py (check)` | `tests/programs/errors/semantic_builtin.me` |
| `E0076` | '…' works with lists but the type '…' was found | 2 | `collection_builtins.py (_require_list)` | `tests/programs/errors/semantic_sort_b.me` |
| `E0077` | '…' only works with maps but the type '…' was found | 2 | `builtin_funcs.py (_check_dict_and_key)` | `tests/programs/errors/semantic_builtin.me` |
| `E0078` | '…' works with maps but the type '…' was found | 2 | `collection_builtins.py (check)` | `tests/programs/errors/functions_main_errors.me` |
| `E0079` | '…' is only used in the head of a 'for' loop | 2 | `semantic_analyzer.py (analyze_builtin)` | — |
| `E0080` | '…' is private to the module '…' (defined there with 'private') | 2 | `modules.py (qualified)` | `tests/programs/multi/11b_private_error.me` |
| `E0081` | '…' on a list whose items are '…' is not supported | 2 | `collection_builtins.py (_check_container_search)` | `tests/programs/errors/functions_main_errors.me` |
| `E0082` | '…' is not a module imported in this file | 2 | `semantic_analyzer.py (visit_CallExprNode)` | `tests/programs/errors/semantic_call_expression.me` |
| `E0083` | '…' is a variable private to the module '…' | 2 | `modules.py (qualified)` | `tests/programs/multi/11b_private_error.me` |
| `E0084` | '…' is a global variable and cannot be changed inside the function '…' without declaring that | 2 | `semantic_analyzer.py (global_write_error)` | `tests/programs/errors/semantic_batch_a.me` |
| `E0085` | '…' is a variable of type '…': it does not hold the error | 2 | `semantic_analyzer.py (visit_CatchNode)` | — |
| `E0086` | '…' is a variable, not a function | 2 | `semantic_analyzer.py (visit_FuncCallNode)` | — |
| `E0087` | '…' is defined locally in the function before it is declared global | 2 | `semantic_analyzer.py (visit_GlobalDeclNode)` | `tests/programs/errors/semantic_batch_a.me` |
| `E0088` | '…' is of type '…' and is not a function to call | 2 | `semantic_analyzer.py (visit_CallExprNode)` | `tests/programs/errors/semantic_call_expression.me` |
| `E0089` | '…' of type '…' …, got … | 2 | `semantic_analyzer.py (analyze_indirect_call)` | `tests/programs/errors/pointer_func_errors.me` |
| `E0090` | '…' is an imported module, not a value | 2 | `semantic_analyzer.py (undefined_name_error)` | `tests/programs/multi/18c_module_as_value.me` |
| `E0091` | '…' …, got … | 2 | `semantic_analyzer.py (analyze_builtin)` | `tests/programs/errors/semantic_builtin.me` |
| `E0092` | '…(...)' takes the member's number only | 2 | `semantic_analyzer.py (visit_FuncCallNode)` | — |
| `E0093` | '…(...)' takes a number (the member's number from 0), not '…' | 2 | `semantic_analyzer.py (visit_FuncCallNode)` | `tests/programs/errors/enum_errors.me` |
| `E0094` | '….…' is a constant, not a function | 2 | `modules.py (qualified)` | — |
| `E0095` | '….…' is a function or a struct, not a constant | 2 | `modules.py (qualified)` | `tests/programs/multi/18b_errors_name_qualified.me` |
| `E0096` | the parameter name '…' is repeated in the function '…' | 2 | `semantic_analyzer.py (visit_FuncDefNode)` | `tests/programs/errors/semantic_extern.me` |
| `E0097` | the name '…' is already used for a struct | 2 | `semantic_analyzer.py (visit_FuncDefNode)` | — |
| `E0098` | the name '…' is used for two modules imported in this file | 2 | `modules.py (load_module)` | `tests/programs/multi/18_errors_import.me` |
| `E0099` | the name '…' is already defined | 2 | `semantic_analyzer.py (visit_ExternFuncNode)` | `tests/programs/errors/semantic_extern.me` |
| `E0100` | the name '…' is defined in more than one imported file: … | 2 | `semantic_analyzer.py (imported_constant)` | `tests/programs/multi/12b_structs_error.me` |
| `E0101` | the name '…' is already defined as a struct | 2 | `semantic_analyzer.py (visit_EnumDefNode)` | — |
| `E0102` | the enum '…' has no member named '…' | 2 | `semantic_analyzer.py (analyze_generic_enum_ctor)` | `tests/programs/errors/enum_errors.me` |
| `E0103` | the enum '…' is already defined (line …) | 2 | `semantic_analyzer.py (visit_EnumDefNode)` | — |
| `E0104` | the enum '…' is defined in more than one imported file: … | 2 | `modules.py (enum_name)` | `tests/programs/multi/25b_enum_imported_error.me` |
| `E0105` | the constant '…' is not defined in its module | 2 | `semantic_analyzer.py (visit_VarNode)` | — |
| `E0106` | the field '…' has no default value and comes after the field '…', which has one | 2 | `semantic_analyzer.py (visit_StructDefNode)` | `tests/programs/errors/field_required_after_default.me` |
| `E0107` | the field '…' in the cstruct '…' has no type | 2 | `semantic_analyzer.py (visit_StructDefNode)` | `tests/programs/errors/struct_c_errors.me` |
| `E0108` | the field '…' in the cstruct '…' is of type '…': it has no layout in C | 2 | `semantic_analyzer.py (check_c_field)` | `tests/programs/errors/struct_c_errors.me` |
| `E0109` | the field '…' is repeated in the struct '…' | 2 | `semantic_analyzer.py (visit_StructDefNode)` | — |
| `E0110` | the field '…' of the struct '…' has no default value and its value must be passed | 2 | `semantic_analyzer.py (analyze_struct_init)` | `tests/programs/errors/field_required_left.me` |
| `E0111` | the error '…' is not defined | 2 | `semantic_analyzer.py (visit_ErrorValueNode)` | — |
| `E0112` | the error '…' is repeated in 'errors:' | 2 | `semantic_analyzer.py (visit_ErrorSetNode)` | — |
| `E0113` | the error '…' is from the standard set: it is not defined again | 2 | `semantic_analyzer.py (visit_ErrorSetNode)` | — |
| `E0114` | the function '…' returns '!void': either 'return' alone or 'return error.name' | 2 | `semantic_analyzer.py (fallible_return)` | — |
| `E0117` | the function '…' returns '…' in one place and '…' in another | 2 | `semantic_analyzer.py (check_container_return)` | `tests/programs/errors/semantic_batch_a.me` |
| `E0118` | the function '…' is not defined | 2 | `semantic_analyzer.py (visit_FuncCallNode)` | — |
| `E0119` | the function '…' cannot be taken as a value: its parameter or return types are not fully specified | 2 | `semantic_analyzer.py (function_value)` | `tests/programs/errors/function_global_value.me` |
| `E0120` | the function '…' is declared with the return type '…' but it returns no value | 2 | `semantic_analyzer.py (instantiate)` | `tests/programs/errors/semantic_batch_a.me` |
| `E0121` | the function '…' is of type 'void' and returns no value that can be used | 2 | `semantic_analyzer.py (analyze_value)` | `tests/programs/features/no_returns_in_iferr.me` |
| `E0122` | the function '…' is of type 'void' and cannot return a value | 2 | `semantic_analyzer.py (visit_ReturnNode)` | — |
| `E0123` | the function '…' must return a value of type '…' | 2 | `semantic_analyzer.py (visit_ReturnNode)` | — |
| `E0124` | the function '…' …, got … | 2 | `semantic_analyzer.py (analyze_extern_call)` | `tests/programs/errors/allocator_errors_compile.me` |
| `E0125` | the function or struct '…' is not defined | 2 | `semantic_analyzer.py (visit_FuncCallNode)` | `tests/programs/errors/convert_removed.me` |
| `E0126` | the extern function '…' cannot be taken as a value | 2 | `semantic_analyzer.py (function_value)` | `tests/programs/errors/pointer_func_errors.me` |
| `E0127` | the left side of '…' cannot be assigned to: the result of calling '…' is not a place | 2 | `semantic_analyzer.py (require_deref_target)` | `tests/programs/errors/semantic_pointers.me` |
| `E0128` | the number is too large | 2 | `semantic_analyzer.py (visit_NumberNode)` | — |
| `E0129` | the member '…' is repeated in the enum '…' | 2 | `semantic_analyzer.py (visit_EnumDefNode)` | `tests/programs/errors/enum_errors.me` |
| `E0130` | the operation '…' is not supported for the types '…' and '…' | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | `tests/programs/errors/semantic_batch_a.me` |
| `E0131` | the default branch 'case _' is repeated | 2 | `semantic_analyzer.py (visit_SwitchNode)` | — |
| `E0132` | the index must be an integer but '…' was found | 2 | `semantic_analyzer.py (index_low_level)` | — |
| `E0133` | the index … is outside the array's bounds (the size is …) | 2 | `semantic_analyzer.py (_check_array_bounds)` | — |
| `E0134` | division by zero | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | `tests/programs/errors/semantic_batch_a.me` |
| `E0135` | named values (name = value) are only for building structs, and '…' is not a struct | 2 | `semantic_analyzer.py (visit_FuncCallNode)` | `tests/programs/errors/semantic_extern.me` |
| `E0136` | the value is of type '…' and the list's items are '…' | 2 | `collection_builtins.py (_check_container_search)` | — |
| `E0137` | the pointer of type '…' has no fields | 2 | `semantic_analyzer.py (_struct_field)` | `tests/programs/errors/semantic_pointers.me` |
| `E0138` | the variable '…' is not defined in this scope | 2 | `semantic_analyzer.py (undefined_name_error)` | `tests/programs/check/str_errors.me` |
| `E0139` | the variable '…' is not defined: an assignment in 'closure' does not define a new variable | 2 | `semantic_analyzer.py (visit_DeferNode)` | `tests/programs/errors/closure_variable_new.me` |
| `E0140` | the variable '…' was defined earlier with the type '…' and cannot be defined again with the type '…' | 2 | `semantic_analyzer.py (visit_AssignNode)` | — |
| `E0141` | the variable or constant '…' is already defined in this scope | 2 | `semantic_analyzer.py (visit_ConstAssignNode)` | — |
| `E0142` | an array needs at least one item | 2 | `semantic_analyzer.py (visit_ArrayNode)` | — |
| `E0143` | the array is declared with size … but the value holds … | 2 | `semantic_analyzer.py (list_literal)` | `tests/programs/errors/semantic_types.me` |
| `E0144` | the parameter '…' in the extern function '…' is a function C will call: pass the name of a defined function directly | 2 | `semantic_analyzer.py (analyze_extern_call)` | `tests/programs/errors/pointer_func_errors.me` |
| `E0145` | the logical operator '…' needs boolean values but the type '…' was found | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | — |
| `E0146` | the comparison '…' is not supported for the type '…' | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | `tests/programs/errors/enum_errors.me` |
| `E0147` | comparing lists, arrays, maps and structs directly is not supported | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | — |
| `E0148` | the imported file '…' is not UTF-8 | 2 | `modules.py (resolve_import)` | — |
| `E0149` | the imported file does not exist: … | 2 | `modules.py (locate)` | `tests/programs/multi/18_errors_import.me` |
| `E0150` | the position in '…' is an integer, not '…' | 2 | `collection_builtins.py (_require_index)` | `tests/programs/errors/functions_main_errors.me` |
| `E0151` | the type 'slice' needs its item type | 2 | `semantic_analyzer.py (resolve_declared)` | — |
| `E0152` | the type 'pointer' needs its pointee type | 2 | `semantic_analyzer.py (resolve_declared)` | `tests/programs/errors/semantic_pointers.me` |
| `E0153` | the type '…' is not fully specified or does not fit here | 2 | `semantic_analyzer.py (type_argument)` | — |
| `E0154` | the type '…' in a function passed to C is not supported | 2 | `semantic_analyzer.py (c_type)` | `tests/programs/errors/pointer_func_errors.me` |
| `E0155` | the type '…' in … of the extern function '…': … | 2 | `semantic_analyzer.py (c_type)` | `tests/programs/errors/semantic_extern.me` |
| `E0156` | the type '…' does not take item types in brackets | 2 | `semantic_analyzer.py (resolve_container_type)` | `tests/programs/errors/semantic_did_you_mean.me` |
| `E0157` | the type '…' does not support indexing | 2 | `semantic_analyzer.py (_index_container_error)` | `tests/programs/errors/semantic_strings_and_copy.me` |
| `E0158` | the type '…' has no fields | 2 | `semantic_analyzer.py (_struct_field)` | `tests/programs/errors/semantic_did_you_mean.me` |
| `E0159` | the type '…' is only a function's return type | 2 | `semantic_analyzer.py (resolve_declared)` | — |
| `E0161` | the struct '…' is not defined | 2 | `semantic_analyzer.py (visit_StructInitNode)` | — |
| `E0162` | the struct '…' has no field named '…' | 2 | `semantic_analyzer.py (_struct_field)` | `tests/programs/errors/semantic_did_you_mean.me` |
| `E0163` | the struct '…' is defined after '…' and is not held by value before it is defined | 2 | `semantic_analyzer.py (check_field_references)` | `tests/programs/errors/semantic_structs_nominal.me` |
| `E0164` | the struct '…' is defined in more than one imported file: … | 2 | `modules.py (type_name)` | `tests/programs/multi/12b_structs_error.me` |
| `E0165` | the struct '…' is already defined (line …) | 2 | `semantic_analyzer.py (visit_StructDefNode)` | `tests/programs/errors/semantic_structs_nominal.me` |
| `E0166` | the struct '…' holds itself by value in the field '…' (its size would be infinite) | 2 | `semantic_analyzer.py (check_field_references)` | `tests/programs/errors/semantic_structs_nominal.me` |
| `E0167` | the module '…' does not exist | 2 | `modules.py (locate)` | `tests/programs/multi/18_errors_import.me` |
| `E0168` | the module '…' does not hold '…' | 2 | `modules.py (qualified)` | `tests/programs/errors/semantic_math.me` |
| `E0169` | the module '…' holds no struct named '…' | 2 | `modules.py (type_expr)` | `tests/programs/multi/12b_structs_error.me` |
| `E0170` | the module '…' is refused by the --no-system option | 2 | `semantic_analyzer.py (check_system_imports)` | — |
| `E0171` | argument number 1 to 'join' must be a list of strings but the type '…' was found | 2 | `builtin_funcs.py (check)` | `tests/programs/errors/semantic_strings_and_copy.me` |
| `E0172` | argument number … to 'concat' is of type '…' and is not joined into a str | 2 | `builtin_funcs.py (check)` | `tests/programs/errors/strings_with_allocator_errors.me` |
| `E0173` | argument number … to '…' cannot be printed: … | 2 | `semantic_analyzer.py (analyze_joined_arg)` | `tests/programs/errors/semantic_print_args.me` |
| `E0174` | argument number … to '…' is of type '…' and cannot be put in a message | 2 | `builtin_funcs.py (check)` | `tests/programs/errors/semantic_print_args.me` |
| `E0175` | argument number … to '…' must be '…', not '…' | 2 | `std_intrinsics.py (_expect)` | — |
| `E0176` | argument number … to '…' must be of type '…' but '…' was passed | 2 | `semantic_analyzer.py (analyze_indirect_call)` | `tests/programs/errors/pointer_func_errors.me` |
| `E0177` | argument number … to '…' must be a str but the type '…' was found | 2 | `collection_builtins.py (_require_text)` | `tests/programs/errors/functions_main_errors.me` |
| `E0178` | argument number … to '…' must be … but the type '…' was found | 2 | `builtin_funcs.py (_require)` | `tests/programs/errors/semantic_strings_and_copy.me` |
| `E0179` | the argument for the parameter '…' in the function '…' must be of type '…' but '…' was passed | 2 | `semantic_analyzer.py (analyze_call)` | `tests/programs/errors/semantic_functions_and_structs.me` |
| `E0180` | the argument for the parameter '…' in the extern function '…' must be of type '…' (…) but '…' was passed | 2 | `semantic_analyzer.py (analyze_extern_call)` | `tests/programs/errors/semantic_extern.me` |
| `E0181` | the argument here is a written type (i64, byte, a struct's name, pointer[...], slice[...]), not a value | 2 | `semantic_analyzer.py (written)` | — |
| `E0182` | an 'extern' declaration is only at the top level of the file, not inside a function | 2 | `semantic_analyzer.py (visit_ExternFuncNode)` | `tests/programs/errors/semantic_extern.me` |
| `E0183` | an 'extern' declaration is refused by the --no-ffi option | 2 | `semantic_analyzer.py (visit_ExternFuncNode)` | `tests/programs/extern/PermissionDenied.me` |
| `E0184` | could not settle what the function '…' returns at this recursive call | 2 | `semantic_analyzer.py (analyze_call)` | `tests/programs/errors/semantic_batch_a.me` |
| `E0185` | your definition of '…'… shadows '…' imported from '…' in the whole file, and it is not defined yet at this line | 2 | `semantic_analyzer.py (raise_if_shadowing_definition_comes_later)` | `tests/programs/stdlib/math_shadow_before_definition.me` |
| `E0186` | an 'import' statement after other statements | 2 | `modules.py (load_module)` | `tests/programs/multi/18_errors_import.me` |
| `E0187` | every item of … must be of the same type (expected '…' and found '…') | 2 | `semantic_analyzer.py (_unify_element_types)` | `tests/programs/errors/semantic_multi.me` |
| `E0188` | an array's size must be 1 or more | 2 | `semantic_analyzer.py (resolve_container_type)` | `tests/programs/errors/semantic_types.me` |
| `E0189` | an array's size must be an integer but '…' was found | 2 | `semantic_analyzer.py (visit_ArrayNode)` | — |
| `E0190` | the bounds of 'range' must be integers but the type '…' was found | 2 | `builtin_funcs.py (check)` | `tests/programs/errors/semantic_builtin.me` |
| `E0191` | a piece's two bounds are integers, not '…' | 2 | `lowlevel.py (check)` | — |
| `E0192` | the step of 'range' cannot be zero | 2 | `builtin_funcs.py (check)` | `tests/programs/errors/semantic_batch_a.me` |
| `E0193` | 'len' only works with lists, arrays, maps and strings but the type '…' was found | 2 | `builtin_funcs.py (check)` | — |
| `E0194` | 'len' does not work with the type '…' | 2 | `builtin_funcs.py (emit)` | — |
| `E0195` | the form of the type '…' is not correct | 2 | `semantic_analyzer.py (bad_form)` | `tests/programs/errors/semantic_types.me` |
| `E0196` | a slice's length is an integer, not '…' | 2 | `lowlevel.py (check)` | — |
| `E0197` | the item count in '…' is an integer, not '…' | 2 | `lowlevel.py (check)` | — |
| `E0198` | the bitwise operation '…' is only for integers but the type '…' was found | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | `tests/programs/errors/ops_bits_errors.me` |
| `E0199` | a list's or an array's index must be an integer but '…' was found | 2 | `semantic_analyzer.py (visit_IndexNode)` | — |
| `E0200` | a string's index must be an integer but '…' was found | 2 | `semantic_analyzer.py (visit_IndexNode)` | `tests/programs/errors/semantic_strings_and_copy.me` |
| `E0201` | the fallback value is of type '…' and the expression returns '…' | 2 | `semantic_analyzer.py (yields_on_every_path)` | — |
| `E0202` | the value of the field '…' is of type '…' but the field in the struct '…' is of type '…' | 2 | `semantic_analyzer.py (analyze_struct_init)` | `tests/programs/errors/semantic_pointers.me` |
| `E0203` | a literal value that allocates from the default allocator | 2 | `semantic_analyzer.py (check_literal_allocation)` | — |
| `E0204` | an 'iferr' block is expected to give a value of type '…' | 2 | `semantic_analyzer.py (visit_CatchNode)` | — |
| `E0205` | no cast from '…' to '…' | 2 | `lowlevel.py (check)` | `tests/programs/errors/layer_low_errors.me` |
| `E0206` | pointers are only compared with '==' and '!=' | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | `tests/programs/errors/semantic_pointers.me` |
| `E0207` | the items of '…' cannot be of type '…' | 2 | `semantic_analyzer.py (element)` | `tests/programs/errors/semantic_types.me` |
| `E0208` | the field '…' cannot be of type '…' | 2 | `semantic_analyzer.py (struct_field_type)` | `tests/programs/errors/semantic_structs_nominal.me` |
| `E0209` | the type of the parameter '…' cannot be '…' | 2 | `semantic_analyzer.py (visit_FuncDefNode)` | — |
| `E0210` | an item cannot be appended to the array … because its size is fixed | 2 | `builtin_funcs.py (check)` | — |
| `E0211` | cannot make a pointer to 'void' | 2 | `semantic_analyzer.py (analyze_new)` | `tests/programs/errors/semantic_pointers.me` |
| `E0212` | cannot make a pointer to 'nil' without a type | 2 | `semantic_analyzer.py (analyze_new)` | `tests/programs/errors/semantic_pointers.me` |
| `E0213` | cannot make a pointer to '…' | 2 | `semantic_analyzer.py (resolve_container_type)` | — |
| `E0214` | cannot build … of type '…': the item type is not fully specified | 2 | `semantic_analyzer.py (empty_literal_type)` | `tests/programs/errors/semantic_structs_nominal.me` |
| `E0215` | 'append' cannot be used with the map … | 2 | `builtin_funcs.py (check)` | `tests/programs/errors/semantic_builtin.me` |
| `E0216` | the constant '…' cannot be used as the loop variable | 2 | `semantic_analyzer.py (check_loop_variable)` | `tests/programs/precision/loop_and_const.me` |
| `E0217` | the fraction type '…' cannot be used in 'match' | 2 | `semantic_analyzer.py (visit_SwitchNode)` | `tests/programs/errors/match_by_float.me` |
| `E0218` | the type '…' cannot be used in 'match' | 2 | `semantic_analyzer.py (visit_SwitchNode)` | — |
| `E0219` | cannot assign to '….…': what the module '…' exports are constants, functions and structs, and they are not changed from outside it | 2 | `modules.py (visit)` | `tests/programs/multi/13b_consts_error.me` |
| `E0220` | cannot iterate over the type '…' | 2 | `semantic_analyzer.py (visit_ForInNode)` | `tests/programs/errors/semantic_did_you_mean.me` |
| `E0221` | the constant '…' cannot be freed: 'free' makes the pointer nil, which changes the constant | 2 | `builtin_funcs.py (check)` | `tests/programs/errors/semantic_pointers.me` |
| `E0224` | cannot convert … into a str | 2 | `builtin_funcs.py (check)` | `tests/programs/errors/semantic_add_strings.me` |
| `E0225` | the value of the constant '…' cannot be changed | 2 | `semantic_analyzer.py (visit_AssignNode)` | `tests/programs/errors/semantic_batch_a.me` |
| `E0226` | cannot add '…' and '…' with '+': the two types differ and there is no automatic conversion | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | `tests/programs/errors/semantic_add_strings.me` |
| `E0227` | cannot add '…' and '…' with '+=': the two types differ and there is no automatic conversion | 2 | `semantic_analyzer.py (visit_AugAssignNode)` | — |
| `E0228` | a pointer cannot be indexed | 2 | `semantic_analyzer.py (_index_container_error)` | — |
| `E0229` | cannot compare the different types '…' and '…' | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | `tests/programs/errors/enum_errors.me` |
| `E0230` | there is no global variable named '…' | 2 | `semantic_analyzer.py (visit_GlobalDeclNode)` | `tests/programs/errors/semantic_batch_a.me` |
| `E0231` | no … with an explicit allocator for a slot of type '…': it holds a managed value (a str, a list or a map) | 2 | `semantic_analyzer.py (check_explicit_allocator)` | — |
| `E0232` | the loop variable '…' was defined earlier with the type '…' and cannot take items of type '…' | 2 | `semantic_analyzer.py (check_loop_variable)` | `tests/programs/precision/loop_and_const.me` |
| `E0233` | the minus operator '-' only applies to numbers but the type '…' was found | 2 | `semantic_analyzer.py (visit_UnaryOpNode)` | — |
| `E0234` | the not operator '!' needs a boolean value but the type '…' was found | 2 | `semantic_analyzer.py (visit_UnaryOpNode)` | — |
| `E0235` | the map's key is of type '…', not '…' | 2 | `collection_builtins.py (_check_container_search)` | — |
| `E0236` | the map's key should be of type '…', not '…' | 2 | `semantic_analyzer.py (visit_IndexNode)` | `tests/programs/errors/semantic_builtin.me` |
| `E0237` | the comparator of 'sort_by' is of type '…' but '…' was found | 2 | `collection_builtins.py (check)` | `tests/programs/errors/semantic_sort_b.me` |
| `E0238` | the result of '…' here is of type '…' and cannot be stored in a place of type '…' | 2 | `semantic_analyzer.py (visit_AugAssignNode)` | `tests/programs/errors/semantic_builtin.me` |
| `E0239` | the bitwise not '~' is only for integers but the type '…' was found | 2 | `semantic_analyzer.py (visit_UnaryOpNode)` | `tests/programs/errors/ops_bits_errors.me` |
| `E0240` | the return type 'nil' is not supported; use 'void' for functions that return no value | 2 | `semantic_analyzer.py (visit_FuncDefNode)` | — |
| `E0241` | the return type '…' is not valid | 2 | `semantic_analyzer.py (resolve_declared)` | — |
| `E0242` | the return type '…' in '…' is not valid | 2 | `semantic_analyzer.py (resolve_function_type)` | — |
| `E0243` | the case's type '…' does not match the expression's type '…' | 2 | `semantic_analyzer.py (visit_SwitchNode)` | — |
| `E0244` | the type of the field '…' is not fully specified: '…' | 2 | `semantic_analyzer.py (generic_field_type)` | `tests/programs/errors/semantic_structs_nominal.me` |
| `E0245` | the returned value's type '…' does not match '…' in the return type '!…' of the function '…' | 2 | `semantic_analyzer.py (fallible_return)` | — |
| `E0246` | the returned value's type '…' does not match the declared return type '…' of the function '…' | 2 | `semantic_analyzer.py (visit_ReturnNode)` | `tests/programs/errors/semantic_batch_a.me` |
| `E0247` | the type of the parameter '…' in '…' is not valid | 2 | `semantic_analyzer.py (resolve_function_type)` | — |
| `E0248` | the key type '…' is not supported in maps | 2 | `semantic_analyzer.py (dict_literal)` | `tests/programs/errors/semantic_pointers.me` |
| `E0249` | unknown type '…' | 2 | `semantic_analyzer.py (resolve_declared)` | `tests/programs/errors/semantic_multi.me` |
| `E0250` | the pointee's type is not fully specified: '…' | 2 | `semantic_analyzer.py (resolve_container_type)` | `tests/programs/errors/semantic_pointers.me` |
| `E0251` | the map's key type '…' does not match the expected '…' | 2 | `semantic_analyzer.py (visit_IndexAssignNode)` | — |
| `E0252` | the type of … '…' does not match the declared type '…' | 2 | `semantic_analyzer.py (apply_declared)` | `tests/programs/errors/ints_sized_errors.me` |
| `E0253` | this file is a program, not a library: it has an executable statement at the top level | 2 | `modules.py (check_library_statements)` | `tests/programs/multi/6_library_bad.me` |
| `E0254` | the last allocator argument to '…' is left out | 2 | `semantic_analyzer.py (analyze_call)` | — |
| `E0255` | … cannot be of type '…': it holds a managed value (a str, a list or a map) | 2 | `semantic_analyzer.py (require_raw_element)` | — |
| `E0256` | … is an allocator (of type 'allocator'), not '…' | 2 | `allocators.py (require_allocator)` | `tests/programs/errors/allocator_errors_compile.me` |
| `E0257` | … must be a boolean value (true/false) but it is of type '…' | 2 | `semantic_analyzer.py (check_condition)` | `tests/programs/errors/semantic_multi.me` |
| `E0258` | …: the unit is in no_default mode (nothing allocates from the default allocator) | 2 | `semantic_analyzer.py (no_default_error)` | `tests/programs/errors/no_default_errors.me` |
| `E0388` | the 'match' on the enum '…' does not name: … | 2 | `semantic_analyzer.py (visit_SwitchNode)` | `tests/programs/errors/enum_errors.me` |
| `E0389` | the reference-counting machinery was used (…) and MEEM_FORBID_RC forbids it | 2 | `codegen.py (forbid_rc)` | — |
| `E0390` | a circular import: … | 2 | `modules.py (resolve_import)` | `tests/programs/multi/7_circular.me` |
| `E0391` | the field '…' in the struct '…' has no type | 2 | `semantic_analyzer.py (untyped_field_error)` | `tests/programs/errors/forms_removed.me` |
| `E0392` | the old form for defining an array was removed | 2 | `semantic_analyzer.py (visit_IndexAssignNode)` | `tests/programs/errors/forms_removed.me` |
| `E0393` | an internal compiler error during the check (…): … | 2 | `main.py (check_source)` | — |
| `E0394` | verification of the generated LLVM code failed: … | 2 | `codegen.py (finish_module)` | — |
| `E0395` | cannot compare '…' with '…' | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | `tests/programs/errors/semantic_pointers.me` |
| `E0396` | cannot compare '…' with '…': two different kinds of pointer | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | `tests/programs/errors/semantic_pointers.me` |
| `E0398` | … with no item type | 2 | `semantic_analyzer.py (empty_literal_type)` | `tests/programs/errors/forms_removed.me` |
| `E0406` | the default value of the field '…' is of type '…' but the field is of type '…' | 2 | `semantic_analyzer.py (struct_field_type)` | `tests/programs/errors/semantic_structs_nominal.me` |
| `E0407` | the fallback value is of type '…' and the expression returns '…' on success | 2 | `semantic_analyzer.py (visit_CatchNode)` | — |
| `E0408` | cannot assign a value of type '…' to the variable '…' of type '…' | 2 | `semantic_analyzer.py (visit_AssignNode)` | `tests/programs/errors/semantic_structs_nominal.me` |
| `E0409` | the value's type '…' does not match the type of the field '…', which is '…' | 2 | `semantic_analyzer.py (visit_SetFieldNode)` | `tests/programs/errors/semantic_did_you_mean.me` |
| `E0410` | the value's type '…' does not match the item type '…' | 2 | `semantic_analyzer.py (visit_IndexAssignNode)` | — |
| `E0411` | the value's type '…' does not match the list's item type '…' | 2 | `semantic_analyzer.py (visit_IndexAssignNode)` | `tests/programs/errors/functions_main_errors.me` |
| `E0412` | the value's type '…' does not match the map's value type '…' | 2 | `semantic_analyzer.py (visit_IndexAssignNode)` | `tests/programs/errors/semantic_did_you_mean.me` |
| `E0413` | the value's type '…' does not match the pointee's type '…' | 2 | `semantic_analyzer.py (visit_DerefAssignNode)` | `tests/programs/errors/semantic_pointers.me` |
| `E0414` | … is only written inside a 'danger' region | 2 | `semantic_analyzer.py (require_unsafe)` | `tests/programs/errors/layer_low_errors.me` |
| `E0415` | … is refused by the --no-unsafe option | 2 | `semantic_analyzer.py (forbid_when_no_unsafe)` | `tests/programs/errors/no_danger.me` |
| `E0423` | the field '…' was given a value more than once when building the struct '…' | 2 | `semantic_analyzer.py (analyze_struct_init)` | `tests/programs/errors/semantic_structs_nominal.me` |
| `E0424` | the struct '…' has no fields, but values were passed to it | 2 | `semantic_analyzer.py (analyze_struct_init)` | — |
| `E0425` | the struct '…' has only …, got … | 2 | `semantic_analyzer.py (analyze_struct_init)` | `tests/programs/errors/semantic_functions_and_structs.me` |
| `E0426` | a value with no name after named values when building the struct '…' | 2 | `semantic_analyzer.py (analyze_struct_init)` | `tests/programs/errors/semantic_structs_nominal.me` |
| `E0435` | '…' does not end in .me: the main file must be a Meem source file | 2 | `modules.py (load_program)` | — |
| `E0436` | '…' starts with the value nil and no type | 2 | `semantic_analyzer.py (visit_AssignNode)` | `tests/programs/errors/semantic_did_you_mean.me` |
| `E0437` | '…' of type '…' is never nil | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | `tests/programs/errors/container_nil.me` |
| `E0438` | the type '…' is not valid: '…' … | 2 | `semantic_analyzer.py (resolve_optional)` | — |
| `E0439` | an optional value holds no error to name '…' | 2 | `semantic_analyzer.py (visit_CatchNode)` | — |
| `E0440` | argument number … to '…' is of type '…' and may be nil | 2 | `semantic_analyzer.py (analyze_builtin)` | `tests/programs/errors/str_c_nil.me` |
| `E0441` | item … is of type '…' and '…' was expected | 2 | `semantic_analyzer.py (optional_elements)` | — |
| `E0444` | the type 'str_or_nil' was removed: write str? | 2 | `semantic_analyzer.py (c_type)` | — |
| `E0445` | 'with' and 'from' follow an error value, but '…' was found | 2 | `semantic_analyzer.py (visit_ErrorContextNode)` | `tests/programs/errors/context_errors.me` |
| `E0446` | 'from' takes a value of type 'error' but '…' was found | 2 | `semantic_analyzer.py (visit_ErrorContextNode)` | `tests/programs/errors/context_errors.me` |
| `E0447` | 'with' takes single values (a str, an integer, a fraction, a bool, a char, an enum, an error) but '…' was found | 2 | `semantic_analyzer.py (visit_ErrorContextNode)` | `tests/programs/errors/context_errors.me` |
| `E0449` | the 'match' on the error of '…' does not name: … | 2 | `semantic_analyzer.py (check_error_sets)` | — |
| `E0450` | the error set of '…' is not known here: add case _ | 2 | `semantic_analyzer.py (check_error_sets)` | — |
| `E0451` | '…' does not return the error '…' | 2 | `semantic_analyzer.py (check_error_sets)` | — |
| `E0453` | '…' may return the error '…', which is not in its declared set {…} | 2 | `semantic_analyzer.py (check_error_sets)` | — |
| `E0454` | an 'iferr' block in a 'closure' is not left with '…': the function is leaving already | 2 | `semantic_analyzer.py (visit_DeferNode)` | — |
| `E0455` | 'iferr _' in a statement of its own: no fallback value is given | 2 | `semantic_analyzer.py (visit_CatchNode)` | — |
| `E0456` | the type '…' was removed: write its width, usually … | 2 | `semantic_analyzer.py (resolve_declared)` | — |
| `E0457` | the literal … is outside the range of '…' (… to …) | 2 | `semantic_analyzer.py (adapt_literal)` | `tests/programs/errors/ints_sized_errors.me` |
| `E0458` | '…' between '…' and '…': no type holds them both | 2 | `semantic_analyzer.py (numeric_peer)` | `tests/programs/errors/ints_sized_errors.me` |
| `E0459` | '…' is not assigned to '…' implicitly: the value may not fit | 2 | `semantic_analyzer.py (apply_declared)` | `tests/programs/errors/ints_sized_errors.me` |
| `E0460` | '…' on a fraction needs a rounding: math.trunc, floor, ceil or round | 2 | `lowlevel.py (check)` | `tests/programs/errors/ints_sized_errors.me` |
| `E0461` | '-' on '…': an unsigned type has no negative | 2 | `semantic_analyzer.py (visit_UnaryOpNode)` | `tests/programs/errors/ints_sized_errors.me` |
| `E0463` | the fraction literal … where an integer '…' is expected | 2 | `semantic_analyzer.py (adapt_literal)` | `tests/programs/errors/semantic_extern.me` |
| `E0464` | '…' is ambiguous in a dot call: … | 2 | `semantic_analyzer.py (try_uniform_call)` | — |
| `E0465` | no function '…' is called with a dot on a value of type '…' | 2 | `semantic_analyzer.py (try_uniform_call)` | `tests/programs/errors/ints_sized_errors.me` |
| `E0466` | 'parse' reads text, not '…' | 2 | `builtin_funcs.py (check)` | — |
| `E0467` | 'parse' reads a number of the numeric types, not '…' | 2 | `builtin_funcs.py (check)` | — |
| `E0468` | 'wrapping' converts an integer into an integer type | 2 | `builtin_funcs.py (check)` | — |
| `E0469` | '…' is for integers, not '…' | 2 | `builtin_funcs.py (check)` | — |
| `E0477` | the struct '…' by value in … of the extern function '…': Meem does not pass structs to C by value | 2 | `semantic_analyzer.py (c_type)` | `tests/programs/errors/semantic_extern.me` |
| `E0478` | the opaque struct '…' is not used by value: it has no fields and no size | 2 | `semantic_analyzer.py (opaque_by_value)` | `tests/programs/errors/struct_opaque_by_value.me` |
| `E0480` | the width of the enum '…' is an integer type with its size, not '…' | 2 | `semantic_analyzer.py (visit_EnumDefNode)` | `tests/programs/errors/enum_values_bad.me` |
| `E0481` | the value of the member '…' (…) is outside the range of '…' (… to …) | 2 | `semantic_analyzer.py (visit_EnumDefNode)` | `tests/programs/errors/enum_values_bad.me` |
| `E0482` | the value … is repeated in the enum '…': the members '…' and '…' | 2 | `semantic_analyzer.py (visit_EnumDefNode)` | `tests/programs/errors/enum_values_bad.me` |
| `E0486` | a tuple value with no known type: its type comes from its place | 2 | `semantic_analyzer.py (visit_TupleNode)` | `tests/programs/errors/tuples_bad.me` |
| `E0487` | the tuple '…' has … fields but the value holds … | 2 | `semantic_analyzer.py (analyze_tuple)` | — |
| `E0488` | the field '…' in the tuple is of type '…' but the value is of type '…' | 2 | `semantic_analyzer.py (analyze_tuple)` | `tests/programs/errors/tuples_bad.me` |
| `E0489` | destructuring is for a tuple, and the value is of type '…' | 2 | `semantic_analyzer.py (visit_DestructureNode)` | `tests/programs/debug_memory/collections_free.me` |
| `E0490` | the destructuring has … names and the tuple '…' has … fields | 2 | `semantic_analyzer.py (visit_DestructureNode)` | `tests/programs/errors/tuples_bad.me` |
| `E0491` | the type of the field '…' in the tuple is not valid: '…' | 2 | `semantic_analyzer.py (resolve_tuple_type)` | — |
| `E0493` | 'str_from_bytes' takes a slice[byte], not '…' | 2 | `collection_builtins.py (check)` | — |
| `E0495` | '_slice_data' takes a slice, not '…' | 2 | `std_intrinsics.py (check)` | — |
| `E0496` | the tagged union '…' does not name itself by value: use pointer[…] | 2 | `semantic_analyzer.py (visit_EnumDefNode)` | `tests/programs/errors/union_tagged_errors.me` |
| `E0497` | the member '…' in the enum '…' has … fields but the case gave … | 2 | `semantic_analyzer.py (visit_SwitchNode)` | `tests/programs/errors/union_tagged_errors2.me` |
| `E0498` | the member '…' in the tagged union '…' has a payload: build it with brackets, like ….…(…) | 2 | `semantic_analyzer.py (enum_member)` | — |
| `E0499` | the tagged union '…': a width is not given for a tagged union (its tag is always i64) | 2 | `semantic_analyzer.py (visit_EnumDefNode)` | — |
| `E0500` | the member '…' in the enum '…' has no payload: use it without brackets | 2 | `semantic_analyzer.py (analyze_generic_enum_ctor)` | — |
| `E0501` | the field name '…' is repeated in the payload of the member '…' | 2 | `semantic_analyzer.py (visit_EnumDefNode)` | — |
| `E0502` | the enum '…' does not match the expression's enum '…' | 2 | `semantic_analyzer.py (visit_SwitchNode)` | — |
| `E0503` | the member '…' in '…' needs …, got … | 2 | `semantic_analyzer.py (analyze_generic_enum_ctor)` | — |
| `E0504` | the pattern 'case ….…(...)' needs a tagged union but the expression is of type '…' | 2 | `semantic_analyzer.py (visit_SwitchNode)` | — |
| `E0506` | could not infer the type parameter '…' in '…' | 2 | `semantic_analyzer.py (infer_enum_args)` | `tests/programs/errors/generic_errors2.me` |
| `E0507` | the … '…' takes … (…), got … | 2 | `semantic_analyzer.py (generic_bindings)` | `tests/programs/errors/generic_errors2.me` |
| `E0508` | instantiating the generic … '…' never ends: every instance asks for one with a larger type (the depth limit is …) | 2 | `semantic_analyzer.py (check_generic_budget)` | — |
| `E0509` | the type parameter '…' is repeated in the … '…' | 2 | `semantic_analyzer.py (register_generic_template)` | `tests/programs/errors/generic_param_repeated.me` |
| `E0510` | the type parameter '…' in the … '…' is named after a builtin type | 2 | `semantic_analyzer.py (register_generic_template)` | `tests/programs/errors/generic_param_builtin.me` |
| `E0512` | the field '…' in the generic struct has no type | 2 | `semantic_analyzer.py (generic_field_type)` | — |
| `E0513` | the type parameters in '…' are types, not numbers | 2 | `semantic_analyzer.py (resolve_generic_type)` | — |
| `E0516` | the trait '…' is not defined | 2 | `semantic_analyzer.py (visit_TraitDefNode)` | — |
| `E0517` | '…' is a standard trait in the compiler and is not defined in a program | 2 | `semantic_analyzer.py (visit_TraitDefNode)` | — |
| `E0518` | the trait '…' is already defined (line …) | 2 | `semantic_analyzer.py (visit_TraitDefNode)` | — |
| `E0519` | the trait '…' is for the builtin types only and a type of your own does not implement it | 2 | `semantic_analyzer.py (register_impl)` | — |
| `E0520` | '…' declares '…' and has no '…' function, and one cannot be derived: … | 2 | `semantic_analyzer.py (verify_impls)` | — |
| `E0521` | '…' does not implement '…', which '…' requires | 2 | `semantic_analyzer.py (check_type_constraints)` | — |
| `E0522` | the function '…' is repeated in the trait '…' | 2 | `semantic_analyzer.py (visit_TraitDefNode)` | — |
| `E0523` | the function '…' in the trait '…' takes no parameter of '…' | 2 | `semantic_analyzer.py (visit_TraitDefNode)` | — |
| `E0524` | '…' is not a type parameter in '…' | 2 | `semantic_analyzer.py (check_constraints_declared)` | — |
| `E0531` | an impl declaration is only at the top level of the file | 2 | `semantic_analyzer.py (visit_ImplementsNode)` | — |
| `E0532` | 'trait' is only at the top level of the file | 2 | `semantic_analyzer.py (visit_TraitDefNode)` | — |
| `E0533` | the name '…' is already defined as a type | 2 | `semantic_analyzer.py (visit_TraitDefNode)` | — |
| `E0535` | the type '…' is not defined | 2 | `semantic_analyzer.py (named_type_for_impl)` | — |
| `E0536` | '…' between two values of the tagged union '…' needs 'impl Equatable' | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | `tests/programs/errors/union_tagged_equality.me` |
| `E0537` | '…' between two optional values ('…') is not supported | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | `tests/programs/errors/optional_equality.me` |
| `E0540` | the error in '…' is never checked | 2 | `semantic_analyzer.py (error_pendings_check)` | — |
| `E0541` | the error in '…' is written over before it was checked | 2 | `semantic_analyzer.py (error_pending)` | — |
| `E0542` | the call gives … value(s) and an error, and … name(s) were written before the error | 2 | `semantic_analyzer.py (destructure_fallible)` | `tests/programs/features/tuples_with_errors_and_optional.me` |
| `—` | the result of … may be an error and is dropped | 2 | `semantic_analyzer.py (fallible_misuse)` | — |
| `—` | … returns …: take them both | 2 | `semantic_analyzer.py (fallible_misuse)` | — |
| `—` | the function '…' may fail, so 'return' names the error too | 2 | `semantic_analyzer.py (fallible_return)` | — |
| `—` | '_ =' is for dropping the error of a call that may fail, and this value cannot fail | 2 | `semantic_analyzer.py (visit_DestructureNode)` | — |
| `—` | the last value of 'return' in a function that may fail is the error, but the type '…' was found | 2 | `semantic_analyzer.py (fallible_return)` | — |
| `—` | the function '…' returns a value and an error: the value is missing | 2 | `semantic_analyzer.py (fallible_return)` | — |
| `—` | the function '…' returns a value and an error | 2 | `semantic_analyzer.py (fallible_return)` | — |
| `—` | the function '…' returns 'error?' alone, so there is no value before the error | 2 | `semantic_analyzer.py (fallible_return)` | — |
| `—` | the returned value's type '…' does not match '…' in the return type of the function '…' | 2 | `semantic_analyzer.py (fallible_return)` | — |

## warning

| المعرّف | الرسالة | رمز الخروج | المصدر | مثال يسببها |
|---|---|---|---|---|
| `E0259` | '…' is a standard module's name; the standard one was imported, not the file … | 2 | `modules.py (locate)` | — |
| `E0260` | '…' is manual memory: a double free and use after free are only caught with --debug-mem | 0 | `semantic_analyzer.py (analyze_builtin)` | — |
| `E0261` | '…' is named in a 'closure' that runs after this return: it may return what you freed | 0 | `semantic_analyzer.py (visit_ReturnNode)` | — |
| `E0262` | a new assignment to '…' after it was named in 'closure': the closure will work on the new value, not the old one | 2 | `semantic_analyzer.py (visit_AssignNode)` | `tests/programs/errors/closure_warnings.me` |
| `E0263` | the name '…' is reserved for a builtin | 2 | `semantic_analyzer.py (warn_builtin_name)` | `tests/programs/errors/warning_name_reserved.me` |
| `E0264` | the declared size (…) differs from how many items there are (…) | 2 | `semantic_analyzer.py (visit_ArrayNode)` | — |
| `E0265` | the function '…' was defined again | 2 | `semantic_analyzer.py (visit_FuncDefNode)` | — |
| `E0266` | the function '…' may end without returning a value | 2 | `semantic_analyzer.py (visit_FuncDefNode)` | `tests/programs/errors/semantic_batch_a.me` |
| `E0267` | the value … is repeated in 'match' | 2 | `semantic_analyzer.py (visit_SwitchNode)` | — |
| `E0268` | the variable '…' may be used here before a value is assigned to it | 0 | `semantic_analyzer.py (check_assigned)` | — |
| `E0269` | the key … is repeated in the map | 2 | `semantic_analyzer.py (dict_literal)` | — |
| `E0271` | defining … '…' here shadows '…' imported from '…' | 2 | `modules.py (warn_shadowed_imports)` | `tests/programs/errors/semantic_math.me` |
| `E0272` | the result of 'new' is dropped: the slot cannot be reached or freed after this line | 2 | `semantic_analyzer.py (analyze_statement)` | `tests/programs/errors/semantic_pointers.me` |
| `E0273` | this assignment creates a local variable that shadows the global '…' | 0 | `semantic_analyzer.py (warn_shadowed_global)` | — |
| `E0274` | this expression does no work as a statement of its own | 2 | `semantic_analyzer.py (analyze_statement)` | `tests/programs/check/str_sound.me` |
| `E0275` | this code will never run | 2 | `semantic_analyzer.py (_analyze_block)` | — |
| `E0276` | … '…' … the builtin with the same name | 0 | `semantic_analyzer.py (warn_builtin_name)` | — |
| `E0400` | (in a function that was never called) … | 0 | `semantic_analyzer.py (demote_unused)` | `tests/programs/errors/convert_removed.me` |
| `E0452` | 'case _' is never reached: every error of '…' is named | 0 | `semantic_analyzer.py (check_error_sets)` | — |
| `E0471` | no evidence that the … '…' is freed: … | 0 | `memory_check.py (check_body)` | — |
| `E0472` | … '…' is allocated on every … and never freed: … | 2 | `memory_check.py (check_body)` | `tests/programs/memory/warnings_memory.me` |
| `E0473` | 'free(…)' returns the list alone: the parts from 'split' inside it are left with no owner | 0 | `memory_check.py (check_body)` | — |
| `E0476` | … '…' named after … '…' | 2 | `semantic_analyzer.py (warn_type_name)` | `tests/programs/check/name_type_variable.me` |
| `E0514` | the generic … '…' passed … instances | 0 | `semantic_analyzer.py (check_generic_budget)` | — |

## codegen

| المعرّف | الرسالة | رمز الخروج | المصدر | مثال يسببها |
|---|---|---|---|---|
| `E0277` | 'return' outside a function | 2 | `codegen.py (_execute_statement)` | — |
| `E0278` | 'skip' outside a loop | 2 | `codegen.py (_execute_statement)` | — |
| `E0279` | 'stop' outside a loop | 2 | `codegen.py (_execute_statement)` | — |
| `E0280` | 'try' in a function that does not return an error | 2 | `codegen.py (fail_current)` | — |
| `E0281` | 'free' needs a pointer but the type '…' was found | 2 | `codegen.py (emit_free)` | — |
| `E0282` | 'deref' needs a pointer but the type '…' was found | 2 | `codegen.py (deref_slot)` | — |
| `E0283` | 'range' takes one to three arguments | 2 | `codegen.py (execute_range_loop)` | — |
| `E0284` | the call to '…' has no function instance from the semantic analyzer | 2 | `codegen.py (call_function)` | — |
| `E0285` | the field '…' has no value | 2 | `codegen.py (build_struct)` | — |
| `E0286` | the function '…' needs … arguments, got … | 2 | `codegen.py (call_function)` | — |
| `E0287` | the function or struct '…' is not defined | 2 | `codegen.py (_eval_expr)` | — |
| `E0288` | the function is of type 'void' and cannot return a value | 2 | `codegen.py (_execute_statement)` | — |
| `E0289` | the operation '…' is not supported for the types '…' and '…' | 2 | `codegen.py (apply_bin_op)` | — |
| `E0290` | the operation '…' is not supported for the type '…' | 2 | `codegen.py (numeric_bin_op)` | — |
| `E0291` | the variable '…' is not defined | 2 | `codegen.py (lookup_var)` | — |
| `E0292` | the variable '…' is already defined and cannot be defined again as a constant | 2 | `codegen.py (_execute_statement)` | — |
| `E0293` | the logical operator '…' needs boolean values but the type '…' was found | 2 | `codegen.py (operand)` | — |
| `E0294` | the type '…' does not support indexing | 2 | `codegen.py (index_slot)` | — |
| `E0295` | the type '…' does not support assigning by index | 2 | `codegen.py (_execute_statement)` | — |
| `E0296` | the type '…' has no fields | 2 | `codegen.py (eval_slot)` | — |
| `E0297` | the struct '…' has no field named '…' | 2 | `codegen.py (eval_slot)` | — |
| `E0298` | the struct '…' has only … fields, got … | 2 | `codegen.py (build_struct)` | — |
| `E0299` | could not generate code for this statement (…): … | 2 | `codegen.py (wrap_internal_error)` | — |
| `E0300` | the bounds of 'range' must be integers but the type '…' was found | 2 | `codegen.py (execute_range_loop)` | — |
| `E0301` | the node '…' has no type from the semantic analyzer (…) | 2 | `codegen.py (sem)` | — |
| `E0302` | a list's or an array's index must be an integer, not '…' | 2 | `codegen.py (index_slot)` | — |
| `E0303` | a str's index must be an integer, not '…' | 2 | `codegen.py (eval_string_index)` | — |
| `E0304` | no analyzed instance of the function '…' with the types (…) | 2 | `codegen.py (function_instance)` | — |
| `E0305` | the constant '…' cannot be defined again | 2 | `codegen.py (_execute_statement)` | — |
| `E0306` | cannot iterate over the type '…' | 2 | `codegen.py (_execute_statement)` | — |
| `E0307` | cannot convert the type '…' to '…' | 2 | `codegen.py (coerce)` | — |
| `E0308` | a value of type 'void' cannot be stored in a map | 2 | `codegen.py (dict_runtime)` | — |
| `E0309` | the value of the constant '…' cannot be changed | 2 | `codegen.py (_execute_statement)` | — |
| `E0310` | the type '…' cannot be joined with strings | 2 | `codegen.py (text_pieces)` | — |
| `E0311` | a value of type 'void' cannot be printed | 2 | `codegen.py (emit_print_plain)` | — |
| `E0312` | there is no global variable named '…' to declare here | 2 | `codegen.py (_execute_statement)` | — |
| `E0313` | this call's result is not a place that can be modified | 2 | `codegen.py (eval_slot)` | — |
| `E0314` | the expression type '…' is not supported in code generation | 2 | `codegen.py (_eval_expr)` | — |
| `E0315` | the key type '…' is not supported in maps | 2 | `codegen.py (dict_runtime)` | — |
| `E0316` | this expression is not a place that can be modified | 2 | `codegen.py (eval_slot)` | — |
| `E0317` | the function must return a value of type '…' | 2 | `codegen.py (_execute_statement)` | — |
| `E0318` | … must be a boolean value but it is of type '…' | 2 | `codegen.py (eval_condition)` | — |
| `E0416` | the symbol '…' is not in … (the extern declaration of '…') | 2 | `codegen.py (check_extern_symbols)` | `tests/programs/extern/char_missing.me` |
| `E0417` | the library '…' named in the extern declaration of '…' is missing or could not be loaded (…) | 2 | `codegen.py (check_extern_symbols)` | `tests/programs/extern/stdlib_missing.me` |

## runtime

| المعرّف | الرسالة | رمز الخروج | المصدر | مثال يسببها |
|---|---|---|---|---|
| `E0319` | 'c_str' on a str whose value is nil (was it freed with free?) | 3 | `lowlevel.py (emit)` | — |
| `E0320` | the slice is longer than its block: its length is %lld items and the block is %lld bytes | 3 | `lowlevel.py (emit)` | — |
| `E0321` | the index %lld is out of bounds (the size is %lld) | 3 | `collection_builtins.py (emit)` | `tests/programs/errors/runtime_index_outside_bounds.me` |
| `E0322` | the index %lld is outside the block (it holds %lld items) | 3 | `codegen.py (low_level_slot)` | `tests/programs/debug_memory/block_index_outside_it.me` |
| `E0323` | the index %lld is outside the slice's bounds (its length is %lld) | 3 | `codegen.py (low_level_slot)` | `tests/programs/errors/runtime_slice_bounds.me` |
| `E0324` | the index %lld is outside the list's bounds (its length is %lld) | 3 | `collection_builtins.py (_emit_list_remove)` | `tests/programs/errors/remove_outside_list.me` |
| `E0325` | the index %lld is outside the str's bounds (the length is %lld) | 3 | `codegen.py (eval_string_index)` | `tests/programs/errors/runtime_index_str.me` |
| `E0326` | the piece from %lld to %lld is outside the slice (its length is %lld) | 3 | `lowlevel.py (emit)` | — |
| `E0327` | the value %lld returned by the function '…' is outside the range of '…' that C expects | 3 | `codegen.py (c_callback)` | — |
| `E0328` | the value %lld is outside the range of '…' (… to …) | 3 | `codegen.py (numeric_cast)` | `tests/programs/errors/call_callback_range.me` |
| `E0329` | the value %lld is outside the range of the type '…' for the parameter '…' in the extern function '…' | 3 | `codegen.py (call_extern)` | — |
| `E0332` | the value is larger than the range of '…' | 3 | `codegen.py (numeric_cast)` | — |
| `E0334` | the variable '…' was used before a value was assigned to it | 3 | `codegen.py (_eval_expr)` | `tests/programs/safety/not_initialized_list.me` |
| `E0335` | the allocator was already ended with 'reset' | 3 | `allocators.py (emit)` | `tests/programs/errors/runtime_allocator_reset_twice.me` |
| `E0336` | the key %lld is not in the map | 3 | `codegen.py (emit_missing_key_error)` | — |
| `E0337` | the key '%s' is not in the map | 3 | `codegen.py (emit_missing_key_error)` | `tests/programs/errors/runtime_key_not_AlreadyExists.me` |
| `E0338` | system and default are not reset: 'reset' is for an arena and a tracker | 3 | `allocators.py (emit)` | `tests/programs/errors/runtime_reset_system.me` |
| `E0339` | the function '…' ended without returning a value of type '…' (add 'return' on every path) | 3 | `codegen.py (function_instance)` | — |
| `E0340` | a cyclic structure is not copied (a container holding itself, or nesting deeper than … levels) | 3 | `codegen.py (emit_copy_cycle_error)` | `tests/programs/types/structs_self_sign.me` |
| `E0341` | the type '…' overflowed in the operation '…' | 3 | `codegen.py (int_arith)` | `tests/programs/precision/skip_add.me` |
| `E0342` | the recursion depth was exceeded: the program's stack filled up (does the function have a stopping case?) | 3 | `target_os.py` | `tests/programs/safety/recursion_no_end.me` |
| `E0343` | freeing with the default allocator a slot allocated from another one: free it with that one, free(pointer, allocator) | 3 | `codegen.py (emit_free)` | `tests/programs/debug_memory/allocators_owner_last.me` |
| `E0344` | freeing part of a block: free the whole slice that alloc returned | 3 | `codegen.py (emit_free)` | `tests/programs/errors/runtime_free_sub_from_block.me` |
| `E0345` | freeing part of a str: free the str that fills its buffer (not a part of it and not one appended after it), or it was already freed under another name | 3 | `codegen.py (emit_free_str)` | `tests/programs/errors/runtime_free_sub_from_str.me` |
| `E0346` | freeing a container with an allocator other than the one that allocated it | 3 | `codegen.py (emit_free_container)` | `tests/programs/errors/runtime_free_container_with_allocator_last.me` |
| `E0347` | freeing a container whose value is nil (was it freed before?) | 3 | `codegen.py (emit_free_container)` | `tests/programs/errors/runtime_free_container_twice.me` |
| `E0348` | freeing a slice that owns no block (empty, or already freed, or from raw_slice) | 3 | `codegen.py (emit_free)` | — |
| `E0349` | freeing a pointer whose value is nil (was it freed before?) | 3 | `codegen.py (emit_free)` | `tests/programs/debug_memory/unpack_empty.me` |
| `E0350` | a double free: the container was already freed (under another name holding it) | 3 | `codegen.py (emit_free_container)` | `tests/programs/debug_memory/container_free_double.me` |
| `E0351` | freeing a str that owns no buffer (a literal, or nil, or already freed) | 3 | `codegen.py (emit_free_str)` | — |
| `E0352` | cast: the slice's size of %lld bytes does not divide by the new item's size %lld | 3 | `lowlevel.py (emit)` | — |
| `E0353` | unhandled error: %s | 3 | `codegen.py (fail_current)` | — |
| `E0354` | the step of 'range' cannot be zero | 3 | `codegen.py (execute_range_loop)` | `tests/programs/errors/runtime_step_zero.me` |
| `E0355` | math.sqrt: a negative number has no square root | 3 | `stdlib/math.me` | `tests/programs/stdlib/math_sqrt_negative.me` |
| `E0356` | math.acos: the value must be between -1 and 1 | 3 | `stdlib/math.me` | — |
| `E0357` | math.asin: the value must be between -1 and 1 | 3 | `stdlib/math.me` | `tests/programs/stdlib/math_sin_callback_outside.me` |
| `E0358` | math.round_to: the number of places must be between 0 and 15 | 3 | `stdlib/math.me` | `tests/programs/stdlib/math_slots_bad.me` |
| `E0359` | math.log10: the logarithm needs a positive number | 3 | `stdlib/math.me` | `tests/programs/stdlib/math_log_zero.me` |
| `E0360` | math.log2: the logarithm needs a positive number | 3 | `stdlib/math.me` | — |
| `E0361` | math.log: the logarithm needs a positive number | 3 | `stdlib/math.me` | — |
| `E0362` | math.format_float: the number of places must be between 0 and 100 | 3 | `stdlib/math.me` | — |
| `E0363` | math.format_int: the width must be between 0 and 100 | 3 | `stdlib/math.me` | — |
| `E0364` | raw_slice: a negative length, or a nil pointer with the length %lld | 3 | `lowlevel.py (emit)` | — |
| `E0365` | the slice's length %lld is negative | 3 | `lowlevel.py (emit)` | — |
| `E0366` | the block's item count %lld is invalid (negative, or larger than possible) | 3 | `lowlevel.py (allocate_block)` | — |
| `E0367` | random.randint: the lower bound is greater than the upper bound | 3 | `stdlib/random.me` | — |
| `E0368` | dereferencing a pointer whose value is nil (check it first: pointer != nil) | 3 | `codegen.py (require_pointer)` | `tests/programs/pointers/unpack_empty_deref.me` |
| `E0369` | a str whose value is nil cannot be used here (was it freed with free?) | 3 | `collection_builtins.py (_text)` | — |
| `E0370` | cannot convert the fraction %s to an integer: outside the integer range, or not a number | 3 | `codegen.py (numeric_cast)` | `tests/programs/precision/int_from_float_big.me` |
| `E0371` | the shift amount %lld is outside the range 0 to … | 3 | `codegen.py (numeric_bin_op)` | `tests/programs/errors/runtime_shift_outside_range.me` |
| `E0374` | the insert position %lld is outside the list (0 to %lld) | 3 | `collection_builtins.py (emit)` | — |
| `E0375` | the result of '…' is outside the integer range: the smallest integer with -1 as the divisor | 3 | `codegen.py (numeric_bin_op)` | `tests/programs/safety/division_min_int.me` |
| `E0376` | os.now: could not turn the time into the local date | 3 | `stdlib/os.me` | — |
| `E0377` | os.exit: the exit code must be between 0 and 255 | 3 | `stdlib/os.me` | — |
| `E0378` | os.sleep: the duration in milliseconds cannot be negative | 3 | `stdlib/os.me` | — |
| `E0379` | out of memory: could not create the allocator | 3 | `allocators.py (create)` | — |
| `E0380` | out of memory: could not allocate %lld bytes from the allocator | 3 | `allocators.py (allocate)` | — |
| `E0381` | out of memory: could not allocate a container's memory (or its allocator is an arena that was reset) | 3 | `runtime_lib.py (_out_of_memory)` | — |
| `E0382` | out of memory: could not allocate a block of %lld items | 3 | `lowlevel.py (_allocate)` | `tests/programs/errors/runtime_buffer_const_full.me` |
| `E0383` | … from an allocator that was ended with 'reset' | 3 | `allocators.py (require_live)` | `tests/programs/errors/runtime_allocator_after_reset.me` |
| `E0401` | using a slice after its block was freed: … | 3 | `codegen.py (check_slice_owner)` | `tests/programs/debug_memory/slice_after_free.me` |
| `E0402` | using a pointer after it was freed: … | 3 | `codegen.py (require_pointer)` | `tests/programs/debug_memory/allocators_use_after_reset.me` |
| `E0403` | division by zero | 3 | `codegen.py (numeric_bin_op)` | `tests/programs/errors/runtime_division_by_zero.me` |
| `E0404` | the remainder of a division by zero | 3 | `codegen.py (numeric_bin_op)` | `tests/programs/errors/runtime_remainder_by_zero.me` |
| `E0405` | a double free: … | 3 | `codegen.py (emit_free)` | `tests/programs/debug_memory/free_double.me` |
| `E0418` | the text to replace in 'replace' cannot be empty | 3 | `builtin_funcs.py (emit)` | `tests/programs/errors/runtime_replace_empty.me` |
| `E0419` | freeing with an allocator that was ended with 'reset' | 3 | `allocators.py (free)` | — |
| `E0420` | freeing with an allocator other than the one that allocated the slot | 3 | `allocators.py (free)` | `tests/programs/errors/runtime_allocator_not_guard.me` |
| `E0421` | a double free: the slot was already freed | 3 | `allocators.py (free)` | `tests/programs/errors/runtime_allocator_free_double.me` |
| `E0422` | the separator of 'split' cannot be an empty string | 3 | `builtin_funcs.py (emit)` | `tests/programs/errors/runtime_split_separator_empty.me` |
| `E0427` | out of memory: could not allocate a str's memory (or its allocator is an arena that was reset) | 3 | `runtime_lib.py (str_buffer)` | — |
| `E0428` | the container '…' was used after it was freed (its value is nil) | 3 | `codegen.py (check_freed_container)` | `tests/programs/errors/container_after_free.me` |
| `E0429` | using the list or the map after it was freed (…) | 3 | `codegen.py (check_freed_container)` | `tests/programs/memory/tracker_arena_after_reset.me` |
| `E0430` | using the str after it was freed (…) | 3 | `codegen.py (check_str_live)` | `tests/programs/memory/removing_during_passing.me` |
| `E0431` | a double free: the str was already freed (under another name holding it) | 3 | `codegen.py (emit_free_str)` | `tests/programs/memory/tracker_free_str_twice.me` |
| `E0443` | the extern function '…' returned NULL, and the type 'str' is never nil: declare its return as 'str?' | 3 | `codegen.py (call_extern)` | — |
| `E0462` | the value %llu is outside the range of '…' (… to …) | 3 | `codegen.py (numeric_cast)` | `tests/programs/errors/runtime_u64_no_fits.me` |
| `E0492` | the position %lld is in the middle of a character: cutting by byte happens on a UTF-8 character boundary | 3 | `collection_builtins.py (_utf8_boundary_check)` | `tests/programs/errors/sub_byte_middle_char.me` |
| `E0494` | fs: the file was used after it was closed | 3 | `stdlib/fs.me` | `tests/programs/errors/file_after_closing_it.me` |
| `E0534` | a key of type '…' is not in the map | 3 | `codegen.py (emit_missing_key_error)` | — |

الرسائل: 544، ولها مثال من البرامج المرجعية: 271.
