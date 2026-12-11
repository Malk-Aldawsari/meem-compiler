# المكتبة القياسية

- **المدمجات** (بلا استيراد): [builtins.md](builtins.md)، مولَّدة من `builtin_funcs.BUILTINS`، بمثال مشغَّل لكل مدمجة.
- **الوحدات** (`import name`)، كل صفحة مولَّدة من تعليقات الشرح في ملف الوحدة:

| الوحدة | الصفحة | الحالة |
|---|---|---|
| `math` | [math.md](math.md) | تجريبية |
| `os` | [os.md](os.md) | تجريبية |
| `fs` | [fs.md](fs.md) | تجريبية؛ دوالها التي قد تفشل ترجع `!kind` |
| `random` | [random.md](random.md) | تجريبية |
| `path` | [path.md](path.md) | تجريبية (منذ 0.8.0): ضم المسارات، واسم الملف ومجلده وامتداده؛ نصوص فقط |
| `collections` | [collections.md](collections.md) | تجريبية (منذ 0.17.0): كومة وطابور ومجموعة، هياكل معمَّمة مكتوبة بميم |

الشرح الموسّع وأمثلته في [../../stdlib.md](../../stdlib.md). ما ينقص لـ1.0 في [../../v1-readiness.md](../../v1-readiness.md)
القسم 2. لا JSON ولا شبكة ولا تشغيل أوامر قبل 1.0.

**الدوال التي تحجز** تأخذ المخصص آخر وسيط اختيارياً. **ما قد يفشل** (تحويل نص إلى عدد، الملفات) يرجع `(kind, error?)`
أو `error?` وحده، ويُفحص خطؤه ([../language/13-errors.md](../language/13-errors.md)).

**الملف المفتوح: القارئ والكاتب** (منذ 0.14.0، في `fs`). `open_read` و`open_write` و`open_append` ترجع مقبضاً مرجعياً (`Reader` أو `Writer`) يُغلق بـ `fs.close`؛ و`next_line` ترجع السطر بلا نهايته أو `nil` عند نهاية الملف (كانت `read_line` حتى 0.19.0)؛ و`write`/`write_line` تدمج قيمها كـ `concat` (لا قوائم ولا هياكل)؛ والبايتات بـ `read_bytes`/`write_bytes` في `slice[byte]`. الاستعمال بعد الإغلاق بأي اسم خطأ تشغيل `E0494`. وفي `os`: `last_error()` لدوال C عبر `extern`.

```ميم
import fs
func write_then_read(path str) (i64, error?):
    k, err = fs.open_write(path)
    if err != nil:
        return err
    err = fs.write_line(k, "line ", 1)
    if err != nil:
        return err
    err = fs.write_line(k, "line ", 2)
    if err != nil:
        return err
    err = fs.close(k)
    if err != nil:
        return err
    q, err = fs.open_read(path)
    if err != nil:
        return err
    closure fs.close(q)
    count_ = 0
    while true:
        line, err = fs.next_line(q)
        if err != nil:
            return err
        if line == nil:
            stop
        closure free(line)
        count_ += 1
    err = fs.remove_file(path)
    if err != nil:
        return err
    return count_, nil
value, err = write_then_read("handbook_example.txt")
if err != nil:
    value = -1
print(value)
```

```الناتج
2
```

**كومة وطابور ومجموعة، وتحريرها** (منذ 0.17.0، في `collections`). الثلاثة هياكل معمَّمة تحمل قائمة أو قاموساً،
فتُنشأ بـ`stack_of` و`queue_of` و`set_of`، و**ذاكرتها تعود بـ`free_stack` و`free_queue` و`free_set`**:
كلٌّ تحرّر حقلها (القائمة أو الجدول). الهيكل يُمرَّر بالقيمة والحقل مرجعي، فالتحرير يصيب الأصل؛ ولا تُستعمل
الحاوية بعده (الكاشف يرى الاستعمال بعد التحرير). وما حُجز بـ`new` يلزمه تحرير الخانة كذلك:
`free_stack(deref(k))` ثم `free(k)`. وقائمة من مخصص غير الافتراضي تُحرَّر باليد: `free(k.items, m)`.

```ميم
import collections
k = collections.stack_of([1, 2, 3])
value = collections.top(k)
if value == nil:
    value = -1
print(value, " ", collections.stack_len(k))
collections.free_stack(k)

c = collections.set_of(["alef", "bah", "alef"])
print(collections.set_len(c), " ", collections.set_has(c, "bah"))
collections.free_set(c)
```

```الناتج
3 3
2 true
```
