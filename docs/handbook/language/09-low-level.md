# الطبقة المنخفضة: `danger` والشرائح والمؤشرات

**القاعدة (منذ 0.7.0).** عمليات الذاكرة الخام داخل `danger:` (كتلة) أو `danger func`، ويمنعها `--no-unsafe`. التفصيل وقرارات
التصميم في [../../low-level.md](../../low-level.md).

| الصيغة | أين | ما تفعله |
|---|---|---|
| `alloc(kind, count[, m])` | أي مكان | كتلة مصفَّرة **شريحة** `slice[kind]` بفحص حدود؛ `free(sh[, m])` |
| `try_alloc(...)` | أي مكان | مثلها، لكنها `!slice[kind]`: عند الفشل `error.OutOfMemory` (منذ 0.7.0) |
| `alloc_raw(kind, count[, m])` | `danger` | الكتلة مؤشراً `pointer[kind]`، فهرسته `m[f]` بلا فحص (يفحصها `--debug-mem`) |
| `slice(m, len)` و`raw_slice(e, kind, len)` | `danger` | شريحة فوق مؤشر أو ذاكرة من C |
| `chunk(sh, from, to)` | أي مكان | جزء من شريحة بفحص |
| `convert(value, kind)` | `danger` | مؤشر إلى مؤشر، ومؤشر إلى `raw_pointer` وعكسه، وشريحة إلى شريحة |
| `size_of(kind)` | أي مكان | بايتات العنصر |
| `unchecked expression` | `danger` | فهرسة بلا فحص حدود، وتحويل عددي يقطع بلا فحص مدى (`unchecked u8(x)`) |
| `new(value[, m])` و`deref(m)` و`free(m)` | أي مكان | خانة واحدة على الكومة |

الأعداد بأحجامها (`i8` إلى `u64`، `byte`، `f32`، `f64`) أنواع قيم كاملة منذ 0.12.0
([02-types.md](02-types.md)): عنصر الكتلة من نوعها، والكتابة فيها بقيمة من نوعها أو من نوع يتوسّع إليه بأمان، والتضييق صريح
(`i32(x)`) ويفحص المدى (خطأ تشغيل `E0328`) إلا داخل `unchecked` فيقطع. والحرفية خارج مدى النوع خطأ ترجمة (`E0457`).

```ميم
sh = alloc(byte, 4)
sh[0] = 200
print(sh, " ", len(sh), " ", size_of(i32))
danger:
    m = alloc_raw(i32, 2)
    m[1] = -5
    print(m[0] + m[1], " ", unchecked u8(300))
    free(m)
free(sh)
```

```الناتج
[200, 0, 0, 0] 4 4
-5 44
```


**القيود المعروفة.** لا حساب عناوين على المؤشر (`m + 1`). المؤشر لا يحمل طولاً: فهرسته خارج الكتلة سلوك غير معرَّف في
التشغيل العادي. ذاكرة من C لا يفحص حدودها الكاشف.

**أخطاء محتملة.**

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


```ميم
sh = alloc(byte, 2)
sh[0] = 256
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0457] line 2:9 - the literal 256 is outside the range of 'u8' (0 to 255)
   2 | sh[0] = 256
     |         ^
  hint: pick a wider type, or write a value inside the range.
```

