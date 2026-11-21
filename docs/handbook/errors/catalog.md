# فهرس رسائل الأخطاء والتحذيرات

**مولَّد** من مصادر المجمّع والمكتبة القياسية بـ`scripts/gen_handbook.py` (كل نداء يبلّغ رسالة ثابتة النص؛ `…`
موضع جزء متغير). لا يُحرَّر باليد.

- **defined** const (mndh 0.8.0): ytbah almjma in tag alrsala (`[error semantic E0123]`) wfy `--check --json`
  (الحقل `id`)، وسجلّه الواحد `message_ids.py`. لا يتغير بتحسين نص الرسالة، ولا يُعاد استعمال معرّف رسالة حُذفت.
  message yktbha program nfsh (`panic` in shyfrtk) no defined.
- **رمز الخروج:** 2 لأخطاء الترجمة (لا يُنفَّذ شيء)، 3 لأخطاء التشغيل، 1 لسطر الأوامر، 0 للتحذير (يصير 2 مع
  `--strict` إلا الاستشاري). ([cli.md](../../cli.md))
- **ما في قسم «تحذير» ورمز خروجه 2** تحذير صار **خطأ ترجمة** بسياسة التحذيرات (منذ 0.17.0،
  `my_compiler/warning_policy.py`): مرحلته في السجلّ تبقى «تحذير» لأن معرّفه لا يتغير. وما بقي منها برمز 0
  إمّا خلف `--warn-unproven` فلا يُعرض افتراضياً، وإمّا تحذير افتراضي.
- **مثال يسببها:** أول برنامج مرجعي في `tests/programs/` يطبع معرّفها؛ «—» حين لا برنامج يطبعها بعد. الأخطاء الشائعة
  بسببها وإصلاحها مشغَّلين في [common.md](common.md).
- رسائل `توليد الكود` غير رمز خارجي مفقود شبكة أمان: لا يبلغها برنامج يمرّ من الفحص الدلالي.

## أكثر الرسائل ظهوراً، بمثال

adt in mkhrjat albramj refcount. what not mnha in [common.md](common.md) (hnak bsbbh wislahh):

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
رمز الخروج: 3
--- stdout ---
--- stderr ---
[runtime error E0353] line 1:5 - unhandled error: InvalidFormat: «ليس عدداً' is not a number
  raised in: line 1
  n = try parse("ليس عدداً", i64)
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

[semantic error E0168] example.meem:2:12 - the module 'math' does not hold 'root_c'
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

[semantic warning E0271] example.meem:2:1 - defining the function 'sqrt' here shadows 'sqrt' imported from 'math'
   2 | func sqrt(x f64) f64:
     | ^
  hint: inside this file 'sqrt' is your definition; the imported one stays available under the qualified name math.sqrt
```

### حقل هيكل_سي بلا تخطيط C

```ميم
هيكل_سي نافذة:
    عنوان نص
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[syntax error E0027] line 1:9 - an unexpected token 'نافذة' after the end of the statement
   1 | هيكل_سي نافذة:
     |         ^~~~~
  hint: write each statement on its own line, and check the commas ',' between items and that the brackets balance.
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
[runtime error E0370] <stdlib>/math.meem:88:25 - cannot convert the fraction 9.999999999999998e+299 to an integer: outside the integer range, or not a number
      return _trunc_float(x)
  the call's place in your program: example.meem:5:12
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
func sjl() void:
    x = 1
print("الناتج: ", sjl())
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0173] line 3:19 - argument number 2 to 'print' cannot be printed: the function 'sjl' is of type 'void' and returns no value
   3 | print("الناتج: ", sjl())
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
  hint: the form is:  closure free(p)   or   closure x = 0   or   closure f() iferr e:   or   closure f() iferr _   or   closure try f()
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
print(math.jdhrr(4.0))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0168] example.meem:2:12 - the module 'math' does not hold 'jdhrr'
   2 | print(math.jdhrr(4.0))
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

[semantic error E0090] example.meem:2:5 - 'math' is an imported module, not a value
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
هيكل نقطة:
    س عدد64
هيكل نقطة:
    ص عدد64
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[syntax error E0027] line 1:6 - an unexpected token 'نقطة' after the end of the statement
   1 | هيكل نقطة:
     |      ^~~~
  hint: write each statement on its own line, and check the commas ',' between items and that the brackets balance.

[syntax error E0027] line 3:6 - an unexpected token 'نقطة' after the end of the statement
   3 | هيكل نقطة:
     |      ^~~~
  hint: write each statement on its own line, and check the commas ',' between items and that the brackets balance.

could not finish: 2 errors found.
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
هيكل عقدة:
    قيمة عدد64
    التالي عقدة
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[syntax error E0027] line 1:6 - an unexpected token 'عقدة' after the end of the statement
   1 | هيكل عقدة:
     |      ^~~~
  hint: write each statement on its own line, and check the commas ',' between items and that the brackets balance.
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


## لفظي

| المعرّف | الرسالة | رمز الخروج | المصدر | مثال يسببها |
|---|---|---|---|---|
| `—` | the bracket '…' was opened on line … and never closed | 2 | `lexer.py (tokenize)` | — |
| `—` | the form '\…' needs … hex digits after it | 2 | `lexer.py (unescape)` | — |
| `—` | '\u…' is half a surrogate pair, not a character | 2 | `lexer.py (unescape)` | — |
| `—` | '...' (a variable number of arguments) is not supported: Meem has no variadic functions, and neither does an "extern" declaration | 2 | `lexer.py (tokenize)` | — |
| `—` | the '..' operator was removed from the language: use "+" between two strings, or a comma inside print | 2 | `lexer.py (tokenize)` | — |
| `—` | the character '…' is not supported | 2 | `lexer.py (tokenize)` | — |
| `—` | an unclosed double quote | 2 | `lexer.py (tokenize)` | — |
| `—` | an unclosed single quote | 2 | `lexer.py (tokenize)` | — |
| `—` | a single-quoted character must hold exactly one character | 2 | `lexer.py (tokenize)` | — |
| `—` | the … literal '…' is incomplete or holds something that is not one of its digits | 2 | `lexer.py (tokenize)` | — |
| `—` | the indentation (…) does not match any earlier level | 2 | `lexer.py (tokenize)` | — |
| `—` | the file … is not UTF-8 (an invalid byte 0x… at position …) | 2 | `main.py (decode_source)` | — |

## نحوي

