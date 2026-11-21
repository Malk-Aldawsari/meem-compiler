# استدعاء C (FFI)

**القاعدة.** `extern "مكتبة" func name(param kind_C, ...) kind_C as "اسم_C"` في المستوى الأعلى يصرّح بدالة من مكتبة C؛
بلا مكتبة فهي من مكتبة C نفسها. الأنواع في التوقيع أنواع C (جدولها في [01-lexicon.md](01-lexicon.md)). الرمز يُفحص قبل
التشغيل: مفقود خطأ ترجمة برمز 2. `--no-ffi` يمنع `extern` في برنامج المستخدم (لا في المكتبة القياسية). التفصيل في
[../../stdlib-design.md](../../stdlib-design.md) و[../../low-level.md](../../low-level.md).

- `str` يُمرَّر منتهياً بصفر؛ ونص ترجعه C يُنسخ (`owned_str`: يُنسخ ثم يُحرَّر الأصل بـ`free`). و`str` لا يكون NULL: C ترجعه
  NULL خطأ تشغيل (`E0443`)؛ و`str?` (منذ 0.11.0، بدل `text_aw_lashya`) يقبل NULL معاملاً وإرجاعاً، ويكون لاشيء.
- الأعداد بأحجامها: القيمة خارج مدى `i32` خطأ تشغيل عند الاستدعاء.
- منذ 0.7.0: `cstruct` (تخطيط C، `size_of` يطابق `sizeof`) و`pointer[cstruct]` في التوقيع، و`c_str` (`char *`
  بلا نسخ، مع `c_str(n[, m])` و`from_c_str(e)`)، ودالة ميم تُمرَّر باسمها إلى C (استدعاء عكسي).
- **الخيوط عبر `extern`** (`pthread_create`، `thrd_create`) تعمل مباشرةً ومبنيةً (منذ 0.12.0)، لكن حالة وقت التشغيل غير آمنة
  للخيوط والسباق سلوك غير معرَّف: ما يجوز وما لا يجوز في [../../memory-safety.md](../../memory-safety.md) القسم 6.

```ميم
extern "m" func sqrt(x f64) f64 as "sqrt"
extern func length_c(n str) u64 as "strlen"
cstruct head:
    kind u8
    len i32
print(sqrt(2.0), " ", length_c("ميم"), " ", size_of(head))
```

```الناتج
1.4142135623730951 6 8
```


**المقبض المبهم** (منذ 0.14.0): `cstruct name` بلا نقطتين ولا حقول نوع C مبهم (كـ `struct FILE;` في C)، يُستعمل `pointer[name]` وحده، فمقبض ملف ومقبض نافذة نوعان لا يختلطان؛ وبالقيمة أو `deref` أو `size_of` خطأ `E0478`.

```ميم
cstruct file_c
extern func open(path str, mode str) pointer[file_c] as "fopen"
extern func close(m pointer[file_c]) i32 as "fclose"
m = open("/etc/hostname", "r")
if m != nil:
    print(close(m))
```

```الناتج
0
```


**الهيكل بالقيمة لا يُمرَّر إلى C** (منذ 0.14.0 خطأ برسالته `E0477`، لا نتيجة خاطئة صامتة): قواعد ABI لتمرير الهيكل بالقيمة لا يكتبها المجمّع بعد؛ مرّر مؤشراً، أو اكتب غلافاً صغيراً في C.

```ميم
cstruct pair:
    a i32
    b i32
extern func section_c(a i32, b i32) pair as "div"
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[semantic error E0477] line 4:37 - the struct 'pair' by value in the return type of the extern function 'section_c': Meem does not pass structs to C by value
   4 | extern func section_c(a i32, b i32) pair as "div"
     |                                     ^~~~
  hint: pass a pointer to it: pointer[pair], with a C layout (cstruct). And if a C function takes it or returns it by value, write it a small wrapper in C that takes a pointer and writes into it.
```


**القيود المعروفة.** لا دوال متغيرة عدد الوسائط (`printf`). القوائم والقواميس والهياكل والصفوف بالقيمة لا تُمرَّر. و`long` في C يقابل `i64` في لينكس x86-64 وحده (وفي ويندوز `long` 4 بايتات: `i32`). دالة ميم إلى
C تُمرَّر باسمها لا بمتغير. C التي تحتفظ بمؤشر نص بعد رجوعها مسؤولية كاتب التصريح.

**أخطاء محتملة.**

```ميم
extern "m" func odd(x f64) f64 as "no_such_function_xyz"
print(odd(1.0))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[codegen error E0416] line 1:1 - the symbol 'no_such_function_xyz' is not in the library 'm' and not in the C library (the extern declaration of 'odd')
   1 | extern "m" func odd(x f64) f64 as "no_such_function_xyz"
     | ^~~~~~
  hint: check the C function's name after 'as', and the library's name after 'extern'.
```

