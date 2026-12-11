# معالجة الأخطاء

## الفكرة في سطر واحد

**الخطأ قيمةٌ ترجعها الدالة، وأنت تفحصها.** لا شيء يُرمى ولا شيء يُلتقط من بعيد.

الدالة التي قد تفشل ترجع شيئين: النتيجة، والخطأ. وفي موضع النداء تأخذهما معاً:

```ميم
value, err = parse("42", i64)
if err != nil:
    print("not a number")
    value = 0
print(value)
```

```الناتج
42
```

و`err` قيمة نوعها `error?`: إمّا خطأ، وإمّا `nil` أي «نجحت». وهذا كل شيء.

## كيف تكتب دالة قد تفشل

ضع `error?` آخر نوع الإرجاع:

| التوقيع | معناه |
|---|---|
| `func f() (i64, error?):` | ترجع عدداً، وقد تفشل |
| `func g() error?:` | لا ترجع قيمة، وقد تفشل |
| `func h() i64:` | لا تفشل أبداً |

وفي جسمها: `return error.name` عند الفشل، و`return value, nil` عند النجاح.

```ميم
errors:
    InsufficientBalance

func withdraw(balance i64, amount i64) (i64, error?):
    if amount > balance:
        return error.InsufficientBalance
    return balance - amount, nil

rest, err = withdraw(100, 30)
if err != nil:
    print("did not succeed")
    rest = -1
print(rest)
```

```الناتج
70
```

و`errors:` في أعلى الملف تُعلن أخطاء برنامجك. وفوقها مجموعة قياسية جاهزة: `NotFound`
و`PermissionDenied` و`AlreadyExists` و`NotAFile` و`NotADirectory` و`NotText` و`TooLarge`
و`InvalidFormat` و`OutOfRange` و`OutOfMemory` و`SystemFailure`.

## ثلاث طرائق للتعامل مع الخطأ، لا رابعة

**١ — افحصه هنا:**

```ميم
value, err = parse("s", i64)
if err != nil:
    value = -1
print(value)
```

```الناتج
-1
```

**٢ — مرّره إلى من ناداك** (`return err` في دالة ترجع `error?` هي كذلك):

```ميم
func double_it(text str) (i64, error?):
    value, err = parse(text, i64)
    if err != nil:
        return err
    return value * 2, nil

n, err = double_it("21")
if err != nil:
    n = 0
print(n)
```

```الناتج
42
```

**٣ — أهمِله صراحةً بـ`_`:**

```ميم
value, _ = parse("s", i64)
print(value)
```

```الناتج
0
```

## القاعدة التي يحرسها المترجم

**خطأٌ لا يُفحص ولا يُهمَل بـ`_` خطأُ ترجمة، لا تنبيه.** جرّب أن تنساه:

```ميم
func store(n i64) error?:
    if n < 0:
        return error.OutOfRange
    return nil

err = store(5)
print("done")
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0540] line 6:1 - the error in 'err' is never checked
   6 | err = store(5)
     | ^~~
  hint: write  if err != nil:  (or match err), or pass it on with  return err, or ignore it on purpose with  _  in place of the name
```

وكذلك إن ناديتها في سطر وحدها (`store(5)`)، أو كتبت فوق خطأ لم تفحصه بعد (`err = f()` ثم
`err = g()`): كلها أخطاء ترجمة. وهذا أضيق من Go: هناك يمرّ النسيان، وهنا لا يمرّ.

## قيمة الفشل: أصفار

عند الفشل تكون القيمة المرجَعة مع الخطأ **صفر نوعها**: `0` للأعداد، و`0.0` للكسور، و`false`،
و`""` للنصوص، وبنية بحقول صفرية. لا حجز، ولا قيمة مهملة تُقرأ سهواً.

والقائمة والقاموس وحدهما لا يُقرآن عند الفشل: لا شيء يُحجز لهما. فإن قرأتهما قبل فحص الخطأ:

- **والترتيب ظاهر للمترجم** (الخطأ لم يُقرأ بعد في هذا المسار) فهو **خطأ ترجمة** `E0560`.
- **وإن لم يظهر** (فحصتَ الخطأ داخل فرع قد لا يُنفَّذ، أو أهملته بـ`_`) فهو **خطأ تشغيل** `E0559`
  يقول «جاءت من نداء فشل: افحص خطأه» — لا انهيار ولا قيمة عشوائية.

وفحصُك الخطأ أولاً يجعل الأمر كله طبيعياً:

```ميم
func numbers(n i64) (list[i64], error?):
    if n < 0:
        return error.OutOfRange
    q list[i64] = []
    append(q, n)
    return q, nil

q, err = numbers(-1)
if err != nil:
    q = [0]                 // قيمة بديلة صريحة قبل الاستعمال
print(q, " ", len(q))
free(q)
```

