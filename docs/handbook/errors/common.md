# الأخطاء الشائعة: السبب والإصلاح

لكل خطأ مثال يسببه (الناتج كما يطبعه المجمّع، برمز خروجه) ومثال يصلحه؛ كلاهما يُشغَّل في `tests/test_docs.py`.
الفهرس الكامل لكل رسالة في [catalog.md](catalog.md). رمز 2: خطأ ترجمة لم يُنفَّذ معه شيء؛ رمز 3: خطأ تشغيل،
ويبقى ما طُبع قبله.

## نص مع عدد بـ`+`

**يسببه:**

```ميم
print("age " + 30)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0226] line 1:14 - cannot add 'str' and 'i64' with '+': the two types differ and there is no automatic conversion
   1 | print("age " + 30)
     |              ^
  hint: convert the value explicitly so both sides are strings: "the number " + str(5)   or separate the values with a comma inside print: print("the number ", 5)
```


**يصلحه:**

```ميم
print("age " + str(30))
print("age ", 30)
```

```الناتج
age 30
age 30
```


## نسيان `:` بعد الشرط

**يسببه:**

```ميم
x = 3
if x > 2
    print(x)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[syntax error E0019] line 2:9 - the line ended abruptly: expected ':'
   2 | if x > 2
     |         ^
  hint: did you forget the ':' at the end of the condition line?
```


**يصلحه:**

```ميم
x = 3
if x > 2:
    print(x)
```

```الناتج
3
```


## مسافة بادئة لا تطابق

**يسببه:**

```ميم
if true:
    print(1)
  print(2)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[lexical error E0006] line 3:1 - the indentation (2) does not match any earlier level
   3 |   print(2)
     | ^~
  hint: to come back to an earlier block use exactly the same number of spaces it has (the levels open now: 4 or 0).
```


**يصلحه:**

```ميم
if true:
    print(1)
    print(2)
```

```الناتج
1
2
```


## متغير غير معرَّف (أو خطأ إملائي)

**يسببه:**

```ميم
counter = 1
print(count_)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0138] line 2:7 - the variable 'count_' is not defined in this scope
   2 | print(count_)
     |       ^~~~~~
  hint: did you mean 'counter'?
```


**يصلحه:**

```ميم
counter = 1
print(counter)
```

```الناتج
1
```


## تغيير نوع المتغير

**يسببه:**

```ميم
x = 1
x = "one"
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0408] line 2:1 - cannot assign a value of type 'str' to the variable 'x' of type 'i64'
   2 | x = "one"
     | ^
  hint: strings are not turned into numbers on their own.
```


**يصلحه:**

```ميم
x = 1
describe = "one"
print(x, " ", describe)
```

```الناتج
1 one
```


## استدعاء دالة قبل تعريفها

**يسببه:**

```ميم
print(twice(2))
func twice(x i64) i64:
    return x * 2
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0125] line 1:7 - the function or struct 'twice' is not defined
   1 | print(twice(2))
     |       ^~~~~
  hint: did you mean 'slice'?
```


**يصلحه:**

```ميم
func twice(x i64) i64:
    return x * 2
print(twice(2))
```

```الناتج
4
```


## فهرس خارج القائمة

**يسببه:**

```ميم
q = [1, 2, 3]
print(q[3])
```

```خطأ
رمز الخروج: 3
--- stdout ---
--- stderr ---
[runtime error E0321] line 2:8 - the index 3 is out of bounds (the size is 3)
  print(q[3])
```


**يصلحه:**

```ميم
q = [1, 2, 3]
print(q[len(q) - 1])
```

```الناتج
3
```


## مفتاح غائب من القاموس

**يسببه:**

```ميم
z = {"Sarah": 30}
print(z["Alice"])
```

```خطأ
رمز الخروج: 3
--- stdout ---
--- stderr ---
[runtime error E0337] line 2:8 - the key 'Alice' is not in the map
  print(z["Alice"])
```


**يصلحه:**

```ميم
z = {"Sarah": 30}
if contains(z, "Alice"):
    print(z["Alice"])
else:
    print("no age for Alice")
```

```الناتج
no age for Alice
```


## القسمة على صفر

**يسببه:**

```ميم
b = 0
print(10 / b)
```

```خطأ
رمز الخروج: 3
--- stdout ---
--- stderr ---
[runtime error E0403] line 2:10 - division by zero
  print(10 / b)
```


**يصلحه:**

```ميم
b = 0
if b != 0:
    print(10 / b)
else:
    print("no division by zero")
```

```الناتج
no division by zero
```


## كسر في متغير عدد صحيح

**يسببه:**

```ميم
x i64 = 2.5
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0463] line 1:9 - the fraction literal 2.5 where an integer 'i64' is expected
   1 | x i64 = 2.5
     |         ^
  hint: write an integer, or convert with a rounding: math.round(...)
```