| المعرّف | الرسالة | رمز الخروج | المصدر | مثال يسببها |
|---|---|---|---|---|
| `—` | an extra comma in the arguments of '…': there is no value after it | 2 | `parser.py (extra_comma_error)` | — |
| `—` | an extra comma in the arguments of '…': there is no value before it | 2 | `parser.py (extra_comma_error)` | — |
| `—` | the expression is deeper than the compiler supports (more than … levels of brackets or chained operations) | 2 | `parser.py (too_complex)` | — |
| `—` | the file ended before the statement was complete: expected … | 2 | `parser.py (consume)` | — |
| `—` | expected … but found … | 2 | `parser.py (consume)` | — |
| `—` | '…' is a reserved word and cannot be a name | 2 | `parser.py (check_name)` | — |
| `—` | '…' is a builtin's name and cannot be the name of a variable or a parameter | 2 | `parser.py (binding)` | — |
| `—` | a tuple has two fields or more | 2 | `parser.py (parse_tuple_type)` | — |
| `—` | an invalid field definition inside the struct | 2 | `parser.py (parse_struct_field)` | — |
| `—` | the left side of '…' cannot be modified | 2 | `parser.py (_parse_statement)` | — |
| `—` | the left side of '=' cannot be assigned to | 2 | `parser.py (_parse_statement)` | — |
| `—` | 'from' comes before 'with': error.name from e with values | 2 | `parser.py (parse_error_context)` | — |
| `—` | expected a fallback value or "name:" after 'iferr' | 2 | `parser.py (parse_catch)` | — |
| `—` | 'iferr' does not chain: handle the error once | 2 | `parser.py (parse_catch)` | — |
| `—` | the file ended before the expression was complete: expected a value or an expression | 2 | `parser.py (parse_primary)` | — |
| `—` | the line ended abruptly: expected … | 2 | `parser.py (consume)` | — |
| `—` | '?' once: an optional type is not optional again | 2 | `parser.py (parse_type)` | — |
| `—` | the field '…' is repeated in the tuple | 2 | `parser.py (parse_tuple_type)` | — |
| `—` | the blocks nest deeper than the compiler supports (more than … levels) | 2 | `parser.py (parse_block)` | — |
| `—` | … needs a body (a block) after the colon | 2 | `parser.py (_parse_block)` | — |
| `—` | an unexpected token … after the end of the statement | 2 | `parser.py (parse_statement)` | — |
| `—` | the extern function '…' cannot be generic | 2 | `parser.py (_parse_statement)` | — |
| `—` | an extern function is a declaration with no body: no ':' after it | 2 | `parser.py (_parse_statement)` | — |
| `—` | nested functions are not supported: a function defined inside the function '…' | 2 | `parser.py (_parse_statement)` | — |
| `—` | the trait '…' takes one type parameter | 2 | `parser.py (_parse_statement)` | — |
| `—` | the trait '…' needs a function signature on a following line | 2 | `parser.py (_parse_statement)` | — |
| `—` | the trait '…' has no signatures | 2 | `parser.py (_parse_statement)` | — |
| `—` | expected a call or an assignment after 'closure' | 2 | `parser.py (_parse_statement)` | — |
| `—` | after 'closure' comes one simple statement: a function call or an assignment | 2 | `parser.py (_parse_statement)` | — |
| `—` | the cstruct '…' cannot be generic | 2 | `parser.py (_parse_statement)` | — |
| `—` | the cstruct '…' does not implement traits | 2 | `parser.py (_parse_statement)` | — |
| `—` | expected an expression after '…' | 2 | `parser.py (parse_unary)` | — |
| `—` | expected a module name or a file path after 'import' | 2 | `parser.py (_parse_statement)` | — |
| `—` | expected the function's name in C between quotes after 'as' | 2 | `parser.py (_parse_statement)` | — |
| `—` | the enum '…' needs at least one member on a following line | 2 | `parser.py (_parse_statement)` | — |
| `—` | a trait's lines are function signatures with no body | 2 | `parser.py (_parse_statement)` | — |
| `—` | one signature per line, with no ':' and no body | 2 | `parser.py (_parse_statement)` | — |
| `—` | 'errors:' needs at least one error name on a following line | 2 | `parser.py (_parse_statement)` | — |
| `—` | an opaque struct with no fields cannot be packed | 2 | `parser.py (_parse_statement)` | — |
| `—` | expected ',' or ']' after the type-parameter name | 2 | `parser.py (parse_type_params)` | — |
| `—` | one member per line: name, or name(field type), or name = value | 2 | `parser.py (_parse_statement)` | — |
| `—` | one error name per line | 2 | `parser.py (_parse_statement)` | — |
| `—` | expected 'case' inside a 'match' block but found … | 2 | `parser.py (_parse_statement)` | — |
| `—` | the value of the enum member '…' is an integer literal | 2 | `parser.py (_parse_statement)` | — |
| `—` | named values (name = value) are only for building structs, not for calling a function pointer | 2 | `parser.py (parse_primary)` | — |
| `—` | an incomplete expression: expected a value but found … | 2 | `parser.py (parse_primary)` | — |
| `—` | a token that is not valid in this place: … | 2 | `parser.py (parse_primary)` | — |

## دلالي

