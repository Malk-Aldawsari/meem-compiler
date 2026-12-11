# الدوال

**القاعدة.** `func name(param type, ...) kind_alirjaa:` ثم الجسم. نوع الإرجاع `void` لدالة لا ترجع قيمة. الدالة في
المستوى الأعلى وحده (لا دوال متداخلة)، وتُستدعى **بعد** تعريفها في الملف. كل مسار في دالة لها نوع إرجاع ينتهي بـ`return`،
وإلا **خطأ ترجمة** (`E0266`؛ كان تحذيراً حتى 0.17.0).

- **الدالة العامة الضمنية** (القاعدة رسمية منذ 0.11.0): معامل نوعه صنف حاوية بلا عناصر (`q list`، `d map`) يجعل
  الدالة تُنسخ لكل نوع وسيط تُستدعى به، ونوع ما ترجعه يُستنتج لكل نسخة. وهي اختصار للأنواع المعمَّمة التي صارت في اللغة منذ 0.15.0 (`داله
  ف[ن](ق قائمة[ن])`، [14-generics.md](14-generics.md))، لا طريقة ثانية. ولا تُؤخذ قيمة (مؤشر الدالة بأنواع ثابتة).
- المعاملات بالقيمة كما الإسناد: القائمة والقاموس مرجعيان، والهيكل والمصفوفة يُنسخان.
- آخر معامل من النوع `allocator` يجوز تركه: يُمرَّر الافتراضي ([08-memory.md](08-memory.md)).
- العودية مسموحة؛ امتلاء المكدس خطأ تشغيل لا انهيار.
- **مؤشر الدالة** (منذ 0.7.0): النوع `func(i64) i64`، والقيمة اسم دالة معرَّفة بلا أقواس، ويُستدعى باسم متغير أو معامل، أو بتعبير (منذ 0.8.0): `q[0](x)`، `z.f(x)`، `pick(1)(9)`.
- `danger func` دالة جسمها منطقة خطرة ([09-low-level.md](09-low-level.md)).

```ميم
func akbr_item(q list) i64:
    max = q[0]
    for z in q:
        if z > max:
            max = z
    return max

func double(x i64) i64:
    return x * 2

func apply(f func(i64) i64, x i64) i64:
    return f(x)

func factorial(n i64) i64:
    if n <= 1:
        return 1
    return n * factorial(n - 1)

print(akbr_item([3, 9, 2]), " ", apply(double, 21), " ", factorial(10))
```

```الناتج
9 42 3628800
```

واستدعاء التعبير (منذ 0.8.0): عنصر قائمة من الدوال، وحقل من نوع `func`، ونتيجة دالة ترجع دالة:

```ميم
func twice(x i64) i64:
    return x * 2

func square(x i64) i64:
    return x * x

struct op:
    name str
    f func(i64) i64

func pick(i i64) func(i64) i64:
    if i == 0:
        return twice
    return square

q list[func(i64) i64] = [twice, square]
z = op("square", square)
print(q[0](5), " ", z.f(7), " ", pick(1)(9))
```

```الناتج
10 49 81
```



**مؤشر دالة قد تفشل** (منذ 0.14.0، وبصيغة 0.19.0): `func(i64) (i64, error?)` نوعاً لمتغير أو حقل أو معامل أو قيمة قاموس، والاستدعاء عبره يُفكَّك ويُفحص كأي نداء (`value, err = f(5)`). المطابقة في الفشل تامة (دالة `i64` لا تُسند إلى `func(i64) (i64, error?)`)، والدالة الخارجية لا تُؤخذ قيمة.

```ميم
errors:
    negative
func double_positive(x i64) (i64, error?):
    if x < 0:
        return error.negative with x
    return x * 2, nil
handlers map[str, func(i64) (i64, error?)] = {"double": double_positive}
f = handlers["double"]
value, err = f(5)
if err != nil:
    value = -1
value2, err = f(-3)
if err != nil:
    value2 = -1
print(value, " ", value2)
free(handlers)
```

```الناتج
10 -1
```


**القيود المعروفة.** لا قيم افتراضية للمعاملات (إلا المخصص الأخير)، ولا وسائط مسمّاة (إلا لإنشاء الهياكل). لا إغلاقات.
ومؤشر الدالة المعمَّم (نوع معامله من نوع آخر) بعد 1.0.

**أخطاء محتملة.**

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