**يصلحه:**

```ميم
import math
x i64 = math.trunc(2.5)
k f64 = 2.5
print(x, " ", k)
```

```الناتج
2 2.5
```


## تحويل نص إلى عدد بلا معالجة الفشل

`parse(str, i64)` ترجع قيمة وخطأً: النص قد لا يكون عدداً، فيُفحص الخطأ في موضعه.

**يسببه:**

```ميم
print(parse("three", i64) + 1)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0399] line 1:7 - 'parse(...)' returns a value and an error: take them both
   1 | print(parse("three", i64) + 1)
     |       ^~~~~
  hint: write  value, err = parse(...)  and then  if err != nil:  (or  match err), or drop the error on purpose with  value, _ = parse(...)
```


**يصلحه:**

```ميم
value, err = parse("three", i64)
if err != nil:
    value = 0
print(value + 1)
n, e = parse("3", i64)
if e != nil:
    print("not a number: ", e)
    n = 0
print(n)
```

```الناتج
1
3
```


## نتيجة دالة قد تفشل مهملة

**يسببه:**

```ميم
import fs
fs.write_file("out.txt", "line\n")
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0397] example.me:2:4 - the result of 'fs.write_file(...)' may be an error and is dropped
   2 | fs.write_file("out.txt", "line\n")
     |    ^~~~~~~~~~~~~
  hint: write  err = fs.write_file(...)  and then  if err != nil:  (or  match err), or drop the error on purpose with  _ = fs.write_file(...)
```


**يصلحه:**

```ميم
import fs
e = fs.write_file("out.txt", "line\n")
if e != nil:
    print("could not write: ", e)
err = fs.append_file("out.txt", "a second line\n")
if err != nil:
    return err
value, err = fs.read_file("out.txt")
if err != nil:
    panic("unhandled error: " + error_name(err))
print(value)
```

```الناتج
line
a second line

```


## `try` في دالة لا ترجع خطأ

**يسببه:**

```ميم
func aqra_count(n str) i64:
    value, err = parse(n, i64)
    if err != nil:
        return err
    return value, nil
print(aqra_count("5"))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0246] line 4:16 - the returned value's type 'error' does not match the declared return type 'i64' of the function 'aqra_count'
   4 |         return err
     |                ^
```


**يصلحه:**

```ميم
func aqra_count(n str) (i64, error?):
    value, err = parse(n, i64)
    if err != nil:
        return err
    return value, nil
value, err = aqra_count("5")
if err != nil:
    value = -1
value2, err = aqra_count("s")
if err != nil:
    value2 = -1
print(value, " ", value2)
```

```الناتج
5 -1
```


## دالة لا ترجع في كل مسار

**يسببه:**

```ميم
func sign_text(x i64) str:
    if x > 0:
        return "positive"
print(sign_text(-1))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0266] line 1:1 - the function 'sign_text' may end without returning a value
   1 | func sign_text(x i64) str:
     | ^~~~~~~~~
  hint: add 'return value' at the end of the function and on every path through the conditions.
```


**يصلحه:**

```ميم
func sign_text(x i64) str:
    if x > 0:
        return "positive"
    return "not positive"
print(sign_text(-1))
```

```الناتج
not positive
```


## مقارنة القوائم مباشرة

**يسببه:**

```ميم
print([1, 2] == [1, 2])
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0147] line 1:14 - comparing lists, arrays, maps and structs directly is not supported
   1 | print([1, 2] == [1, 2])
     |              ^~
  hint: compare the items one by one (like a[0] == b[0]), or declare 'impl Equatable' in the struct's definition so '==' is derived.
```


**يصلحه:**

```ميم
a = [1, 2]
b = [1, 2]
mtsawytan = len(a) == len(b)
for f in range(0, len(a)):
    if a[f] != b[f]:
        mtsawytan = false
print(mtsawytan)
```

```الناتج
true
```


## تحرير مرتين

**يسببه:**

```ميم
m = new(1)
free(m)
free(m)
```

```خطأ
رمز الخروج: 3
--- stdout ---
--- stderr ---
[runtime error E0349] line 3:1 - freeing a pointer whose value is nil (was it freed before?)
  free(m)
```


**يصلحه:**

```ميم
m = new(1)
free(m)
print(m == nil)
```

```الناتج
true
```


## عملية خطرة خارج `danger`

**يسببه:**

```ميم
m = alloc_raw(i64, 2)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0414] line 1:5 - 'alloc_raw' is only written inside a 'danger' region
   1 | m = alloc_raw(i64, 2)
     |     ^~~~~~~~~
  hint: put it in a  danger:  block, or in a function defined with  danger func ...
```


**يصلحه:**

```ميم
sh = alloc(i64, 2)
sh[1] = 5
print(sh)
free(sh)
```

```الناتج
[0, 5]
```

