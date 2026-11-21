# الوحدات

**القاعدة.** `import name` في أول الملف يجلب وحدة قياسية أو `name.meem` بجوار الملف، و`import "مسار/ملف"` ملفاً بمسار
نسبي، و`as` يعطيها اسماً آخر. ما في الوحدة يُستعمل مؤهَّلاً `module.fn(...)` أو باسمه وحده إن لم يتعارض.
`private` قبل دالة أو هيكل أو ثابت يخفيه عن المستورد. الوحدات القياسية: [../stdlib/README.md](../stdlib/README.md)؛
وقواعد البحث والتهيئة في [../../stdlib-design.md](../../stdlib-design.md).

```ميم
import math
import random as z
z.seed(7)
print(math.sqrt(16.0), " ", math.gcd(12, 18), " ", z.randint(1, 1))
```

```الناتج
4.0 6 1
```


**القيود المعروفة.** الوحدة تُهيَّأ مرة واحدة بترتيب التبعيات. لا استيراد دائري. أمثلة الكتاب ملف واحد؛ الاستيراد بين
الملفات مختبَر في `tests/programs/modules/` و`tests/programs/multi/`.

**أخطاء محتملة.**

```ميم
import module_no_wjwd_lha
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0167] line 1:1 - the module 'module_no_wjwd_lha' does not exist
   1 | import module_no_wjwd_lha
     | ^~~~~~
  note: it was looked for in: the standard library, module_no_wjwd_lha.meem, libraries/module_no_wjwd_lha.meem
  hint: check the file's name and that it sits beside this file.
```

