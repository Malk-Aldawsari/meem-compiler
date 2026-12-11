# الأنواع

**القاعدة.** لكل قيمة نوع يُعرف عند الترجمة. نوع المتغير يثبت من أول إسناد، أو يُكتب بعد اسمه: `x i64 = 3`. والأعداد
بأحجامها (منذ 0.12.0، [../../design-numerics.md](../../design-numerics.md)): **التوسيع الآمن ضمني** (`i32` إلى `i64`،
`byte` إلى `i32`، `f32` إلى `f64`)، و**التضييق صريح باسم النوع ويُفحص مداه** (`i8(n)`)، و**الخلط بين نوعين لا
يسعهما نوع واحد خطأ ترجمة** (صحيح وكسر: `f64(x) / 2`). والحرفية تأخذ النوع المطلوب وتُفحص سعته عند الترجمة
([../../semantics.md](../../semantics.md)).

| النوع | القيمة | ملاحظات |
|---|---|---|
| `i64` (و`i8` `i16` `i32`) | صحيح بإشارة بحجمه | نوع الحرفية الصحيحة والأطوال والفهارس؛ التجاوز بعرض النوع خطأ تشغيل (يلتف في `--fast`، وبـ `wrapping_add` وأخواتها) |
| `u8` .. `u64`، و`byte` (= `u8`) | صحيح بلا إشارة | `-` عليه خطأ ترجمة |
| `f64` (و`f32`) | عشري IEEE-754 بحجمه | نوع الحرفية الكسرية (`2.5`، `1e10`)؛ `1 / 2` صحيحة، `1 / 2.0` كسرية؛ والكسر إلى صحيح بتقريب مسمّى: `math.trunc/floor/ceil/round` |
| `str` | بايتات UTF-8 لا تتغير | الطول والفهرسة بنقاط الترميز؛ `+` بين نصين فقط؛ لا يكون `nil` (منذ 0.11.0) |
| `char` | نقطة ترميز واحدة | `'م'`، وعنصر نص `n[0]` |
| `bool` | `true` أو `false` | |
| `nil` | غياب القيمة | يُسند إلى النوع الاختياري `n?` وإلى `pointer[...]` و`raw_pointer` و`c_str` وحدها |
| `n?` | `n` أو `nil` (منذ 0.11.0) | `i64?`، `str?`، `list[str]?`... يُفحص قبل استعماله `n`: أدناه |
| `list[n]` | عناصر من نوع واحد، تكبر | **مرجعية**: `b = q` اسمان للقائمة نفسها |
| `map[m, q]` | مفاتيح `str` أو عدد صحيح بحجمه أو `char` أو `bool` | مرجعي؛ المرور بترتيب الإدراج |
| `array[n, length]` | حجم ثابت | **بالقيمة**: تُنسخ عند الإسناد |
| هيكل | حقول مسمّاة ([06-structs.md](06-structs.md)) | بالقيمة |
| `pointer[n]` و`raw_pointer` و`slice[n]` | الطبقة المنخفضة ([09-low-level.md](09-low-level.md)) | |
| `allocator` | مخصص ذاكرة ([08-memory.md](08-memory.md)) | |
| `func(types) type` | مؤشر دالة ([05-functions.md](05-functions.md)) | منذ 0.7.0 |

الاسمان `count` و`float` **أُزيلا** (منذ 0.12.0، `E0456`): يُكتب الحجم (`i64`، `f64` في الغالب). والأحجام كلها أنواع قيم
كاملة: متغير، ومعامل، وإرجاع، وحقل، وعنصر قائمة وقاموس ومصفوفة، ومفتاح قاموس (الصحيحة). وقراءة نص عدداً بـ
`value, err = parse(n, i64)` ثم فحص `err`.

```ميم
x i64 = 7
k = f64(x) / 2       // صحيح وكسر لا يُخلطان بلا تحويل (منذ 0.12.0)
names list[str] = []
append(names, "meem")
b = names
append(b, "noon")
m array[i64, 2] = [1, 2]
n = m
n[0] = 9
print(k, " ", names, " ", m, " ", n)
```

