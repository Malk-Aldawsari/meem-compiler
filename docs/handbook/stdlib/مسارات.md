# الوحدة `path`

**مولَّدة** من تعليقات الشرح في `stdlib/path.meem` (`meem --list-module path --json`). تُستورد بـ`import path`
وتُستدعى دوالها `path.fn(...)`. الشرح الأطول وأمثلته في [../../stdlib.md](../../stdlib.md).

## `join`

**التوقيع:** `join(first str, second str, m allocator)` ← `str`

المساران مضمومين بفاصل واحد: «/» بينهما إلا إن انتهى الأول به. والثاني المطلق (يبدأ بـ «/») يُرجَع وحده، والأول
الفارغ يُرجع الثاني. النص من المخصص م إن مُرّر، وإلا من الافتراضي.

المخصص الأخير اختياري: إن تُرك فالافتراضي.

```ميم
import path
print(path.join("بيانات", "سجل.txt"))
```

```الناتج
بيانات/سجل.txt
```

```ميم
import path
print(path.join("بيانات/", "سجل.txt"))
```

```الناتج
بيانات/سجل.txt
```

```ميم
import path
print(path.join("بيانات", "/tmp/ا"))
```

```الناتج
/tmp/ا
```

## `file_name`

**التوقيع:** `file_name(path str)` ← `str?`

الجزء الأخير من المسار بعد آخر «/»: المسار كله إن لم يكن فيه فاصل، ولاشيء إن انتهى بفاصل (منذ 0.12.0؛ كان نصاً
فارغاً).

```ميم
import path
print(path.file_name("بيانات/2026/سجل.txt") iferr "")
```

```الناتج
سجل.txt
```

```ميم
import path
print(path.file_name("سجل.txt") iferr "")
```

```الناتج
سجل.txt
```

```ميم
import path
print(path.file_name("بيانات/") == nil)
```

```الناتج
صواب
```

## `dir_name`

**التوقيع:** `dir_name(path str)` ← `str?`

المجلد: ما قبل آخر «/»، ولاشيء إن لم يكن فيه فاصل (منذ 0.12.0؛ كان نصاً فارغاً)، و«/» لمسار في الجذر.

```ميم
import path
print(path.dir_name("بيانات/2026/سجل.txt") iferr "")
```

```الناتج
بيانات/2026
```

```ميم
import path
print(path.dir_name("/سجل.txt") iferr "")
```

```الناتج
/
```

```ميم
import path
print(path.dir_name("سجل.txt") == nil)
```

```الناتج
صواب
```

## `extension`

**التوقيع:** `extension(path str)` ← `str?`

امتداد اسم الملف بنقطته: من آخر «.» في الجزء الأخير، ولاشيء إن لم يكن فيه نقطة أو كانت النقطة أول حرف فيه
(ملف مخفي مثل .bashrc) أو انتهى المسار بفاصل (منذ 0.12.0؛ كان نصاً فارغاً).

```ميم
import path
print(path.extension("صور/رحلة.png") iferr "")
```

```الناتج
.png
```

```ميم
import path
print(path.extension("نسخة.tar.gz") iferr "")
```

```الناتج
.gz
```

```ميم
import path
print(path.extension(".bashrc") == nil)
```

```الناتج
صواب
```