```الناتج
[0] 1
```

## حين تختلف الأخطاء: `match`

```ميم
func to_number(text str) (i64, error?):
    value, err = parse(text, i64)
    if err != nil:
        return err
    return value, nil

for text in ["12", "s", "99999999999999999999"]:
    number, err = to_number(text)
    match err:
        case nil:
            print(text, " ← ", number)
        case error.InvalidFormat:
            print(text, " <- not a number")
        case error.OutOfRange:
            print(text, " <- too big to store")
        case _:
            print(text, " <- another error")
```

```الناتج
12 ← 12
s <- not a number
99999999999999999999 <- too big to store
```

`case nil` فرع النجاح، و`case _` لكل ما بقي. و`match err` فحصٌ كامل للخطأ كـ`if err != nil`.

## ما في الخطأ من معلومات

| الصيغة | ما تعطيه |
|---|---|
| `print(err)` و`str(err)` | الخطأ كله: `name: the message (system number n: its description) ← the cause` |
| `error_name(err)` | اسمه وحده |
| `message(err)` | رسالته |
| `errno(err)` | رقم النظام، أو 0 |
| `cause(err)` | الخطأ السابق الذي سبّبه (`error?`) |

وأنت تضيف السياق عند الإرجاع: `with` تبني رسالة من قيم (كوسائط `print`)، و`from` تحفظ الخطأ السابق.

```ميم
import fs
errors:
    SettingsUnavailable

func load_settings() (str, error?):
    text, err = fs.read_file("/no/such/settings.txt")
    if err != nil:
        return error.SettingsUnavailable from err with "could not load"
    return text, nil

text, err = load_settings()
if err != nil:
    print(err)
    reason = cause(err)
    if reason != nil:
        print(error_name(reason), " | system number: ", errno(reason))
```

```الناتج
SettingsUnavailable: could not load ← NotFound: /no/such/settings.txt (system number 2: no file or directory by this name)
NotFound | system number: 2
```

والسياق في مخزن ثابت من 64 خطأً: لا يحجز ولا يُحرَّر. فخطأٌ قديم بعد 64 خطأً أحدث يبقى **اسمه**
سليماً وتصير رسالته «لم يعد متاحاً»؛ ومن أرادها دائماً نسخها بـ`message(err, m)` في وقتها.
والرسالة 256 بايتاً تُقطع على حدّ حرف.

## الخاتمات (`closure`) والأخطاء

`closure` تُنفَّذ عند خروج الدالة — نجحت أو فشلت — وبعكس ترتيب إعلانها:

```ميم
func work(fail_now bool) error?:
    closure print("cleaned up")
    if fail_now:
        return error.NotFound
    print("worked")
    return nil

err = work(true)
if err != nil:
    print("failed: ", error_name(err))
```

```الناتج
cleaned up
failed: NotFound
```

وتنظيفٌ قد يفشل هو نداء كغيره: إمّا `closure _ = close(k)` فيُهمل خطؤه صراحةً، وإمّا تنقله إلى
دالة تفحص الخطأ فيها ثم `closure cleanup(k)`.

## خطأ لم يُعالَج في المستوى الأعلى

خطأ يُرجَع من المستوى الأعلى يُطبع كاملاً برمز خروج 3، ومعه موضع نشأته ومواضع تمريره:

```
[خطأ تشغيل E0353] سطر 13:1 - خطأ لم يُعالَج: BadNumbers: النص فارغ
  نشأ في: سطر 7 (third)
  ثم:     سطر 10 (second)
  ثم:     سطر 12 (first)
  ثم:     سطر 13
  جرّب first("")
```

## وأخطاء التشغيل ليست من هذا الباب

الفهرس خارج الحدود، والقسمة على صفر، والتجاوز، والمفتاح الغائب، وامتلاء المكدس، و`i64(f64)` خارج
المدى، ونفاد الذاكرة (إلا في `try_alloc`): هذه **أخطاء برمجة**، تُنهي البرنامج برمز 3 ولا تُعالَج،
ولا تُنفَّذ معها `closure` (كـ`panic` في Zig)، فالملف المؤقت الذي كانت ستحذفه يبقى على القرص
([../../memory-safety.md](../../memory-safety.md)، القسم 5). التنظيف الذي يجب أن يقع يلزمه خطأ
متوقَّع (`error?`) لا خطأ برمجة.

## قادم من 0.18؟

`!T` و`try` و`iferr` و`err_closure` ومجموعات الأخطاء المكتوبة أُزيلت كلها في 0.19.0، وخرجت هذه
الكلمات من المحجوزات. والأداة `scripts/err2go.py` تحوّل برامجك، والتفصيل في
[../migration/errors.md](../migration/errors.md) وقرار التصميم في
[../../design-errors-go.md](../../design-errors-go.md).