```الناتج
3.5 [meem, noon] [1, 2] [9, 2]
```


**النوع الاختياري** (منذ 0.11.0). `n?` قيمة من `n` أو `nil`، ولا تُستعمل كأنها `n` قبل فحصها:
- `if x != nil:` داخل الكتلة `x` من النوع `n`؛ و`if x == nil:` ثم `return`/`stop`/`skip`/`panic` بعدها كذلك؛
  و`while x != nil:` داخل الحلقة. التضييق لمتغير أو معامل، ويلغيه إسناد قيمة قد تكون لاشيء.
- البديل يُكتب صريحاً: `if x == nil:` ثم `x = fallback` (و`x iferr fallback` أُزيلت في 0.19.0).
- `print(x)` تطبع القيمة أو `nil`. وحقل `n?` في هيكل بلا قيمة يبدأ `nil`.
- **`==` بين قيمتين اختياريتين خطأ ترجمة** (`E0537` منذ 0.17.3): ضيّق النوع أولاً (`if x != nil:`)، أو
  أعطِ كل واحدة قيمتها قبل المقارنة. والمقارنة بـ`nil` نفسها مدعومة.
- ما يرجع غياباً في المكتبة: `find` (`i64?`)، و`read_line()` (`str?`: لاشيء عند نهاية الإدخال)، و`os.env` و`from_c_str` (`str?`).
- الهيكل والصف يكونان اختياريين منذ 0.14.0 (`point?`)؛ والمصفوفة والشريحة لا. والمؤشرات تقبل `nil` بلا `?` (كمؤشرات C).

```ميم
func first_even(q list[i64]) i64?:
    for n in q:
        if n % 2 == 0:
            return n
    return nil
x = first_even([1, 6, 3])
if x != nil:
    print(x * 10)
none_here = first_even([1])
if none_here == nil:
    none_here = -1
print(first_even([1]), " ", none_here, " ", find("meem", "y"))
```

```الناتج
60
nil -1 nil
```

**الهيكل الاختياري** (منذ 0.14.0): دالة ترجع هيكلاً أو لاشيء، والفحص كبقية `n?`.

```ميم
struct point:
    x i64
    y i64
func first_positive(q list[point]) point?:
    for n in q:
        if n.x > 0:
            return n
    return nil
points list[point] = [point(-1, 2), point(3, 4)]
m = first_positive(points)
if m != nil:
    print(m.y)
print(first_positive([point(-5, 0)]))
free(points)
```

```الناتج
4
nil
```


**الصف والإرجاع المتعدد** (منذ 0.14.0، [../../design-types-survey.md](../../design-types-survey.md) القسم 3). الصف هيكل بلا اسم بأسماء حقوله وأنواعها: `(outside i64, rest i64)`، حقلان فأكثر. يُكتب نوعاً حيث يُكتب نوع (إرجاع، ومتغير `zz (x i64, y i64) = (3, 4)`، ومعامل، وعنصر قائمة وقاموس)، وقيمته `(a, b)` تأخذ نوعها من موضعها. ويُفكّ `e, b = f()` (و`_` لحقل لا تريده)، وفي `for (x, y) in ...`، ويُقرأ حقله `n.outside`، ويُطبع `(outside: 3, rest: 1)`. صفّان بالأسماء والأنواع نفسها بالترتيب نفسه نوع واحد. ومع الخطأ (0.19.0): `func f() (a i64, b i64, error?)` و`e, b, err = f()` ثم فحص `err`.

```ميم
func section(a i64, b i64) (outside i64, rest i64):
    return (a / b, a % b)
e, b = section(17, 5)
n = section(9, 4)
print(e, " ", b, " ", n, " ", n.outside)
places list[(x f64, y f64)] = [(1.0, 2.0), (3.5, 0.5)]
for (x, y) in places:
    print(x + y)
free(places)
```

```الناتج
3 2 (outside: 2, rest: 1) 2
3.0
4.0
```


**النوع الجديد القوي نمطاً** (بلا ميزة جديدة): هيكل بحقل واحد يجعل المتر والثانية نوعين لا يختلطان، والشيفرة المولَّدة له هي شيفرة `f64` نفسها ([../../design-types-survey.md](../../design-types-survey.md)، التجربة 7).

