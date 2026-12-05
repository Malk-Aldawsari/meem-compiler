# معالجة الأخطاء

**القاعدة (منذ 0.7.0).** دالة قد تفشل تكتب `!` قبل نوع إرجاعها (`!i64`، `!str`، `!void`)، وترجع `return error.name` عند الفشل.
القيمة `!n` لا تُستعمل كأنها `n`: تُعالَج في موضعها، وإلا فخطأ ترجمة يقول ما يُكتب. القرار كاملاً في
[../../errors-design.md](../../errors-design.md)، والترحيل في [../migration/errors.md](../migration/errors.md).

| الصيغة | ما تفعله |
|---|---|
| `try expression` | الناتج الناجح؛ وعند الفشل تخرج الدالة الحالية بالخطأ نفسه (وتُنفَّذ خاتماتها). في المستوى الأعلى: «خطأ لم يُعالَج» برمز 3 |
| `expression iferr value` | الناتج، أو القيمة عند الفشل (تُقيَّم عند الفشل وحده) |
| `expression iferr e:` ثم كتلة | الخطأ في `e`؛ وآخر سطر في كل مسار هو قيمة البديل، أو `return`/`stop`/`skip` |
| `match e:` و`case error.name:` | معالجة كل خطأ بطريقته؛ و`case _` لما بقي |
| `closure f() iferr e:` ثم كتلة، و`closure f() iferr _` | تنظيف قد يفشل (منذ 0.11.0): الكتلة تعالج فشله ولا يُخرج منها (`E0454`)، و`_` تهمله صراحةً |
| `closure try f()` | في دالة `!m` (منذ 0.11.0): فشل التنظيف عند الخروج الناجح خطأ الدالة، وتُنفَّذ الخاتمات المعلنة قبله كمسار فشل؛ وفي خروج بخطأ يبقى الخطأ الأول |
| `f() iferr _` | جملة وحدها: الفشل يُهمَل صراحةً (`E0455` حيث يُنتظر بديل) |
| `err_closure sentence` | كـ`closure`، ولا تُنفَّذ إلا إن خرجت الدالة بخطأ؛ في مكدس واحد معها بعكس ترتيب الإعلان |
| `errors:` ثم أسماء | أخطاء البرنامج، فوق المجموعة القياسية (`NotFound` `PermissionDenied` `AlreadyExists` `NotAFile` `NotADirectory` `NotText` `TooLarge` `InvalidFormat` `OutOfRange` `OutOfMemory` `SystemFailure`) |
| `return error.name from e with values...` | خطأ بسياق (منذ 0.11.0): `from` تحفظ الخطأ السابق، و`with` رسالة من قيم مفردة كوسائط `print` |
| `print(e)` و`str(e[, m])` | الخطأ كله (منذ 0.11.0): `name: the message (system number n: its description) ← the cause ...`؛ وبلا سياق الاسم وحده |
| `error_name(e)`، `message(e[, m])`، `cause(e)`، `errno(e)` | الاسم وحده، ونسخة الرسالة، والخطأ السابق (`error?`)، و`errno` أو 0 |

```ميم
errors:
    balance_not_kaf

func pop(balance i64, amount i64) (i64, error?):
    if amount > balance:
        return error.balance_not_kaf
    return balance - amount, nil

func shban(balance i64, amount i64) (i64, error?):
    err_closure print("أُلغيت العملية")
    after_first, err = pop(balance, amount)
    if err != nil:
        return err
    value, err = pop(after_first, amount)
    if err != nil:
        return err
    return value, nil

value, err = shban(100, 30)
if err != nil:
    value = -1
print(value)
rest, e = shban(50, 30)
if e != nil:
    match e:
        case error.balance_not_kaf:
            print("الرصيد لا يكفي")
            0
        case _:
            print("خطأ آخر: ", e)
            -1
print(rest)
n, err = parse("٤٢", i64)
if err != nil:
    n = 0
value, err = parse("س", i64)
if err != nil:
    value = -1
print(n + 1, " ", value)
```

```الناتج
40
أُلغيت العملية
الرصيد لا يكفي
0
43 -1
```


**تبقى أخطاء تشغيل** (أخطاء برمجة، رمز 3، لا تُعالَج): الفهرس خارج الحدود، والقسمة على صفر، والتجاوز، والمفتاح الغائب، وامتلاء
المكدس، و`i64(f64)` خارج المدى، وما يكشفه الكاشف، ونفاد الذاكرة إلا في `try_alloc`. **وخطأ التشغيل لا ينفّذ `closure`
ولا `err_closure`** (كـ`panic` في Zig): البرنامج ينتهي فوراً، فالملف المؤقت الذي كانت `closure` ستحذفه يبقى على القرص
([../../memory-safety.md](../../memory-safety.md)، القسم 5). التنظيف الذي يجب أن يقع يلزمه خطأ متوقع (`!n`) لا خطأ برمجة.

