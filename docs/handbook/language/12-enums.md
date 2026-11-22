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
enum Signal:
    red
    yellow
    green

func next(a Signal) Signal:
    match a:
        case Signal.red:
            return Signal.green
        case Signal.green:
            return Signal.yellow
        case Signal.yellow:
            return Signal.red

a = Signal.red
for step in range(0, 4):
    print(step, ": ", a, " (", i64(a), ")")
    a = next(a)
print(Signal(1) iferr Signal.red, " ", Signal(9) iferr Signal.red)
```

```الناتج
0: red (0)
1: green (2)
2: yellow (1)
3: red (0)
yellow red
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
{sbt: 8, one: 7, two: 6} 7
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
NotFound 404 2 khta_alkhadm
left = -1
wst = 0
right = 1
```


```ميم
enum color: u8
    red = 300
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0481] line 2:5 - the value of the member 'red' (300) is outside the range of 'u8' (0 to 255)
   2 |     red = 300
     |     ^~~
  hint: widen the enum (enum Name: i64) or make the value smaller.
```


**الاتحاد الموسوم** (منذ 0.15.0). إن أضفت حقولاً بعد اسم العضو `adw(name kind, ...)` صار التعداد «موسوماً»: كل عضو يحمل بيانات مختلفة. البناء `enum.adw(value, ...)` والفك `case enum.adw(rabt, ...):`. الوسم i64 دائماً (عرض التعداد الموسوم لا يُحدَّد). العضو بلا حقول يُكتب في `case` بلا أقواس. التعداد الموسوم لا يُشير إلى نفسه بالقيمة (استخدم `pointer[...]`).

```ميم
enum shape:
    circle(nq f64)
    rect(z f64, t f64)
    point_only

func area(sh shape) f64:
    match sh:
        case shape.circle(nq):
            return 3.14159 * nq * nq
        case shape.rect(z, t):
            return z * t
        case shape.point_only:
            return 0.0
    return 0.0

print(area(shape.circle(1.0)))
print(area(shape.rect(3.0, 4.0)))
print(area(shape.point_only))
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

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0263] line 5:1 - the name 'print' is reserved for a builtin
   5 | func print(n result) void:
     | ^
  hint: the call print(...) will always use the builtin; pick another name.
```

**القيود المعروفة.** لا ترتيب (`<`) بين الأعضاء بلا `impl Comparable`. و`==` بين قيمتين موسومتين تلزمها
`impl Equatable` في تعريف التعداد (منذ 0.17.0، [14-generics.md](14-generics.md))؛ **وبلا إعلانها خطأ ترجمة**
(`E0536` منذ 0.17.3) يذكر السمة — وكان يُقبل ويرجع `false` دائماً حتى 0.17.2. الأخطاء
ليست تعداداً: مجموعتها مفتوحة عامة ([13-errors.md](13-errors.md)).

**أخطاء محتملة.**

```ميم
enum Signal:
    red
    green
a = Signal.red
match a:
    case Signal.red:
        print("قف")
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0388] line 5:1 - the 'match' on the enum 'Signal' does not name: green
   5 | match a:
     | ^~~~~
  hint: name every member in a 'case', or add  case _:  for the rest.
```

