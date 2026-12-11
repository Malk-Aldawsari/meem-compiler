# الترحيل إلى معالجة الأخطاء (0.7.0)

> **صفحة تاريخية.** صيغة الأخطاء تغيّرت كلياً في 0.19.0 (`(T, error?)` بدل `!T`، وبلا `try` ولا
> `iferr` ولا `err_closure`): الترحيل اليوم في [0.18-to-0.19.md](0.18-to-0.19.md)، والصيغة في
> [../language/13-errors.md](../language/13-errors.md). ما دون هنا يصف خطوة 0.6 ← 0.7.

منذ 0.7.0 (الخيار أ في [../../errors-design.md](../../errors-design.md)). **كسر بلا طبقة توافق**: برنامج كان
يستدعي دالة صارت `!kind` لا يُترجم حتى يعالج فشلها. ورسالة الترجمة تقول ما يُكتب.

## ما تغيّر

| كان | صار | الإصلاح الأقصر |
|---|---|---|
| `n = fs.read_file(m)` يوقف البرنامج إن فشل | `!str` | `n = try fs.read_file(m)` (في دالة `!kind`، أو المستوى الأعلى) |
| `fs.write_file(m, n)` جملة | `!void` | `try fs.write_file(m, n)` |
| `append_file`، `read_lines`، `list_dir`، `create_dir`، `remove_file` | `!kind` | كما سبق |
| `count("12")` و`float("2.5")` | `!count` و`!float` | `count(n) iferr 0`، أو `try count(n)` |
| `sh = try_alloc(...)` ثم `sh == nil` | `!slice` | `sh = try_alloc(...) iferr e:` ثم ما يُفعل |
| `try` و`iferr` و`err_closure` أسماء عادية | كلمات محجوزة | غيّر الاسم |
| رسالة «لا يمكن تحويل النص 'س' إلى عدد» برمز 3 | لا تحدث إلا بـ`try` في المستوى الأعلى: «خطأ لم يُعالَج: صيغة_خاطئة» برمز 3 | عالج الخطأ |

## مثال قبل وبعد

قبل (0.6):

```
استورد ملفات
ن = ملفات.اقرأ_ملف("ارقام.txt")
مج = 0
لكل سطر في تقسيم(ن, "\n"):
    مج += عدد(سطر)
اطبع(مج)
```

بعد:

```ميم
import fs
func sum_of(path str) (i64, error?):
    sum = 0
    lines, err = fs.read_lines(path)
    if err != nil:
        return err
    for line in lines:
        number, err = parse(line, i64)
        if err != nil:
            number = 0
        sum += number
    return sum, nil

err = fs.write_file("numbers.txt", "4\n5\nx\n")
if err != nil:
    return err
here, err = sum_of("numbers.txt")
if err != nil:
    here = -1
missing, err = sum_of("missing.txt")
if err != nil:
    missing = -1
print(here, " ", missing)
```

```الناتج
9 -1
```


## ما لم يتغير

الفهرس خارج الحدود، والقسمة على صفر، والتجاوز، والمفتاح الغائب من القاموس، و`count(float)` خارج المدى، ونفاد الذاكرة في كل حجز
إلا `try_alloc`: أخطاء تشغيل كما كانت (أخطاء برمجة لا حالات متوقعة).