**سياق الخطأ** (منذ 0.11.0). أخطاء `fs` تحمل المسار ورقم النظام، و`parse()` النص الفاسد (مقصوصاً إلى 60
بايتاً)، و`try_alloc` العدد. والسياق في مخزن ثابت من 64 خطأً لا يُحرَّر ولا يحجز: خطأ خُزّن بعد 64 خطأً أحدث يبقى اسمه
سليماً وسياقه «لم يعد متاحاً»؛ ومن أراده دائماً نسخ `message(e, m)` في وقتها. والرسالة 256 بايتاً تُقطع على حدّ حرف.

```ميم
import fs
errors:
    SettingsUnavailable

func hml() (str, error?):
    _, e = return fs.read_file("/لا/يوجد/اعداد.txt")
    if e != nil:
        return error.SettingsUnavailable from e with "تعذّر التحميل"

n, e = hml()
if e != nil:
    print(e)
    value, err = cause(e)
    if err != nil:
        value = e
    print(error_name(e), " | ", errno(value))
    ""
value, err = parse("ثلاثة", i64)
if err != nil:
    value = 0
print(value)
```

```الناتج
SettingsUnavailable: تعذّر التحميل ← NotFound: /لا/يوجد/اعداد.txt (system number 2: no file or directory by this name)
SettingsUnavailable | 2
0
```

**مجموعات الأخطاء** (منذ 0.11.0). المترجم يستنتج لكل دالة الأخطاء التي قد ترجعها (من `return error.name`، و`try`، و«خ» من
`iferr e:` مضيَّقاً بفرع `match`)، و`match` على «خ» تُفحص بها:
- **المجموعة معروفة:** كل اسم فيها يُذكر أو `case _` (`E0449`)؛ واسم لا تُرجعه خطأ (`E0451`)؛ و`case _` بعد كل الأسماء تنبيه خلف `--warn-unproven` (`E0452`، منذ 0.17.0)
  (`E0452`). ولا تلزم `case _` حين تُذكر كلها، ولو في كتلة يُنتظر منها قيمة.
- **المجموعة مفتوحة** (خطأ من معامل أو حقل أو مؤشر دالة): `case _` تلزم (`E0450`).
- **مكتوبة في التوقيع** (اختيارية): `func f(...) !{NotFound, PermissionDenied} str:`، وما يُستنتج خارجها خطأ (`E0453`). وهي ما يراه
  المستدعي.

```ميم
errors:
    BadNumbers

func parse_number(n str) (i64, error?):
    if n == "":
        return error.BadNumbers
    value, err = parse(n, i64)
    if err != nil:
        return err
    return value, nil

k, e = parse_number("س")
if e != nil:
    match e:
        case error.BadNumbers:
            0
        case error.InvalidFormat or error.OutOfRange:
            -1
print(k)
```

```الناتج
-1
```

**خطأ لم يُعالَج** (منذ 0.11.0). رسالة `E0353` بالخطأ كله، ثم «نشأ في» بموضع أول `return` أرجعه (في كل الأوضاع)، ثم «ثم» لكل
`try` مرّره ولكل `return e` أعاده (وضع التطوير: التشغيل المباشر، و`build --debug`)؛ 16 موضعاً و«و ن غيرها» بعدها:

```
[خطأ تشغيل E0353] سطر 13:1 - خطأ لم يُعالَج: اعداد_فاسد: النص فارغ
  نشأ في: سطر 7 (ج)
  ثم:     سطر 10 (ب)
  ثم:     سطر 12 (ا)
  ثم:     سطر 13
  جرّب ا("")
```

**القيود المعروفة.** `!n` لا تُخزَّن في متغير ولا تُمرَّر (ولن تُخزَّن: قرار المالك)؛ ومؤشر دالة ترجع `!n` غير مدعوم؛
والمجموعة لا تظهر في تواقيع `--list-module` بعد.

**أخطاء محتملة.**

```ميم
func half(n str) (i64, error?):
    value, err = parse(n, i64) / 2
    if err != nil:
        return err
    return value, nil
x = half("8")
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0399] line 3:5 - 'half(...)' is of type '!i64' (it may fail) and is not used as if it were 'i64'
   3 | x = half("8")
     |     ^~~~
  hint: handle the error where it is: try half(...) (which passes the error to the function's caller), or half(...) iferr fallback, or half(...) iferr e: then a block that handles "e"
```


```ميم
func f() (i64, error?):
    return 1, nil
k, e = f()
if e != nil:
    print("فشل")
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0204] line 3:9 - an 'iferr' block is expected to give a value of type 'i64'
   3 | k = f() iferr e:
     |         ^~~~~
  hint: make the last line of every path in the block the fallback value (or return or stop or skip). For example:  n = parse(some_text, i64) iferr e: print("not a number") 0
```