```ميم
struct Metre:
    q f64
struct Second:
    q f64
func speed(m Metre, duration Second) f64:
    return m.q / duration.q
print(speed(Metre(100.0), Second(8.0)))
```

```الناتج
12.5
```


```ميم
struct Metre:
    q f64
struct Second:
    q f64
func speed(m Metre, duration Second) f64:
    return m.q / duration.q
print(speed(Second(8.0), Metre(100.0)))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0179] line 7:13 - the argument for the parameter 'm' in the function 'speed' must be of type 'struct Metre' but 'struct Second' was passed
   7 | print(speed(Second(8.0), Metre(100.0)))
     |             ^
  hint: 'Metre' and 'Second' are two different structs even when their fields match: a struct's type is its name, not the shape of its fields. Build the value with Metre(...).
```


**النص أيّ لغة** (0.19.1). ميم لغة عامة الأغراض: كلماتها المفتاحية ومكتبتها إنجليزية، وما بين
علامتي التنصيص **UTF-8 كامل** — عربية أو صينية أو رموز تعبيرية — و`len` تعدّ الأحرف لا البايتات:

```ميم
greeting = "Hello"
arabic = "مرحبا بالعالم"
chinese = "你好世界"
emoji = "🌍🚀"
print(greeting, " | ", arabic, " | ", chinese, " | ", emoji)
print(len(arabic), " ", byte_len(arabic), " ", len(chinese), " ", byte_len(chinese))
mixed = greeting + " / " + arabic
print(mixed, " ", len(mixed))
free(mixed)
```

```الناتج
Hello | مرحبا بالعالم | 你好世界 | 🌍🚀
13 25 4 12
Hello / مرحبا بالعالم 21
```

**النص بالبايت** (منذ 0.14.0): `len` و`sub` و`find` و`n[f]` بالحرف للنص قيمةً؛ و`byte_len` و`byte_at` و`byte_slice` (عرض، والحدّ على حدّ حرف UTF-8) و`find_byte` بالبايت للنص بيانات، و`bytes` و`str_from_bytes` بين النص و`slice[byte]`. والأعداد تُكتب سداسيةً `0xFF` وثنائيةً `0b1010` أيضاً.

```ميم
n = "meem: 3"
print(len(n), " ", byte_len(n), " ", byte_at(n, 0), " ", find_byte(n, ":"), " [", byte_slice(n, 0, 6), "]")
sh = bytes(n)
value, err = str_from_bytes(sh)
if err != nil:
    value = "?"
print(len(sh), " ", value)
free(sh)
print(0xFF, " ", 0b1010, " ", 0x10 | 0b1)
```

```الناتج
7 7 109 4 [meem: ]
7 meem: 3
255 10 17
```


**الأنواع المعمَّمة** (منذ 0.15.0 للدوال، و0.16.0 للهياكل والتعدادات) والسمات (منذ 0.17.0) في
[14-generics.md](14-generics.md): `struct pair[a, b]:` و`enum result[n]:` و`func max[n](...)` و`trait` و`impl`.
و**الاتحاد الموسوم** (التعداد بحمولة، منذ 0.15.0) والتعداد (أعضاء بلا قيم) في [12-enums.md](12-enums.md).

**القيود المعروفة.** المعامل من صنف حاوية بلا نوع عناصر (`q list`) يبقى اختصاراً للمعمَّم لا طريقة ثانية
([05-functions.md](05-functions.md)).
مقارنة عدد بكسر فوق 2^53 تقريبية. وفهرسة النص بالحرف (`n[f]`) كلفتها خطية في طوله: النص UTF-8، والوصول إلى الحرف رقم ف
يعدّ من أوله؛ للمرور على النص كله `for hh in n` ([../../strings-and-print.md](../../strings-and-print.md)).

**أخطاء محتملة.**

```ميم
x = 1
x = "text"
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0408] line 2:1 - cannot assign a value of type 'str' to the variable 'x' of type 'i64'
   2 | x = "text"
     | ^
  hint: strings are not turned into numbers on their own.
```