| المعرّف | الرسالة | رمز الخروج | المصدر | مثال يسببها |
|---|---|---|---|---|
| `—` | the variable '…' is not defined in this scope | 2 | `semantic_analyzer.py (undefined_name_error)` | — |
| `—` | '…' is a global variable and cannot be changed inside the function '…' without declaring that | 2 | `semantic_analyzer.py (global_write_error)` | — |
| `—` | the result of … of type '!…' is dropped: it may be an unhandled error | 2 | `semantic_analyzer.py (fallible_misuse)` | — |
| `—` | … is of type '!…' (it may fail) and is not used as if it were '…' | 2 | `semantic_analyzer.py (fallible_misuse)` | — |
| `—` | unknown type '…' | 2 | `semantic_analyzer.py (resolve_declared)` | — |
| `—` | a tuple value with no known type: its type comes from its place | 2 | `semantic_analyzer.py (visit_TupleNode)` | — |
| `—` | … with no item type | 2 | `semantic_analyzer.py (empty_literal_type)` | — |
| `—` | the type of … '…' does not match the declared type '…' | 2 | `semantic_analyzer.py (apply_declared)` | — |
| `—` | the type '…' does not support indexing | 2 | `semantic_analyzer.py (_index_container_error)` | — |
| `—` | the value's type '…' does not match the pointee's type '…' | 2 | `semantic_analyzer.py (visit_DerefAssignNode)` | — |
| `—` | the type '…' is not defined | 2 | `semantic_analyzer.py (named_type_for_impl)` | — |
| `—` | the field '…' in the struct '…' has no type | 2 | `semantic_analyzer.py (untyped_field_error)` | — |
| `—` | the opaque struct '…' is not used by value: it has no fields and no size | 2 | `semantic_analyzer.py (opaque_by_value)` | — |
| `—` | the value's type '…' does not match the type of the field '…', which is '…' | 2 | `semantic_analyzer.py (visit_SetFieldNode)` | — |
| `—` | the returned value's type '…' does not match the declared return type '…' of the function '…' | 2 | `semantic_analyzer.py (visit_ReturnNode)` | — |
| `—` | the function or struct '…' is not defined | 2 | `semantic_analyzer.py (visit_FuncCallNode)` | — |
| `—` | your definition of '…'… shadows '…' imported from '…' in the whole file, and it is not defined yet at this line | 2 | `semantic_analyzer.py (raise_if_shadowing_definition_comes_later)` | — |
| `—` | the name '…' is defined in more than one imported file: … | 2 | `semantic_analyzer.py (imported_constant)` | — |
| `—` | '…' is a function's name, not a variable | 2 | `semantic_analyzer.py (undefined_name_error)` | — |
| `—` | '…' is a struct's name, not a variable | 2 | `semantic_analyzer.py (undefined_name_error)` | — |
| `—` | '…' is an imported module, not a value | 2 | `semantic_analyzer.py (undefined_name_error)` | — |
| `—` | 'global' is only used inside functions | 2 | `semantic_analyzer.py (visit_GlobalDeclNode)` | — |
| `—` | the function '…' is of type 'void' and returns no value that can be used | 2 | `semantic_analyzer.py (analyze_value)` | — |
| `—` | the type '…' is not valid: '…' … | 2 | `semantic_analyzer.py (resolve_optional)` | — |
| `—` | the tuple '…' has … fields but the value holds … | 2 | `semantic_analyzer.py (analyze_tuple)` | — |
| `—` | the field '…' in the tuple is of type '…' but the value is of type '…' | 2 | `semantic_analyzer.py (analyze_tuple)` | — |
| `—` | destructuring is for a tuple, and the value is of type '…' | 2 | `semantic_analyzer.py (visit_DestructureNode)` | — |
| `—` | the destructuring has … names and the tuple '…' has … fields | 2 | `semantic_analyzer.py (visit_DestructureNode)` | — |
| `—` | the return type '…' in '…' is not valid | 2 | `semantic_analyzer.py (resolve_function_type)` | — |
| `—` | the type '…' does not take item types in brackets | 2 | `semantic_analyzer.py (resolve_container_type)` | — |
| `—` | the form of the type '…' is not correct | 2 | `semantic_analyzer.py (bad_form)` | — |
| `—` | an array's size must be 1 or more | 2 | `semantic_analyzer.py (resolve_container_type)` | — |
| `—` | the fraction literal … where an integer '…' is expected | 2 | `semantic_analyzer.py (adapt_literal)` | — |
| `—` | cannot build … of type '…': the item type is not fully specified | 2 | `semantic_analyzer.py (empty_literal_type)` | — |
| `—` | the key type '…' is not supported in maps | 2 | `semantic_analyzer.py (dict_literal)` | — |
| `—` | '…' is not assigned to '…' implicitly: the value may not fit | 2 | `semantic_analyzer.py (apply_declared)` | — |
| `—` | the number is too large | 2 | `semantic_analyzer.py (visit_NumberNode)` | — |
| `—` | …: the unit is in no_default mode (nothing allocates from the default allocator) | 2 | `semantic_analyzer.py (no_default_error)` | — |
| `—` | 'no_default' is a header written at the top of the file before any statement | 2 | `semantic_analyzer.py (visit_NoDefaultNode)` | — |
| `—` | a literal value that allocates from the default allocator | 2 | `semantic_analyzer.py (check_literal_allocation)` | — |
| `—` | no … with an explicit allocator for a slot of type '…': it holds a managed value (a str, a list or a map) | 2 | `semantic_analyzer.py (check_explicit_allocator)` | — |
| `—` | '…' between '…' and '…': no type holds them both | 2 | `semantic_analyzer.py (numeric_peer)` | — |
| `—` | the comparison '…' is not supported for the type '…' | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | — |
| `—` | cannot add '…' and '…' with '+': the two types differ and there is no automatic conversion | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | — |
| `—` | the operation '…' is not supported for the types '…' and '…' | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | — |
| `—` | division by zero | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | — |
| `—` | item … is of type '…' and '…' was expected | 2 | `semantic_analyzer.py (optional_elements)` | — |
| `—` | an array needs at least one item | 2 | `semantic_analyzer.py (visit_ArrayNode)` | — |
| `—` | the variable or constant '…' is already defined in this scope | 2 | `semantic_analyzer.py (visit_ConstAssignNode)` | — |
| `—` | cannot assign a value of type '…' to the variable '…' of type '…' | 2 | `semantic_analyzer.py (visit_AssignNode)` | — |
| `—` | the value's type '…' does not match the item type '…' | 2 | `semantic_analyzer.py (visit_IndexAssignNode)` | — |
| `—` | the left side of '…' cannot be assigned to: the result of calling '…' is not a place | 2 | `semantic_analyzer.py (require_deref_target)` | — |
| `—` | 'new' with no allocator allocates from the default one | 2 | `semantic_analyzer.py (analyze_new)` | — |
| `—` | cannot make a pointer to 'void' | 2 | `semantic_analyzer.py (analyze_new)` | — |
| `—` | cannot make a pointer to 'nil' without a type | 2 | `semantic_analyzer.py (analyze_new)` | — |
| `—` | cannot add '…' and '…' with '+=': the two types differ and there is no automatic conversion | 2 | `semantic_analyzer.py (visit_AugAssignNode)` | — |
| `—` | the result of '…' here is of type '…' and cannot be stored in a place of type '…' | 2 | `semantic_analyzer.py (visit_AugAssignNode)` | — |
| `—` | … is only written inside a 'danger' region | 2 | `semantic_analyzer.py (require_unsafe)` | — |
| `—` | … is refused by the --no-unsafe option | 2 | `semantic_analyzer.py (forbid_when_no_unsafe)` | — |
| `—` | … cannot be of type '…': it holds a managed value (a str, a list or a map) | 2 | `semantic_analyzer.py (require_raw_element)` | — |
| `—` | the argument here is a written type (i64, byte, a struct's name, pointer[...], slice[...]), not a value | 2 | `semantic_analyzer.py (written)` | — |
| `—` | the type '…' is not fully specified or does not fit here | 2 | `semantic_analyzer.py (type_argument)` | — |
| `—` | 'unchecked' comes before an indexing or a conversion to a fixed-size type: unchecked container[index], unchecked i8(x) | 2 | `semantic_analyzer.py (visit_UncheckedNode)` | — |
| `—` | the index must be an integer but '…' was found | 2 | `semantic_analyzer.py (index_low_level)` | — |
| `—` | the constant '…' cannot be used as the loop variable | 2 | `semantic_analyzer.py (check_loop_variable)` | — |
| `—` | 'stop' cannot be used outside a loop | 2 | `semantic_analyzer.py (visit_BreakNode)` | — |
| `—` | 'skip' cannot be used outside a loop | 2 | `semantic_analyzer.py (visit_ContinueNode)` | — |
| `—` | 'trait' is only at the top level of the file | 2 | `semantic_analyzer.py (visit_TraitDefNode)` | — |
| `—` | '…' is a standard trait in the compiler and is not defined in a program | 2 | `semantic_analyzer.py (visit_TraitDefNode)` | — |
| `—` | the trait '…' is already defined (line …) | 2 | `semantic_analyzer.py (visit_TraitDefNode)` | — |
| `—` | the name '…' is already defined as a type | 2 | `semantic_analyzer.py (visit_TraitDefNode)` | — |
| `—` | an impl declaration is only at the top level of the file | 2 | `semantic_analyzer.py (visit_ImplementsNode)` | — |
| `—` | instantiating the generic … '…' never ends: every instance asks for one with a larger type (the depth limit is …) | 2 | `semantic_analyzer.py (check_generic_budget)` | — |
| `—` | the … '…' takes … (…), got … | 2 | `semantic_analyzer.py (generic_bindings)` | — |
| `—` | the field '…' in the generic struct has no type | 2 | `semantic_analyzer.py (generic_field_type)` | — |
| `—` | the type of the field '…' is not fully specified: '…' | 2 | `semantic_analyzer.py (generic_field_type)` | — |
| `—` | the enum '…' has no member named '…' | 2 | `semantic_analyzer.py (analyze_generic_enum_ctor)` | — |
| `—` | the member '…' in the enum '…' has no payload: use it without brackets | 2 | `semantic_analyzer.py (analyze_generic_enum_ctor)` | — |
| `—` | the member '…' in '…' needs …, got … | 2 | `semantic_analyzer.py (analyze_generic_enum_ctor)` | — |
| `—` | could not infer the type parameter '…' in '…' | 2 | `semantic_analyzer.py (infer_enum_args)` | — |
| `—` | the type parameters in '…' are types, not numbers | 2 | `semantic_analyzer.py (resolve_generic_type)` | — |
| `—` | the struct '…' is already defined (line …) | 2 | `semantic_analyzer.py (visit_StructDefNode)` | — |
| `—` | the field '…' in the cstruct '…' is of type '…': it has no layout in C | 2 | `semantic_analyzer.py (check_c_field)` | — |
| `—` | the field '…' cannot be of type '…' | 2 | `semantic_analyzer.py (struct_field_type)` | — |
| `—` | the default value of the field '…' is of type '…' but the field is of type '…' | 2 | `semantic_analyzer.py (struct_field_type)` | — |
| `—` | the struct '…' has only …, got … | 2 | `semantic_analyzer.py (analyze_struct_init)` | — |
| `—` | the struct '…' has no fields, but values were passed to it | 2 | `semantic_analyzer.py (analyze_struct_init)` | — |
| `—` | the value of the field '…' is of type '…' but the field in the struct '…' is of type '…' | 2 | `semantic_analyzer.py (analyze_struct_init)` | — |
| `—` | the field '…' of the struct '…' has no default value and its value must be passed | 2 | `semantic_analyzer.py (analyze_struct_init)` | — |
| `—` | the struct '…' is not defined | 2 | `semantic_analyzer.py (visit_StructInitNode)` | — |
| `—` | the type '…' has no fields | 2 | `semantic_analyzer.py (_struct_field)` | — |
| `—` | the struct '…' has no field named '…' | 2 | `semantic_analyzer.py (_struct_field)` | — |
| `—` | the member '…' in the tagged union '…' has a payload: build it with brackets, like ….…(…) | 2 | `semantic_analyzer.py (enum_member)` | — |
| `—` | 'enum' is only at the top level of the file | 2 | `semantic_analyzer.py (visit_EnumDefNode)` | — |
| `—` | the name '…' is already defined as a struct | 2 | `semantic_analyzer.py (visit_EnumDefNode)` | — |
| `—` | the enum '…' is already defined (line …) | 2 | `semantic_analyzer.py (visit_EnumDefNode)` | — |
| `—` | the name '…' is already used for a struct | 2 | `semantic_analyzer.py (visit_FuncDefNode)` | — |
| `—` | an 'extern' declaration is only at the top level of the file, not inside a function | 2 | `semantic_analyzer.py (visit_ExternFuncNode)` | — |
| `—` | an 'extern' declaration is refused by the --no-ffi option | 2 | `semantic_analyzer.py (visit_ExternFuncNode)` | — |
| `—` | the name '…' is already defined | 2 | `semantic_analyzer.py (visit_ExternFuncNode)` | — |
| `—` | the function '…' …, got … | 2 | `semantic_analyzer.py (analyze_extern_call)` | — |
| `—` | 'err_closure' in the function '…', which does not return an error | 2 | `semantic_analyzer.py (visit_DeferNode)` | — |
| `—` | the variable '…' is not defined: an assignment in 'closure' does not define a new variable | 2 | `semantic_analyzer.py (visit_DeferNode)` | — |
| `—` | 'return' cannot be used outside a function | 2 | `semantic_analyzer.py (visit_ReturnNode)` | — |
| `—` | the function '…' is of type 'void' and cannot return a value | 2 | `semantic_analyzer.py (visit_ReturnNode)` | — |
| `—` | the function '…' returns '!void': either 'return' alone or 'return error.name' | 2 | `semantic_analyzer.py (fallible_return)` | — |
| `—` | 'errors:' is only at the top level of the file | 2 | `semantic_analyzer.py (visit_ErrorSetNode)` | — |
| `—` | the error '…' is not defined | 2 | `semantic_analyzer.py (visit_ErrorValueNode)` | — |
| `—` | 'try' in the function '…', which does not return an error (its type is '…') | 2 | `semantic_analyzer.py (visit_TryNode)` | — |
| `—` | 'try' on an expression that cannot fail (its type is '…') | 2 | `semantic_analyzer.py (visit_TryNode)` | — |
| `—` | 'with' and 'from' follow an error value, but '…' was found | 2 | `semantic_analyzer.py (visit_ErrorContextNode)` | — |
| `—` | 'iferr' after an expression that cannot fail and is never nil (its type is '…') | 2 | `semantic_analyzer.py (visit_CatchNode)` | — |
| `—` | an optional value holds no error to name '…' | 2 | `semantic_analyzer.py (visit_CatchNode)` | — |
| `—` | an 'iferr' block is expected to give a value of type '…' | 2 | `semantic_analyzer.py (visit_CatchNode)` | — |
| `—` | the fallback value is of type '…' and the expression returns '…' | 2 | `semantic_analyzer.py (yields_on_every_path)` | — |
| `—` | the function '…' is not defined | 2 | `semantic_analyzer.py (visit_FuncCallNode)` | — |
| `—` | named values (name = value) are only for building structs, and '…' is not a struct | 2 | `semantic_analyzer.py (visit_FuncCallNode)` | — |
| `—` | '…' is a variable, not a function | 2 | `semantic_analyzer.py (visit_FuncCallNode)` | — |
| `—` | '…' …, got … | 2 | `semantic_analyzer.py (analyze_builtin)` | — |
| `—` | '…' is only used in the head of a 'for' loop | 2 | `semantic_analyzer.py (analyze_builtin)` | — |
| `—` | argument number … to '…' cannot be printed: … | 2 | `semantic_analyzer.py (analyze_joined_arg)` | — |
| `—` | the last allocator argument to '…' is left out | 2 | `semantic_analyzer.py (analyze_call)` | — |
| `—` | '…' does not implement '…', which '…' requires | 2 | `semantic_analyzer.py (check_type_constraints)` | — |
| `—` | the function '…' is declared with the return type '…' but it returns no value | 2 | `semantic_analyzer.py (instantiate)` | — |
| `—` | the extern function '…' cannot be taken as a value | 2 | `semantic_analyzer.py (function_value)` | — |
| `—` | the function '…' cannot be taken as a value: its parameter or return types are not fully specified | 2 | `semantic_analyzer.py (function_value)` | — |
| `—` | '…' of type '…' …, got … | 2 | `semantic_analyzer.py (analyze_indirect_call)` | — |
| `—` | no function '…' is called with a dot on a value of type '…' | 2 | `semantic_analyzer.py (try_uniform_call)` | — |
| `—` | '…' is not a module imported in this file | 2 | `semantic_analyzer.py (visit_CallExprNode)` | — |
| `—` | '…' is of type '…' and is not a function to call | 2 | `semantic_analyzer.py (visit_CallExprNode)` | — |
| `—` | there is no global variable named '…' | 2 | `semantic_analyzer.py (visit_GlobalDeclNode)` | — |
| `—` | '…' is a command, not a function that returns a value | 2 | `semantic_analyzer.py (analyze_value)` | — |
| `—` | the type '…' is only a function's return type | 2 | `semantic_analyzer.py (resolve_declared)` | — |
| `—` | the return type '…' is not valid | 2 | `semantic_analyzer.py (resolve_declared)` | — |
| `—` | the type '…' was removed: write its width, usually … | 2 | `semantic_analyzer.py (resolve_declared)` | — |
| `—` | the type 'slice' needs its item type | 2 | `semantic_analyzer.py (resolve_declared)` | — |
| `—` | the type 'pointer' needs its pointee type | 2 | `semantic_analyzer.py (resolve_declared)` | — |
| `—` | the type of the field '…' in the tuple is not valid: '…' | 2 | `semantic_analyzer.py (resolve_tuple_type)` | — |
| `—` | the type of the parameter '…' in '…' is not valid | 2 | `semantic_analyzer.py (resolve_function_type)` | — |
| `—` | the items of '…' cannot be of type '…' | 2 | `semantic_analyzer.py (element)` | — |
| `—` | cannot make a pointer to '…' | 2 | `semantic_analyzer.py (resolve_container_type)` | — |
| `—` | the pointee's type is not fully specified: '…' | 2 | `semantic_analyzer.py (resolve_container_type)` | — |
| `—` | the literal … is outside the range of '…' (… to …) | 2 | `semantic_analyzer.py (adapt_literal)` | — |
| `—` | the array is declared with size … but the value holds … | 2 | `semantic_analyzer.py (list_literal)` | — |
| `—` | the constant '…' is not defined in its module | 2 | `semantic_analyzer.py (visit_VarNode)` | — |
| `—` | 'default' is named | 2 | `semantic_analyzer.py (visit_VarNode)` | — |
| `—` | the logical operator '…' needs boolean values but the type '…' was found | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | — |
| `—` | the bitwise operation '…' is only for integers but the type '…' was found | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | — |
| `—` | cannot compare the different types '…' and '…' | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | — |
| `—` | the bitwise not '~' is only for integers but the type '…' was found | 2 | `semantic_analyzer.py (visit_UnaryOpNode)` | — |
| `—` | the not operator '!' needs a boolean value but the type '…' was found | 2 | `semantic_analyzer.py (visit_UnaryOpNode)` | — |
| `—` | every item of … must be of the same type (expected '…' and found '…') | 2 | `semantic_analyzer.py (_unify_element_types)` | — |
| `—` | an array's size must be an integer but '…' was found | 2 | `semantic_analyzer.py (visit_ArrayNode)` | — |
| `—` | the value of the constant '…' cannot be changed | 2 | `semantic_analyzer.py (visit_AssignNode)` | — |
| `—` | the index … is outside the array's bounds (the size is …) | 2 | `semantic_analyzer.py (_check_array_bounds)` | — |
| `—` | a pointer cannot be indexed | 2 | `semantic_analyzer.py (_index_container_error)` | — |
| `—` | a string's index must be an integer but '…' was found | 2 | `semantic_analyzer.py (visit_IndexNode)` | — |
| `—` | the old form for defining an array was removed | 2 | `semantic_analyzer.py (visit_IndexAssignNode)` | — |
| `—` | the value's type '…' does not match the list's item type '…' | 2 | `semantic_analyzer.py (visit_IndexAssignNode)` | — |
| `—` | '+=' on a str allocates from the default allocator | 2 | `semantic_analyzer.py (visit_AugAssignNode)` | — |
| `—` | … must be a boolean value (true/false) but it is of type '…' | 2 | `semantic_analyzer.py (check_condition)` | — |
| `—` | the loop variable '…' was defined earlier with the type '…' and cannot take items of type '…' | 2 | `semantic_analyzer.py (check_loop_variable)` | — |
| `—` | the type '…' cannot be used in 'match' | 2 | `semantic_analyzer.py (visit_SwitchNode)` | — |
| `—` | the fraction type '…' cannot be used in 'match' | 2 | `semantic_analyzer.py (visit_SwitchNode)` | — |
| `—` | the 'match' on the enum '…' does not name: … | 2 | `semantic_analyzer.py (visit_SwitchNode)` | — |
| `—` | the 'match' on the error of '…' does not name: … | 2 | `semantic_analyzer.py (check_error_sets)` | — |
| `—` | '…' is not a type parameter in '…' | 2 | `semantic_analyzer.py (check_constraints_declared)` | — |
| `—` | the trait '…' is not defined | 2 | `semantic_analyzer.py (visit_TraitDefNode)` | — |
| `—` | the function '…' is repeated in the trait '…' | 2 | `semantic_analyzer.py (visit_TraitDefNode)` | — |
| `—` | the function '…' in the trait '…' takes no parameter of '…' | 2 | `semantic_analyzer.py (visit_TraitDefNode)` | — |
| `—` | the trait '…' is for the builtin types only and a type of your own does not implement it | 2 | `semantic_analyzer.py (register_impl)` | — |
| `—` | the type parameter '…' is repeated in the … '…' | 2 | `semantic_analyzer.py (register_generic_template)` | — |
| `—` | the type parameter '…' in the … '…' is named after a builtin type | 2 | `semantic_analyzer.py (register_generic_template)` | — |
| `—` | the field '…' is repeated in the struct '…' | 2 | `semantic_analyzer.py (visit_StructDefNode)` | — |
| `—` | the field '…' in the cstruct '…' has no type | 2 | `semantic_analyzer.py (visit_StructDefNode)` | — |
| `—` | the struct '…' holds itself by value in the field '…' (its size would be infinite) | 2 | `semantic_analyzer.py (check_field_references)` | — |
| `—` | the struct '…' is defined after '…' and is not held by value before it is defined | 2 | `semantic_analyzer.py (check_field_references)` | — |
| `—` | the pointer of type '…' has no fields | 2 | `semantic_analyzer.py (_struct_field)` | — |
| `—` | the width of the enum '…' is an integer type with its size, not '…' | 2 | `semantic_analyzer.py (visit_EnumDefNode)` | — |
| `—` | the value of the member '…' (…) is outside the range of '…' (… to …) | 2 | `semantic_analyzer.py (visit_EnumDefNode)` | — |
| `—` | the member '…' is repeated in the enum '…' | 2 | `semantic_analyzer.py (visit_EnumDefNode)` | — |
| `—` | the tagged union '…': a width is not given for a tagged union (its tag is always i64) | 2 | `semantic_analyzer.py (visit_EnumDefNode)` | — |
| `—` | the parameter name '…' is repeated in the function '…' | 2 | `semantic_analyzer.py (visit_FuncDefNode)` | — |
| `—` | the return type 'nil' is not supported; use 'void' for functions that return no value | 2 | `semantic_analyzer.py (visit_FuncDefNode)` | — |
| `—` | the type 'str_or_nil' was removed: write str? | 2 | `semantic_analyzer.py (c_type)` | — |
| `—` | the struct '…' by value in … of the extern function '…': Meem does not pass structs to C by value | 2 | `semantic_analyzer.py (c_type)` | — |
| `—` | the type '…' in … of the extern function '…': … | 2 | `semantic_analyzer.py (c_type)` | — |
| `—` | the parameter '…' in the extern function '…' is a function C will call: pass the name of a defined function directly | 2 | `semantic_analyzer.py (analyze_extern_call)` | — |
| `—` | the argument for the parameter '…' in the extern function '…' must be of type '…' (…) but '…' was passed | 2 | `semantic_analyzer.py (analyze_extern_call)` | — |
| `—` | an 'iferr' block in a 'closure' is not left with '…': the function is leaving already | 2 | `semantic_analyzer.py (visit_DeferNode)` | — |
| `—` | the function '…' must return a value of type '…' | 2 | `semantic_analyzer.py (visit_ReturnNode)` | — |
| `—` | the function '…' returns '!…': return a value or an error | 2 | `semantic_analyzer.py (fallible_return)` | — |
| `—` | the returned value's type '…' does not match '…' in the return type '!…' of the function '…' | 2 | `semantic_analyzer.py (fallible_return)` | — |
| `—` | the error '…' is from the standard set: it is not defined again | 2 | `semantic_analyzer.py (visit_ErrorSetNode)` | — |
| `—` | 'from' takes a value of type 'error' but '…' was found | 2 | `semantic_analyzer.py (visit_ErrorContextNode)` | — |
| `—` | 'with' takes single values (a str, an integer, a fraction, a bool, a char, an enum, an error) but '…' was found | 2 | `semantic_analyzer.py (visit_ErrorContextNode)` | — |
| `—` | 'iferr _' in a statement of its own: no fallback value is given | 2 | `semantic_analyzer.py (visit_CatchNode)` | — |
| `—` | 'iferr value' on a '!void' expression, which has no result | 2 | `semantic_analyzer.py (visit_CatchNode)` | — |
| `—` | the fallback value is of type '…' and the expression returns '…' on success | 2 | `semantic_analyzer.py (visit_CatchNode)` | — |
| `—` | '…' is a variable of type '…': it does not hold the error | 2 | `semantic_analyzer.py (visit_CatchNode)` | — |
| `—` | '…(...)' takes the member's number only | 2 | `semantic_analyzer.py (visit_FuncCallNode)` | — |
| `—` | '…(...)' takes a number (the member's number from 0), not '…' | 2 | `semantic_analyzer.py (visit_FuncCallNode)` | — |
| `—` | '…' with no allocator allocates from the default one (or frees to it) | 2 | `semantic_analyzer.py (analyze_builtin)` | — |
| `—` | could not settle what the function '…' returns at this recursive call | 2 | `semantic_analyzer.py (analyze_call)` | — |
| `—` | argument number … to '…' must be of type '…' but '…' was passed | 2 | `semantic_analyzer.py (analyze_indirect_call)` | — |
| `—` | '…' is ambiguous in a dot call: … | 2 | `semantic_analyzer.py (try_uniform_call)` | — |
| `—` | '…' declares '…' and has no '…' function, and one cannot be derived: … | 2 | `semantic_analyzer.py (verify_impls)` | — |
| `—` | the module '…' is refused by the --no-system option | 2 | `semantic_analyzer.py (check_system_imports)` | — |
| `—` | 'unchecked' comes before an assignment to an item: unchecked container[index] = value | 2 | `semantic_analyzer.py (analyze_statement)` | — |
| `—` | '…' is defined locally in the function before it is declared global | 2 | `semantic_analyzer.py (visit_GlobalDeclNode)` | — |
| `—` | pointers are only compared with '==' and '!=' | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | — |
| `—` | cannot compare '…' with '…': two different kinds of pointer | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | — |
| `—` | cannot compare '…' with '…' | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | — |
| `—` | '…' between two optional values ('…') is not supported | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | — |
| `—` | comparing lists, arrays, maps and structs directly is not supported | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | — |
| `—` | '+' on two non-constant strings allocates from the default allocator | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | — |
| `—` | the minus operator '-' only applies to numbers but the type '…' was found | 2 | `semantic_analyzer.py (visit_UnaryOpNode)` | — |
| `—` | '-' on '…': an unsigned type has no negative | 2 | `semantic_analyzer.py (visit_UnaryOpNode)` | — |
| `—` | the variable '…' was defined earlier with the type '…' and cannot be defined again with the type '…' | 2 | `semantic_analyzer.py (visit_AssignNode)` | — |
| `—` | '…' starts with the value nil and no type | 2 | `semantic_analyzer.py (visit_AssignNode)` | — |
| `—` | a list's or an array's index must be an integer but '…' was found | 2 | `semantic_analyzer.py (visit_IndexNode)` | — |
| `—` | the value's type '…' does not match the map's value type '…' | 2 | `semantic_analyzer.py (visit_IndexAssignNode)` | — |
| `—` | the default branch 'case _' is repeated | 2 | `semantic_analyzer.py (visit_SwitchNode)` | — |
| `—` | '…' may return the error '…', which is not in its declared set {…} | 2 | `semantic_analyzer.py (check_error_sets)` | — |
| `—` | the error set of '…' is not known here: add case _ | 2 | `semantic_analyzer.py (check_error_sets)` | — |
| `—` | '…' does not return the error '…' | 2 | `semantic_analyzer.py (check_error_sets)` | — |
| `—` | the field '…' has no default value and comes after the field '…', which has one | 2 | `semantic_analyzer.py (visit_StructDefNode)` | — |
| `—` | a value with no name after named values when building the struct '…' | 2 | `semantic_analyzer.py (analyze_struct_init)` | — |
| `—` | the field '…' was given a value more than once when building the struct '…' | 2 | `semantic_analyzer.py (analyze_struct_init)` | — |
| `—` | the value … is repeated in the enum '…': the members '…' and '…' | 2 | `semantic_analyzer.py (visit_EnumDefNode)` | — |
| `—` | the type of the parameter '…' cannot be '…' | 2 | `semantic_analyzer.py (visit_FuncDefNode)` | — |
| `—` | the error '…' is repeated in 'errors:' | 2 | `semantic_analyzer.py (visit_ErrorSetNode)` | — |
| `—` | the function '…' returns '…' in one place and '…' in another | 2 | `semantic_analyzer.py (check_container_return)` | — |
| `—` | argument number … to '…' is of type '…' and may be nil | 2 | `semantic_analyzer.py (analyze_builtin)` | — |
| `—` | the argument for the parameter '…' in the function '…' must be of type '…' but '…' was passed | 2 | `semantic_analyzer.py (analyze_call)` | — |
| `—` | '…' of type '…' is never nil | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | — |
| `—` | '…' between two values of the tagged union '…' needs 'impl Equatable' | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | — |
| `—` | the map's key should be of type '…', not '…' | 2 | `semantic_analyzer.py (visit_IndexNode)` | — |
| `—` | the map's key type '…' does not match the expected '…' | 2 | `semantic_analyzer.py (visit_IndexAssignNode)` | — |
| `—` | the pattern 'case ….…(...)' needs a tagged union but the expression is of type '…' | 2 | `semantic_analyzer.py (visit_SwitchNode)` | — |
| `—` | the enum '…' does not match the expression's enum '…' | 2 | `semantic_analyzer.py (visit_SwitchNode)` | — |
| `—` | the member '…' in the enum '…' has … fields but the case gave … | 2 | `semantic_analyzer.py (visit_SwitchNode)` | — |
| `—` | the field name '…' is repeated in the payload of the member '…' | 2 | `semantic_analyzer.py (visit_EnumDefNode)` | — |
| `—` | the type '…' in a function passed to C is not supported | 2 | `semantic_analyzer.py (c_type)` | — |
| `—` | cannot iterate over the type '…' | 2 | `semantic_analyzer.py (visit_ForInNode)` | — |
| `—` | the case's type '…' does not match the expression's type '…' | 2 | `semantic_analyzer.py (visit_SwitchNode)` | — |
| `—` | the tagged union '…' does not name itself by value: use pointer[…] | 2 | `semantic_analyzer.py (visit_EnumDefNode)` | — |
| `—` | 'len' does not work with the type '…' | 2 | `builtin_funcs.py (emit)` | — |
| `—` | '…' only works with maps but the type '…' was found | 2 | `builtin_funcs.py (_check_dict_and_key)` | — |
| `—` | '…' needs a pointer but the argument is of type '…' | 2 | `builtin_funcs.py (_require_pointer)` | — |
| `—` | argument number … to '…' must be … but the type '…' was found | 2 | `builtin_funcs.py (_require)` | — |
| `—` | 'range' is only used in the head of a 'for' loop | 2 | `builtin_funcs.py (emit)` | — |
| `—` | 'len' only works with lists, arrays, maps and strings but the type '…' was found | 2 | `builtin_funcs.py (check)` | — |
| `—` | 'append' only works with lists but … is of type '…' | 2 | `builtin_funcs.py (check)` | — |
| `—` | an item cannot be appended to the array … because its size is fixed | 2 | `builtin_funcs.py (check)` | — |
| `—` | 'append' cannot be used with the map … | 2 | `builtin_funcs.py (check)` | — |
| `—` | 'append' only works with lists but the type '…' was found | 2 | `builtin_funcs.py (emit)` | — |
| `—` | 'parse' reads text, not '…' | 2 | `builtin_funcs.py (check)` | — |
| `—` | 'parse' reads a number of the numeric types, not '…' | 2 | `builtin_funcs.py (check)` | — |
| `—` | 'wrapping' converts an integer into an integer type | 2 | `builtin_funcs.py (check)` | — |
| `—` | cannot convert … into a str | 2 | `builtin_funcs.py (check)` | — |
| `—` | 'copy' works with lists, maps, structs, arrays and strings but the type '…' was found | 2 | `builtin_funcs.py (check)` | — |
| `—` | 'copy' does not work with the type '…' | 2 | `builtin_funcs.py (emit)` | — |
| `—` | 'list_of' takes a list, not '…' | 2 | `builtin_funcs.py (check)` | — |
| `—` | argument number 1 to 'join' must be a list of strings but the type '…' was found | 2 | `builtin_funcs.py (check)` | — |
| `—` | the step of 'range' cannot be zero | 2 | `builtin_funcs.py (check)` | — |
| `—` | argument number … to '…' is of type '…' and cannot be put in a message | 2 | `builtin_funcs.py (check)` | — |
| `—` | '…' is for integers, not '…' | 2 | `builtin_funcs.py (check)` | — |
| `—` | the constant '…' cannot be freed: 'free' makes the pointer nil, which changes the constant | 2 | `builtin_funcs.py (check)` | — |
| `—` | argument number … to 'concat' is of type '…' and is not joined into a str | 2 | `builtin_funcs.py (check)` | — |
| `—` | the bounds of 'range' must be integers but the type '…' was found | 2 | `builtin_funcs.py (check)` | — |
| `—` | the item count in '…' is an integer, not '…' | 2 | `lowlevel.py (check)` | — |
| `—` | 'c_str' takes a str but '…' was found | 2 | `lowlevel.py (check)` | — |
| `—` | 'from_c_str' takes a c_str (pointer[u8]) but '…' was found | 2 | `lowlevel.py (check)` | — |
| `—` | 'slice' takes a pointer to a block but '…' was found | 2 | `lowlevel.py (check)` | — |
| `—` | a slice's length is an integer, not '…' | 2 | `lowlevel.py (check)` | — |
| `—` | 'raw_slice' takes a raw_pointer but '…' was found | 2 | `lowlevel.py (check)` | — |
| `—` | 'piece' takes a slice but '…' was found | 2 | `lowlevel.py (check)` | — |
| `—` | no cast from '…' to '…' | 2 | `lowlevel.py (check)` | — |
| `—` | '…' converts a number, not '…' | 2 | `lowlevel.py (check)` | — |
| `—` | '…' on a fraction needs a rounding: math.trunc, floor, ceil or round | 2 | `lowlevel.py (check)` | — |
| `—` | a piece's two bounds are integers, not '…' | 2 | `lowlevel.py (check)` | — |
| `—` | … is an allocator (of type 'allocator'), not '…' | 2 | `allocators.py (require_allocator)` | — |
| `—` | 'fixed_buffer' takes a slice[byte], not '…' | 2 | `allocators.py (check)` | — |
| `—` | argument number … to '…' must be a str but the type '…' was found | 2 | `collection_builtins.py (_require_text)` | — |
| `—` | the position in '…' is an integer, not '…' | 2 | `collection_builtins.py (_require_index)` | — |
| `—` | '…' takes … but the type '…' was found | 2 | `collection_builtins.py (_check_container_search)` | — |
| `—` | '…' on a list whose items are '…' is not supported | 2 | `collection_builtins.py (_check_container_search)` | — |
| `—` | the value is of type '…' and the list's items are '…' | 2 | `collection_builtins.py (_check_container_search)` | — |
| `—` | '…' works with lists but the type '…' was found | 2 | `collection_builtins.py (_require_list)` | — |
| `—` | the map's key is of type '…', not '…' | 2 | `collection_builtins.py (_check_container_search)` | — |
| `—` | 'sort' on a list whose items are '…' is not supported | 2 | `collection_builtins.py (check)` | — |
| `—` | the comparator of 'sort_by' is of type '…' but '…' was found | 2 | `collection_builtins.py (check)` | — |
| `—` | '…' works with maps but the type '…' was found | 2 | `collection_builtins.py (check)` | — |
| `—` | 'str_from_bytes' takes a slice[byte], not '…' | 2 | `collection_builtins.py (check)` | — |
| `—` | argument number … to '…' must be '…', not '…' | 2 | `std_intrinsics.py (_expect)` | — |
| `—` | '_slice_data' takes a slice, not '…' | 2 | `std_intrinsics.py (check)` | — |
| `—` | the module '…' does not exist | 2 | `modules.py (locate)` | — |
| `—` | '…' is private to the module '…' (defined there with 'private') | 2 | `modules.py (qualified)` | — |
| `—` | the enum '…' is defined in more than one imported file: … | 2 | `modules.py (enum_name)` | — |
| `—` | the struct '…' is defined in more than one imported file: … | 2 | `modules.py (type_name)` | — |
| `—` | cannot assign to '….…': what the module '…' exports are constants, functions and structs, and they are not changed from outside it | 2 | `modules.py (visit)` | — |
| `—` | this file is a program, not a library: it has an executable statement at the top level | 2 | `modules.py (check_library_statements)` | — |
| `—` | the imported file does not exist: … | 2 | `modules.py (locate)` | — |
| `—` | '…' is a variable private to the module '…' | 2 | `modules.py (qualified)` | — |
| `—` | '…' does not end in .meem: the main file must be a Meem source file | 2 | `modules.py (load_program)` | — |
| `—` | an 'import' statement after other statements | 2 | `modules.py (load_module)` | — |
| `—` | the name '…' is used for two modules imported in this file | 2 | `modules.py (load_module)` | — |
| `—` | a circular import: … | 2 | `modules.py (resolve_import)` | — |
| `—` | the imported file '…' is not UTF-8 | 2 | `modules.py (resolve_import)` | — |
| `—` | '….…' is a function or a struct, not a constant | 2 | `modules.py (qualified)` | — |
| `—` | the module '…' holds no struct named '…' | 2 | `modules.py (type_expr)` | — |
| `—` | '…' is a standard module's name, and the project has a file with the same name: … | 2 | `modules.py (locate)` | — |
| `—` | '….…' is a constant, not a function | 2 | `modules.py (qualified)` | — |
| `—` | the module '…' does not hold '…' | 2 | `modules.py (qualified)` | — |
| `—` | the reference-counting machinery was used (…) and MEEM_FORBID_RC forbids it | 2 | `codegen.py (forbid_rc)` | — |
| `—` | verification of the generated LLVM code failed: … | 2 | `codegen.py (finish_module)` | — |
| `—` | an internal compiler error during the check (…): … | 2 | `main.py (check_source)` | — |

## تحذير

| المعرّف | الرسالة | رمز الخروج | المصدر | مثال يسببها |
|---|---|---|---|---|
| `—` | the variable '…' may be used here before a value is assigned to it | 0 | `semantic_analyzer.py (check_assigned)` | — |
| `—` | this assignment creates a local variable that shadows the global '…' | 0 | `semantic_analyzer.py (warn_shadowed_global)` | — |
| `—` | … '…' named after … '…' | 0 | `semantic_analyzer.py (warn_type_name)` | — |
| `—` | a new assignment to '…' after it was named in 'closure': the closure will work on the new value, not the old one | 0 | `semantic_analyzer.py (visit_AssignNode)` | — |
| `—` | the generic … '…' passed … instances | 0 | `semantic_analyzer.py (check_generic_budget)` | — |
| `—` | the function '…' was defined again | 0 | `semantic_analyzer.py (visit_FuncDefNode)` | — |
| `—` | the function '…' may end without returning a value | 0 | `semantic_analyzer.py (visit_FuncDefNode)` | — |
| `—` | '…' is named in a 'closure' that runs after this return: it may return what you freed | 0 | `semantic_analyzer.py (visit_ReturnNode)` | — |
| `—` | the name '…' is reserved for a builtin | 0 | `semantic_analyzer.py (warn_builtin_name)` | — |
| `—` | this code will never run | 0 | `semantic_analyzer.py (_analyze_block)` | — |
| `—` | this expression does no work as a statement of its own | 0 | `semantic_analyzer.py (analyze_statement)` | — |
| `—` | the result of 'new' is dropped: the slot cannot be reached or freed after this line | 0 | `semantic_analyzer.py (analyze_statement)` | — |
| `—` | the declared size (…) differs from how many items there are (…) | 0 | `semantic_analyzer.py (visit_ArrayNode)` | — |
| `—` | (in a function that was never called) … | 0 | `semantic_analyzer.py (demote_unused)` | — |
| `—` | … '…' … the builtin with the same name | 0 | `semantic_analyzer.py (warn_builtin_name)` | — |
| `—` | '…' is manual memory: a double free and use after free are only caught with --debug-mem | 0 | `semantic_analyzer.py (analyze_builtin)` | — |
| `—` | the key … is repeated in the map | 0 | `semantic_analyzer.py (dict_literal)` | — |
| `—` | 'case _' is never reached: every error of '…' is named | 0 | `semantic_analyzer.py (check_error_sets)` | — |
| `—` | the value … is repeated in 'match' | 0 | `semantic_analyzer.py (visit_SwitchNode)` | — |
| `—` | '…' is a standard module's name; the standard one was imported, not the file … | 0 | `modules.py (locate)` | — |
| `—` | defining … '…' here shadows '…' imported from '…' | 0 | `modules.py (warn_shadowed_imports)` | — |
| `—` | no evidence that it is freed … '…': … | 0 | `memory_check.py (check_body)` | — |
| `—` | 'free(…)' returns the list alone: the parts from 'split' inside it are left with no owner | 0 | `memory_check.py (check_body)` | — |
| `—` | … '…' is allocated on every … and never freed: … | 0 | `memory_check.py (check_body)` | — |
| `—` | no evidence that … '…' is freed: … | 0 | `memory_check.py (check_body)` | — |

## توليد الكود

| المعرّف | الرسالة | رمز الخروج | المصدر | مثال يسببها |
|---|---|---|---|---|
| `—` | could not generate code for this statement (…): … | 2 | `codegen.py (wrap_internal_error)` | — |
| `—` | cannot convert the type '…' to '…' | 2 | `codegen.py (coerce)` | — |
| `—` | the operation '…' is not supported for the type '…' | 2 | `codegen.py (numeric_bin_op)` | — |
| `—` | the operation '…' is not supported for the types '…' and '…' | 2 | `codegen.py (apply_bin_op)` | — |
| `—` | this expression is not a place that can be modified | 2 | `codegen.py (eval_slot)` | — |
| `—` | the expression type '…' is not supported in code generation | 2 | `codegen.py (_eval_expr)` | — |
| `—` | the struct '…' has only … fields, got … | 2 | `codegen.py (build_struct)` | — |
| `—` | the node '…' has no type from the semantic analyzer (…) | 2 | `codegen.py (sem)` | — |
| `—` | the variable '…' is not defined | 2 | `codegen.py (lookup_var)` | — |
| `—` | the key type '…' is not supported in maps | 2 | `codegen.py (dict_runtime)` | — |
| `—` | a value of type 'void' cannot be stored in a map | 2 | `codegen.py (dict_runtime)` | — |
| `—` | the function '…' needs … arguments, got … | 2 | `codegen.py (call_function)` | — |
| `—` | the call to '…' has no function instance from the semantic analyzer | 2 | `codegen.py (call_function)` | — |
| `—` | 'try' in a function that does not return an error | 2 | `codegen.py (fail_current)` | — |
| `—` | 'deref' needs a pointer but the type '…' was found | 2 | `codegen.py (deref_slot)` | — |
| `—` | 'free' needs a pointer but the type '…' was found | 2 | `codegen.py (emit_free)` | — |
| `—` | the type '…' does not support indexing | 2 | `codegen.py (index_slot)` | — |
| `—` | a list's or an array's index must be an integer, not '…' | 2 | `codegen.py (index_slot)` | — |
| `—` | a str's index must be an integer, not '…' | 2 | `codegen.py (eval_string_index)` | — |
| `—` | … must be a boolean value but it is of type '…' | 2 | `codegen.py (eval_condition)` | — |
| `—` | the symbol '…' is not in … (the extern declaration of '…') | 2 | `codegen.py (check_extern_symbols)` | — |
| `—` | no analyzed instance of the function '…' with the types (…) | 2 | `codegen.py (function_instance)` | — |
| `—` | this call's result is not a place that can be modified | 2 | `codegen.py (eval_slot)` | — |
| `—` | the type '…' has no fields | 2 | `codegen.py (eval_slot)` | — |
| `—` | the struct '…' has no field named '…' | 2 | `codegen.py (eval_slot)` | — |
| `—` | the logical operator '…' needs boolean values but the type '…' was found | 2 | `codegen.py (operand)` | — |
| `—` | 'stop' outside a loop | 2 | `codegen.py (_execute_statement)` | — |
| `—` | the bounds of 'range' must be integers but the type '…' was found | 2 | `codegen.py (execute_range_loop)` | — |
| `—` | 'skip' outside a loop | 2 | `codegen.py (_execute_statement)` | — |
| `—` | 'range' takes one to three arguments | 2 | `codegen.py (execute_range_loop)` | — |
| `—` | the field '…' has no value | 2 | `codegen.py (build_struct)` | — |
| `—` | the library '…' named in the extern declaration of '…' is missing or could not be loaded (…) | 2 | `codegen.py (check_extern_symbols)` | — |
| `—` | there is no global variable named '…' to declare here | 2 | `codegen.py (_execute_statement)` | — |
| `—` | the type '…' cannot be joined with strings | 2 | `codegen.py (text_pieces)` | — |
| `—` | a value of type 'void' cannot be printed | 2 | `codegen.py (emit_print_plain)` | — |
| `—` | 'return' outside a function | 2 | `codegen.py (_execute_statement)` | — |
| `—` | the function is of type 'void' and cannot return a value | 2 | `codegen.py (_execute_statement)` | — |
| `—` | the function must return a value of type '…' | 2 | `codegen.py (_execute_statement)` | — |
| `—` | the function or struct '…' is not defined | 2 | `codegen.py (_eval_expr)` | — |
| `—` | the variable '…' is already defined and cannot be defined again as a constant | 2 | `codegen.py (_execute_statement)` | — |
| `—` | the constant '…' cannot be defined again | 2 | `codegen.py (_execute_statement)` | — |
| `—` | the value of the constant '…' cannot be changed | 2 | `codegen.py (_execute_statement)` | — |
| `—` | the type '…' does not support assigning by index | 2 | `codegen.py (_execute_statement)` | — |
| `—` | cannot iterate over the type '…' | 2 | `codegen.py (_execute_statement)` | — |

## تشغيل

| المعرّف | الرسالة | رمز الخروج | المصدر | مثال يسببها |
|---|---|---|---|---|
| `—` | the separator of 'split' cannot be an empty string | 3 | `builtin_funcs.py (emit)` | — |
| `—` | the text to replace in 'replace' cannot be empty | 3 | `builtin_funcs.py (emit)` | — |
| `—` | the block's item count %lld is invalid (negative, or larger than possible) | 3 | `lowlevel.py (allocate_block)` | — |
| `—` | out of memory: could not allocate a block of %lld items | 3 | `lowlevel.py (_allocate)` | — |
| `—` | 'c_str' on a str whose value is nil (was it freed with free?) | 3 | `lowlevel.py (emit)` | — |
| `—` | the slice's length %lld is negative | 3 | `lowlevel.py (emit)` | — |
| `—` | raw_slice: a negative length, or a nil pointer with the length %lld | 3 | `lowlevel.py (emit)` | — |
| `—` | the piece from %lld to %lld is outside the slice (its length is %lld) | 3 | `lowlevel.py (emit)` | — |
| `—` | cast: the slice's size of %lld bytes does not divide by the new item's size %lld | 3 | `lowlevel.py (emit)` | — |
| `—` | the slice is longer than its block: its length is %lld items and the block is %lld bytes | 3 | `lowlevel.py (emit)` | — |
| `—` | … from an allocator that was ended with 'reset' | 3 | `allocators.py (require_live)` | — |
| `—` | out of memory: could not create the allocator | 3 | `allocators.py (create)` | — |
| `—` | out of memory: could not allocate %lld bytes from the allocator | 3 | `allocators.py (allocate)` | — |
| `—` | the allocator was already ended with 'reset' | 3 | `allocators.py (emit)` | — |
| `—` | system and default are not reset: 'reset' is for an arena and a tracker | 3 | `allocators.py (emit)` | — |
| `—` | a double free: the slot was already freed | 3 | `allocators.py (free)` | — |
| `—` | freeing with an allocator other than the one that allocated the slot | 3 | `allocators.py (free)` | — |
| `—` | freeing with an allocator that was ended with 'reset' | 3 | `allocators.py (free)` | — |
| `—` | a str whose value is nil cannot be used here (was it freed with free?) | 3 | `collection_builtins.py (_text)` | — |
| `—` | the index %lld is outside the list's bounds (its length is %lld) | 3 | `collection_builtins.py (_emit_list_remove)` | — |
| `—` | the position %lld is in the middle of a character: cutting by byte happens on a UTF-8 character boundary | 3 | `collection_builtins.py (_utf8_boundary_check)` | — |
| `—` | the insert position %lld is outside the list (0 to %lld) | 3 | `collection_builtins.py (emit)` | — |
| `—` | the index %lld is out of bounds (the size is %lld) | 3 | `collection_builtins.py (emit)` | — |
| `—` | using a slice after its block was freed: … | 3 | `codegen.py (check_slice_owner)` | — |
| `—` | a cyclic structure is not copied (a container holding itself, or nesting deeper than … levels) | 3 | `codegen.py (emit_copy_cycle_error)` | — |
| `—` | the type '…' overflowed in the operation '…' | 3 | `codegen.py (int_arith)` | — |
| `—` | unhandled error: %s | 3 | `codegen.py (fail_current)` | — |
| `—` | dereferencing a pointer whose value is nil (check it first: pointer != nil) | 3 | `codegen.py (require_pointer)` | — |
| `—` | freeing a pointer whose value is nil (was it freed before?) | 3 | `codegen.py (emit_free)` | — |
| `—` | freeing a container whose value is nil (was it freed before?) | 3 | `codegen.py (emit_free_container)` | — |
| `—` | freeing a str that owns no buffer (a literal, or nil, or already freed) | 3 | `codegen.py (emit_free_str)` | — |
| `—` | freeing part of a str: free the str that fills its buffer (not a part of it and not one appended after it), or it was already freed under another name | 3 | `codegen.py (emit_free_str)` | — |
| `—` | the index %lld is outside the str's bounds (the length is %lld) | 3 | `codegen.py (eval_string_index)` | — |
| `—` | the index %lld is outside the slice's bounds (its length is %lld) | 3 | `codegen.py (low_level_slot)` | — |
| `—` | the value %lld is outside the range of '…' (… to …) | 3 | `codegen.py (numeric_cast)` | — |
| `—` | the value %llu is outside the range of '…' (… to …) | 3 | `codegen.py (numeric_cast)` | — |
| `—` | the key '%s' is not in the map | 3 | `codegen.py (emit_missing_key_error)` | — |
| `—` | the shift amount %lld is outside the range 0 to … | 3 | `codegen.py (numeric_bin_op)` | — |
| `—` | the container '…' was used after it was freed (its value is nil) | 3 | `codegen.py (check_freed_container)` | — |
| `—` | using the str after it was freed (…) | 3 | `codegen.py (check_str_live)` | — |
| `—` | using a pointer after it was freed: … | 3 | `codegen.py (require_pointer)` | — |
| `—` | freeing a slice that owns no block (empty, or already freed, or from raw_slice) | 3 | `codegen.py (emit_free)` | — |
| `—` | freeing part of a block: free the whole slice that alloc returned | 3 | `codegen.py (emit_free)` | — |
| `—` | a double free: … | 3 | `codegen.py (emit_free)` | — |
| `—` | freeing a container with an allocator other than the one that allocated it | 3 | `codegen.py (emit_free_container)` | — |
| `—` | a double free: the container was already freed (under another name holding it) | 3 | `codegen.py (emit_free_container)` | — |
| `—` | a double free: the str was already freed (under another name holding it) | 3 | `codegen.py (emit_free_str)` | — |
| `—` | the index %lld is outside the block (it holds %lld items) | 3 | `codegen.py (low_level_slot)` | — |
| `—` | the value is larger than the range of '…' | 3 | `codegen.py (numeric_cast)` | — |
| `—` | cannot convert the fraction %s to an integer: outside the integer range, or not a number | 3 | `codegen.py (numeric_cast)` | — |
| `—` | the key %lld is not in the map | 3 | `codegen.py (emit_missing_key_error)` | — |
| `—` | division by zero | 3 | `codegen.py (numeric_bin_op)` | — |
| `—` | the remainder of a division by zero | 3 | `codegen.py (numeric_bin_op)` | — |
| `—` | the result of '…' is outside the integer range: the smallest integer with -1 as the divisor | 3 | `codegen.py (numeric_bin_op)` | — |
| `—` | the value %lld is outside the range of the type '…' for the parameter '…' in the extern function '…' | 3 | `codegen.py (call_extern)` | — |
| `—` | using the list or the map after it was freed (…) | 3 | `codegen.py (check_freed_container)` | — |
| `—` | freeing with the default allocator a slot allocated from another one: free it with that one, free(pointer, allocator) | 3 | `codegen.py (emit_free)` | — |
| `—` | the value %lld returned by the function '…' is outside the range of '…' that C expects | 3 | `codegen.py (c_callback)` | — |
| `—` | the step of 'range' cannot be zero | 3 | `codegen.py (execute_range_loop)` | — |
| `—` | the function '…' ended without returning a value of type '…' (add 'return' on every path) | 3 | `codegen.py (function_instance)` | — |
| `—` | a key of type '…' is not in the map | 3 | `codegen.py (emit_missing_key_error)` | — |
| `—` | the extern function '…' returned NULL, and the type 'str' is never nil: declare its return as 'str?' | 3 | `codegen.py (call_extern)` | — |
| `—` | the variable '…' was used before a value was assigned to it | 3 | `codegen.py (_eval_expr)` | — |
| `—` | out of memory: could not allocate a str's memory (or its allocator is an arena that was reset) | 3 | `runtime_lib.py (str_buffer)` | — |
| `—` | out of memory: could not allocate a container's memory (or its allocator is an arena that was reset) | 3 | `runtime_lib.py (_out_of_memory)` | — |
| `—` | the recursion depth was exceeded: the program's stack filled up (does the function have a stopping case?) | 3 | `target_os.py` | — |
| `—` | fs: the file was used after it was closed | 3 | `stdlib/fs.meem` | — |
| `—` | math.format_int: the width must be between 0 and 100 | 3 | `stdlib/math.meem` | — |
| `—` | math.format_float: the number of places must be between 0 and 100 | 3 | `stdlib/math.meem` | — |
| `—` | math.log2: the logarithm needs a positive number | 3 | `stdlib/math.meem` | — |
| `—` | math.log10: the logarithm needs a positive number | 3 | `stdlib/math.meem` | — |
| `—` | math.log: the logarithm needs a positive number | 3 | `stdlib/math.meem` | — |
| `—` | math.acos: the value must be between -1 and 1 | 3 | `stdlib/math.meem` | — |
| `—` | math.asin: the value must be between -1 and 1 | 3 | `stdlib/math.meem` | — |
| `—` | math.round_to: the number of places must be between 0 and 15 | 3 | `stdlib/math.meem` | — |
| `—` | math.sqrt: a negative number has no square root | 3 | `stdlib/math.meem` | — |
| `—` | os.sleep: the duration in milliseconds cannot be negative | 3 | `stdlib/os.meem` | — |
| `—` | os.now: could not turn the time into the local date | 3 | `stdlib/os.meem` | — |
| `—` | os.exit: the exit code must be between 0 and 255 | 3 | `stdlib/os.meem` | — |
| `—` | random.randint: the lower bound is greater than the upper bound | 3 | `stdlib/random.meem` | — |

الرسائل: 526، ولها مثال من البرامج المرجعية: 0.
