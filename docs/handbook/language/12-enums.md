# التعداد

**القاعدة (منذ 0.7.0).** `enum name:` في المستوى الأعلى، ثم عضو في كل سطر. الاسم نوع، والعضو `name.aladw`، ورقمه موضعه
من 0. القرار وتفصيله في [../../enums.md](../../enums.md).

| العملية | ما تفعله |
|---|---|
| `==` و`!=` | بين قيمتين من التعداد نفسه |
| `print(l)` و`str(l)` | اسم العضو |
| `i64(l)` | رقم العضو |
| `color(n)` | العضو برقمه: `!color`، وخارج الأعضاء `error.OutOfRange` |
| `match l:` | بلا `case _` يجب أن يُذكر كل عضو (خطأ ترجمة يسمّي الناقص)؛ ودالة كل فروع `match` المكتملة فيها `return` لا تُحذَّر |
| `for l in color:` | الأعضاء بترتيب تعريفها (منذ 0.8.0) |
| مفتاح قاموس | `map[color, i64]` و`{color.red: 1}` (منذ 0.8.0) |
| في وحدة مستوردة | `color` وحده إن لم يتكرر في وحدتين، و`module.color.red` دائماً؛ و`private enum` لا يُصدَّر (منذ 0.8.0) |

```ميم
enum ashara:
    red
    yellow
    green

func next(a ashara) ashara:
    match a:
        case ashara.red:
            return ashara.green
        case ashara.green:
            return ashara.yellow
        case ashara.yellow:
            return ashara.red

a = ashara.red
for step in range(0, 4):
    print(step, ": ", a, " (", i64(a), ")")
    a = next(a)
print(ashara(1) iferr ashara.red, " ", ashara(9) iferr ashara.red)
```

```الناتج
0: احمر (0)
1: اخضر (2)
2: اصفر (1)
3: احمر (0)
اصفر احمر
```

`for` على التعداد ومفتاح القاموس منه (منذ 0.8.0):

```ميم
enum day:
    sbt
    one
    two

hours map[day, i64] = {}
for i in day:
    hours[i] = 8 - i64(i)
print(hours, " ", hours[day.one])
```

```الناتج
{سبت: 8, احد: 7, اثنين: 6} 7
```



**قيم الأعضاء وعرض التعداد** (منذ 0.14.0). `enum name: u8` يحدد عرضه (نوع صحيح بحجمه؛ بلا عرض `i32`)، و`aladw = 5` قيمته (عدد صحيح حرفي، سالب أو سداسي)؛ والعضو بلا قيمة موضعه، أو السابق + 1 بعد عضو بقيمة (كـ C). التعداد يُخزَّن بقيمة عضوه: `i64(l)` القيمة، و`color(n)` بالقيمة، و`for` بترتيب التعريف، وهو حقل في `cstruct` (الملفات الثنائية وC).

```ميم
enum state: u16
    done = 200
    NotFound = 404
    khta_alkhadm = 500
enum dir: i8
    left = -1
    wst
    right
hh = state.NotFound
print(hh, " ", i64(hh), " ", size_of(state), " ", state(500) iferr state.done)
for a in dir:
    print(a, " = ", i64(a))
```

```الناتج
غير_موجود 404 2 خطأ_الخادم
يسار = -1
وسط = 0
يمين = 1
```


```ميم
enum color: u8
    red = 300
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0481] سطر 2:5 - قيمة العضو 'احمر' (300) خارج مدى 'طبيعي8' (من 0 إلى 255)
   2 |     احمر = 300
     |     ^~~~
  تلميح: وسّع عرض التعداد (تعداد الاسم: عدد64) أو صغّر القيمة.
```


**الاتحاد الموسوم** (منذ 0.15.0). إن أضفت حقولاً بعد اسم العضو `adw(name kind, ...)` صار التعداد «موسوماً»: كل عضو يحمل بيانات مختلفة. البناء `enum.adw(value, ...)` والفك `case enum.adw(rabt, ...):`. الوسم i64 دائماً (عرض التعداد الموسوم لا يُحدَّد). العضو بلا حقول يُكتب في `case` بلا أقواس. التعداد الموسوم لا يُشير إلى نفسه بالقيمة (استخدم `pointer[...]`).

```ميم
enum shape:
    circle(nq f64)
    rect(z f64, t f64)
    point_fqt

func area(sh shape) f64:
    match sh:
        case shape.circle(nq):
            return 3.14159 * nq * nq
        case shape.rect(z, t):
            return z * t
        case shape.point_fqt:
            return 0.0
    return 0.0

print(area(shape.circle(1.0)))
print(area(shape.rect(3.0, 4.0)))
print(area(shape.point_fqt))
```

```الناتج
3.14159
12.0
0.0
```

الربط `_` يتجاهل الحقل دون إعلان متغير:

```ميم
enum result:
    passed(value i64)
    fail(cause str, code i64)

func print(n result) void:
    match n:
        case result.passed(q):
            print("نجح:", q)
        case result.fail(_, code):
            print("فشل:", code)

print(result.passed(42))
print(result.fail("خطأ", 404))
```

```الناتج
نجح:42
فشل:404
```

**القيود المعروفة.** لا ترتيب (`<`) بين الأعضاء بلا `impl Comparable`. و`==` بين قيمتين موسومتين تلزمها
`impl Equatable` في تعريف التعداد (منذ 0.17.0، [14-generics.md](14-generics.md))؛ **وبلا إعلانها خطأ ترجمة**
(`E0536` منذ 0.17.3) يذكر السمة — وكان يُقبل ويرجع `false` دائماً حتى 0.17.2. الأخطاء
ليست تعداداً: مجموعتها مفتوحة عامة ([13-errors.md](13-errors.md)).

**أخطاء محتملة.**

```ميم
enum ashara:
    red
    green
a = ashara.red
match a:
    case ashara.red:
        print("قف")
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0388] سطر 5:1 - 'حالات' على التعداد 'اشارة' لا تذكر: اخضر
   5 | حالات ا:
     | ^~~~~
  تلميح: اذكر كل عضو في 'حاله'، أو أضف  حاله _:  لما بقي.
```

