# فهرس رسائل الأخطاء والتحذيرات

**مولَّد** من مصادر المجمّع والمكتبة القياسية بـ`scripts/gen_handbook.py` (كل نداء يبلّغ رسالة ثابتة النص؛ `…`
موضع جزء متغير). لا يُحرَّر باليد.

- **المعرّف** ثابت (منذ 0.8.0): يطبعه المجمّع في وسم الرسالة (`[error semantic E0123]`) وفي `--check --json`
  (الحقل `id`)، وسجلّه الواحد `message_ids.py`. لا يتغير بتحسين نص الرسالة، ولا يُعاد استعمال معرّف رسالة حُذفت.
  رسالة يكتبها البرنامج نفسه (`panic` في شيفرتك) بلا معرّف.
- **رمز الخروج:** 2 لأخطاء الترجمة (لا يُنفَّذ شيء)، 3 لأخطاء التشغيل، 1 لسطر الأوامر، 0 للتحذير (يصير 2 مع
  `--strict` إلا الاستشاري). ([cli.md](../../cli.md))
- **ما في قسم «تحذير» ورمز خروجه 2** تحذير صار **خطأ ترجمة** بسياسة التحذيرات (منذ 0.17.0،
  `my_compiler/warning_policy.py`): مرحلته في السجلّ تبقى «تحذير» لأن معرّفه لا يتغير. وما بقي منها برمز 0
  إمّا خلف `--warn-unproven` فلا يُعرض افتراضياً، وإمّا تحذير افتراضي.
- **مثال يسببها:** أول برنامج مرجعي في `tests/programs/` يطبع معرّفها؛ «—» حين لا برنامج يطبعها بعد. الأخطاء الشائعة
  بسببها وإصلاحها مشغَّلين في [common.md](common.md).
- رسائل `توليد الكود` غير رمز خارجي مفقود شبكة أمان: لا يبلغها برنامج يمرّ من الفحص الدلالي.

## أكثر الرسائل ظهوراً، بمثال

عُدّت في مخرجات البرامج المرجعية. ما ليس منها في [common.md](common.md) (هناك بسببه وإصلاحه):

### وسيط مدمجة من نوع آخر

```ميم
print(len(5))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0193] سطر 1:6 - دالة 'طول' تعمل فقط مع القوائم والمصفوفات والقواميس والنصوص لكن وُجد النوع 'عدد64'
   1 | اطبع(طول(5))
     |      ^
```

### وسيط دالة من نوع آخر

```ميم
func twice(x i64) i64:
    return x * 2
print(twice("اثنان"))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0179] سطر 3:10 - الوسيط للمعامل 'س' في الدالة 'ضعف' يجب أن يكون من النوع 'عدد64' لكن مُرّر 'نص'
   3 | اطبع(ضعف("اثنان"))
     |          ^
```

### هيكل غير معرَّف

```ميم
n = point(1, 2)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0125] سطر 1:5 - الدالة أو الهيكل 'نقطه' غير معرّف
   1 | ن = نقطه(1, 2)
     |     ^~~~
  تلميح: عرّف الدالة بـ 'داله' قبل استدعائها (يجب أن يظهر تعريفها في الملف قبل أول استدعاء).
```

### متوقع شيء ووُجد غيره (نحوي)

```ميم
print(1 2)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ نحوي E0035] سطر 1:8 - متوقع ')' لكن وُجد '2'
   1 | اطبع(1 2)
     |        ^
  تلميح: هل نسيت إغلاق قوس استدعاء 'اطبع' أو الفاصلة ',' بين الوسائط؟
```

### عملية لا تدعمها الأنواع

```ميم
print(true * 2)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0130] سطر 1:11 - العملية '*' غير مدعومة للأنواع 'منطقي' و 'عدد64'
   1 | اطبع(صواب * 2)
     |           ^
  تلميح: القيم المنطقية لا تدخل في العمليات الحسابية.
```

### خطأ لم يُعالَج في المستوى الأعلى

```ميم
n = try parse("ليس عدداً", i64)
```

```خطأ
رمز الخروج: 3
--- stdout ---
--- stderr ---
[خطأ تشغيل E0353] سطر 1:5 - خطأ لم يُعالَج: صيغة_خاطئة: «ليس عدداً» ليس عدداً
  نشأ في: سطر 1
  ن = جرّب حلل("ليس عدداً", عدد64)
```

### وضع بلا_افتراضي

```ميم
no_default
q = [1, 2]
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0258] سطر 2:5 - قيمة حرفية تحجز من الافتراضي: الوحدة في وضع بلا_افتراضي (لا حجز من المخصص الافتراضي)
   2 | ق = [1, 2]
     |     ^
  تلميح: اكتبها قائمة_من([...], م) بمخصص صريح، فتُبنى فيه مباشرة.
```

### مفتاح غائب (تشغيل)

```ميم
q = {"ا": 1}
print(q["ب"])
```

```خطأ
رمز الخروج: 3
--- stdout ---
--- stderr ---
[خطأ تشغيل E0337] سطر 2:7 - المفتاح 'ب' غير موجود في القاموس
  اطبع(ق["ب"])
```

### وسيط مدمجة يجب أن يكون نصاً

```ميم
print(upper(5))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0177] سطر 1:17 - الوسيط رقم 1 لـ 'حروف_كبيرة' يجب أن يكون نصاً لكن وُجد النوع 'عدد64'
   1 | اطبع(حروف_كبيرة(5))
     |                 ^
```

### اسم خاص بوحدة

```ميم
import math
print(math.root_c(4.0))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0080] مثال.م:2:14 - 'جذر_c' خاص بالوحدة 'رياضيات' (معرَّف فيها بـ 'خاص')
   2 | اطبع(رياضيات.جذر_c(4.0))
     |              ^~~~~
```

### حقل بلا نوع (صيغة مُزالة)

```ميم
struct point:
    x
    y i64
n = point(1, 2)
print(n.y)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0391] سطر 2:5 - الحقل 'س' في الهيكل 'نقطة' بلا نوع
   2 |     س
     |     ^
  تلميح: اكتب نوع الحقل، مثل: س عدد64 (أو شغّل --fix فيكتبها عنك)
```

### تعبير بلا عمل (خطأ)

```ميم
x = 1
x + 1
print(x)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0274] سطر 2:3 - هذا التعبير لا يؤدي أي عمل كجملة مستقلة
   2 | س + 1
     |   ^
  تلميح: استخدم اطبع(...) لعرض القيمة، أو أسندها إلى متغير.
```

### نوع غير مسموح في توقيع خارجي

```ميم
extern "c" func length_c(n list[i64]) i64 as "strlen"
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0155] سطر 1:24 - النوع 'قائمة[عدد64]' في المعامل 'ن' للدالة الخارجية 'طول_c': لا يُمرَّر إلى C
   1 | خارجي "c" داله طول_c(ن قائمة[عدد64]) عدد64 باسم "strlen"
     |                        ^~~~~~~~~~~~
  تلميح: أنواع تواقيع الدوال الخارجية: منطقي، رمز، نص، نص؟، نص_مملوك، مؤشر_خام، نص_سي، فراغ، عدد8، عدد16، عدد32، عدد64، طبيعي8، طبيعي16، طبيعي32، طبيعي64، كسر32، كسر64، بايت، ومؤشر[نوع C] (هيكل_سي، عدد32...)
```

### تعريف يحجب اسماً مستورداً (خطأ)

```ميم
import math
func sqrt(x f64) f64:
    return x
print(sqrt(4.0))
```

```خطأ
رمز الخروج: 0
--- stdout ---
4.0
--- stderr ---

[تحذير دلالي E0271] مثال.م:2:1 - تعريف الدالة 'جذر' هنا يحجب 'جذر' المستورد من 'رياضيات'
   2 | داله جذر(س كسر64) كسر64:
     | ^
  تلميح: داخل هذا الملف 'جذر' هو تعريفك؛ المستورد يبقى متاحاً بالاسم المؤهَّل رياضيات.جذر
```

### حقل هيكل_سي بلا تخطيط C

```ميم
cstruct nafdha:
    address str
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0108] سطر 2:11 - الحقل 'عنوان' في هيكل_سي 'نافذة' من النوع 'نص': لا تخطيط له في C
   2 |     عنوان نص
     |           ^~
  تلميح: حقول هيكل_سي أنواع C: عدد8..عدد32 وطبيعي8..طبيعي64 وعدد (int64_t) وكسر وكسر32، ومؤشر[...] ومؤشر_خام ونص_سي، ومصفوفة منها، وهيكل_سي آخر. النص والقائمة والقاموس والمنطقي لا تُوضع فيه.
```

### كسر خارج مدى العدد (تشغيل)

```ميم
import math
x = 1.0
for z in range(0, 30):
    x = x * 10000000000.0
print(math.trunc(x))
```

```خطأ
رمز الخروج: 3
--- stdout ---
--- stderr ---
[خطأ تشغيل E0370] <stdlib>/رياضيات.م:86:19 - لا يمكن تحويل الكسر 9.999999999999998e+299 إلى عدد: خارج مدى الأعداد الصحيحة أو ليس عدداً
      ارجع _بتر_كسر(س)
  موضع الاستدعاء في برنامجك: مثال.م:5:14
  اطبع(رياضيات.بتر(س))
```

### نص قيمته لاشيء (تشغيل)

```ميم
n = "ا" + str(1)
free(n)
print(len(n))
```

```خطأ
رمز الخروج: 3
--- stdout ---
--- stderr ---
[خطأ تشغيل E0369] سطر 3:10 - لا يمكن استخدام نص قيمته لاشيء هنا (هل حُرّر بـ حرر؟)
  اطبع(طول(ن))
```

### تجاوز حدود 64 بت (تشغيل)

```ميم
x = 9223372036854775807
print(x + 1)
```

```خطأ
رمز الخروج: 3
--- stdout ---
--- stderr ---
[خطأ تشغيل E0341] سطر 2:8 - تجاوز النوع 'عدد64' في العملية '+'
  اطبع(س + 1)
```

### قيمة حقل من نوع آخر

```ميم
struct person:
    name str
    age i64
sh = person("سارة", "ثلاثون")
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0202] سطر 4:17 - قيمة الحقل 'عمر' من النوع 'نص' لكن الحقل في الهيكل 'شخص' من النوع 'عدد64'
   4 | ش = شخص("سارة", "ثلاثون")
     |                 ^
```

### حقل غير موجود

```ميم
struct point:
    x i64
n = point(1)
print(n.z)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0162] سطر 4:8 - الهيكل 'نقطة' لا يملك حقلاً باسم 'ع'
   4 | اطبع(ن.ع)
     |        ^
  تلميح: الحقول المتاحة: س
```

### نوع القيمة المرجعة

```ميم
func half(x i64) i64:
    return "نصف"
print(half(4))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0246] سطر 2:10 - نوع القيمة المرجعة 'نص' لا يطابق نوع الإرجاع المعلن 'عدد64' للدالة 'نصف'
   2 |     ارجع "نصف"
     |          ^
  تلميح: النصوص لا تتحول إلى أعداد تلقائياً.
```

### قيمة لا تُطبع

```ميم
func sjl() void:
    x = 1
print("الناتج: ", sjl())
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0173] سطر 3:18 - الوسيط رقم 2 لـ 'اطبع' لا يمكن طباعته: الدالة 'سجّل' من نوع 'فراغ' ولا تُرجع قيمة
   3 | اطبع("الناتج: ", سجّل())
     |                  ^~~~
  تلميح: استدعِها في سطر مستقل قبل هذا السطر، أو غيّر نوع إرجاعها إذا أردت طباعة نتيجتها.
```

### تعديل ثابت

```ميم
const limit = 10
limit = 20
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0225] سطر 2:1 - لا يمكن تعديل قيمة الثابت 'حد'
   2 | حد = 20
     | ^~
  تلميح: الثوابت لا تتغير بعد تعريفها؛ استخدم متغيراً عادياً إذا أردت تعديل القيمة.
```

### مخصص من نوع آخر

```ميم
m = new(1, 5)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0256] سطر 1:13 - الوسيط الثاني لـ 'جديد' مخصص (من النوع 'مخصص') لا 'عدد64'
   1 | م = جديد(1, 5)
     |             ^
  تلميح: المخصصات: النظام، الافتراضي، ساحة(الاصل)، كاشف(الاصل)، مخزن_ثابت(شريحة).
```

### فك مؤشر قيمته لاشيء (تشغيل)

```ميم
m pointer[i64] = nil
print(deref(m))
```

```خطأ
رمز الخروج: 3
--- stdout ---
--- stderr ---
[خطأ تشغيل E0368] سطر 2:6 - فك مؤشر قيمته لاشيء (تحقق منه أولاً: المؤشر != لاشيء)
  اطبع(محتوى(م))
```

### جملة غير بسيطة بعد خاتمه

```ميم
closure if true:
    print(1)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ نحوي E0022] سطر 1:1 - بعد 'خاتمه' جملة بسيطة واحدة: استدعاء دالة أو إسناد
   1 | خاتمه اذا صواب:
     | ^~~~~
  تلميح: الصيغة:  خاتمه حرر(م)   أو   خاتمه س = 0   أو   خاتمه ف() والا خ:  أو   خاتمه ف() والا _   أو   خاتمه جرّب ف()
```

### تعديل متغير عام في دالة

```ميم
counter list[i64] = [0]
x = 0
func inc() void:
    x += 1
inc()
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0084] سطر 4:5 - 'س' متغير عام، ولا يمكن تعديله داخل الدالة 'زد' دون التصريح بذلك
   4 |     س += 1
     |     ^
  تلميح: أضف السطر «عام س» في بداية الدالة لتعديل المتغير العام، أو اختر اسماً آخر إن أردت متغيراً محلياً.
```

### نوع غير معروف

```ميم
x Numeric = 1
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0249] سطر 1:3 - نوع غير معروف 'عددي'
   1 | س عددي = 1
     |   ^~~~
  تلميح: هل تقصد 'عدد8'؟
```

### صيغة نوع غير صحيحة

```ميم
q list[i64, str] = []
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0195] سطر 1:3 - صيغة النوع 'قائمة[عدد64, نص]' غير صحيحة
   1 | ق قائمة[عدد64, نص] = []
     |   ^~~~~
  تلميح: الصيغة: قائمة[نوع_العناصر]
```

### حقل إلزامي متروك

```ميم
struct point:
    x i64
    y i64
n = point(x = 1)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0110] سطر 4:5 - الحقل 'ص' من الهيكل 'نقطة' بلا قيمة افتراضية ويجب تمرير قيمته
   4 | ن = نقطة(س = 1)
     |     ^~~~
  تلميح: مرّر قيمته بالترتيب أو بالاسم (نقطة(ص = ...))، أو أعطه قيمة افتراضية في التعريف: ص عدد64 = ...
```

### قيم مسمّاة لغير هيكل

```ميم
func add(a i64, b i64) i64:
    return a + b
print(add(a = 1, b = 2))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0135] سطر 3:10 - القيم المسمّاة (اسم = قيمة) لإنشاء الهياكل فقط، و 'جمع' ليس هيكلاً
   3 | اطبع(جمع(ا = 1, ب = 2))
     |          ^
  تلميح: مرّر الوسائط بالترتيب، أو استخدم '==' إن قصدت المقارنة.
```

### نتيجة جديد مهملة (خطأ)

```ميم
new(5)
print("تم")
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0272] سطر 1:1 - نتيجة 'جديد' مهملة: الخانة لا يمكن الوصول إليها ولا تحريرها بعد هذا السطر
   1 | جديد(5)
     | ^~~~
  تلميح: أسند المؤشر إلى متغير: م = جديد(...)
```

### عملية بتات على غير عدد64

```ميم
print(1.5 & 1)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0198] سطر 1:10 - عملية البتات '&' على الأعداد الصحيحة فقط لكن وُجد النوع 'كسر64'
   1 | اطبع(1.5 & 1)
     |          ^
  تلميح: عمليات البتات على الأعداد الصحيحة (بالمتمم الثنائي).
```

### مدمجة تحجز بلا مخصص في بلا_افتراضي

```ميم
no_default
n = str(5)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0258] سطر 2:5 - 'نص' بلا مخصص تحجز من الافتراضي (أو تحرر إليه): الوحدة في وضع بلا_افتراضي (لا حجز من المخصص الافتراضي)
   2 | ن = نص(5)
     |     ^~
  تلميح: مرّر المخصص آخر الوسائط: نص(..., م).
```

### نسخ على غير حاوية

```ميم
print(copy(5))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0063] سطر 1:10 - 'نسخ' تعمل مع القوائم والقواميس والهياكل والمصفوفات والنصوص لكن وُجد النوع 'عدد64'
   1 | اطبع(نسخ(5))
     |          ^
  تلميح: القيم المفردة تُنسخ تلقائياً عند الإسناد.
```

### الوحدة لا تحوي الاسم

```ميم
import math
print(math.jdhrr(4.0))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0168] مثال.م:2:14 - الوحدة 'رياضيات' لا تحوي 'جذرر'
   2 | اطبع(رياضيات.جذرر(4.0))
     |              ^~~~
  تلميح: هل تقصد 'جذر'؟
```

### العامل .. ملغى

```ميم
print("ا" .. "ب")
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ لفظي E0005] سطر 1:10 - العامل '..' أُلغي من اللغة: استخدم "+" بين نصين، أو الفاصلة داخل اطبع
   1 | اطبع("ا" .. "ب")
     |          ^~
  تلميح: "العدد " + نص(5)   أو   اطبع("العدد ", 5)
```

### نص غير مغلق

```ميم
print("mrhba)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ لفظي E0007] سطر 1:6 - علامة تنصيص مزدوجة غير مغلقة
   1 | اطبع("مرحبا)
     |      ^~~~~~~
  تلميح: أضف " في نهاية النص.
```

### تعبير غير مكتمل

```ميم
x = 1 +
print(x)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ نحوي E0024] سطر 1:8 - تعبير غير مكتمل: متوقع قيمة لكن وُجد نهاية السطر
   1 | س = 1 +
     |        ^
  تلميح: أكمل التعبير بقيمة أو متغير (مثلاً بعد '=' أو '+').
```

### وحدة في موضع قيمة

```ميم
import math
x = math
print(x)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0090] مثال.م:2:5 - 'رياضيات' وحدة مستوردة وليست قيمة
   2 | س = رياضيات
     |     ^~~~~~~
  تلميح: اكتب ما تريده منها بعد النقطة: رياضيات.اسم   أو   رياضيات.دالة(...)
```

### نوع بلا أنواع عناصر يأخذها

```ميم
x i64[str] = 1
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0156] سطر 1:3 - النوع 'عدد64' لا يأخذ أنواع عناصر بين قوسين
   1 | س عدد64[نص] = 1
     |   ^~~~~
  تلميح: الأقواس للحاويات والمؤشرات فقط: قائمة[عدد64]   قاموس[نص, عدد64]   مصفوفة[عدد64, 3]   مؤشر[عدد64]
```

### مقارنة غير مدعومة

```ميم
enum color:
    red
    green
print(color.red < color.green)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0146] سطر 4:15 - المقارنة '<' غير مدعومة للنوع 'لون'
   4 | اطبع(لون.احمر < لون.اخضر)
     |               ^
  تلميح: أعلن 'يحقق قابل_للمقارنة' في تعريف النوع وعرّف  داله <(ا لون, ب لون) منطقي
```

### هيكل معرّف مرتين

```ميم
struct point:
    x i64
struct point:
    y i64
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0165] سطر 3:1 - الهيكل 'نقطة' معرّف بالفعل (السطر 1)
   3 | هيكل نقطة:
     | ^
  تلميح: أسماء الهياكل فريدة في البرنامج كله ولو عُرّفت داخل دوال مختلفة؛ اختر اسماً آخر.
```

### مقارنة نوعين مختلفين

```ميم
print(1 == "1")
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0229] سطر 1:8 - لا يمكن مقارنة أنواع مختلفة 'عدد64' و 'نص'
   1 | اطبع(1 == "1")
     |        ^~
```

### عناصر من أنواع مختلفة

```ميم
q = [1, "اثنان", 3]
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0187] سطر 1:5 - جميع عناصر القائمة يجب أن تكون من نفس النوع (متوقع 'عدد64' ووجد 'نص')
   1 | ق = [1, "اثنان", 3]
     |     ^
```

### مصفوفة بحجم مخالف

```ميم
m array[i64, 3] = [1, 2]
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0143] سطر 1:22 - المصفوفة مصرّح بأن حجمها 3 لكن في القيمة عنصران
   1 | م مصفوفة[عدد64, 3] = [1, 2]
     |                      ^
  تلميح: عدد العناصر بين القوسين يجب أن يساوي الحجم المكتوب في النوع.
```

### متغير الحلقة بنوع آخر

```ميم
z = "نص"
for z in range(0, 3):
    print(z)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0232] سطر 2:5 - متغير الحلقة 'ع' معرّف سابقاً بالنوع 'نص' ولا يمكن أن يأخذ عناصر من النوع 'عدد64'
   2 | لكل ع في مدى(0, 3):
     |     ^
  تلميح: اختر اسماً آخر لمتغير الحلقة.
```

### هيكل يحوي نفسه

```ميم
struct node:
    value i64
    next node
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0166] سطر 3:12 - الهيكل 'عقدة' يحوي نفسه بالقيمة في الحقل 'التالي' (حجمه يصير لا نهائياً)
   3 |     التالي عقدة
     |            ^~~~
  تلميح: للإشارة إلى هيكل من النوع نفسه استخدم مؤشر[عقدة]، ولعدة عناصر منه قائمة[عقدة].
```

### دمج على غير قائمة نصوص

```ميم
print(join([1, 2], ","))
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0171] سطر 1:10 - الوسيط رقم 1 لـ 'دمج' يجب أن يكون قائمة نصوص لكن وُجد النوع 'قائمة[عدد64]'
   1 | اطبع(دمج([1, 2], ","))
     |          ^
  تلميح: حوّل العناصر إلى نصوص أولاً بـ نص() وأضفها إلى قائمة نصوص.
```

### اضف على غير قائمة

```ميم
n = "نص"
append(n, "س")
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0042] سطر 2:1 - 'اضف' تعمل مع القوائم فقط لكن 'ن' من النوع 'نص'
   2 | اضف(ن, "س")
     | ^
```

### خطوة مدى صفر

```ميم
for z in range(0, 10, 0):
    print(z)
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0192] سطر 1:21 - خطوة 'مدى' لا يمكن أن تكون صفراً
   1 | لكل ع في مدى(0, 10, 0):
     |                     ^
  تلميح: استخدم خطوة موجبة للعدّ تصاعدياً أو سالبة للعدّ تنازلياً.
```

### أمر في موضع قيمة

```ميم
x = print("ا")
```

```خطأ
رمز الخروج: 2
--- stdout ---
--- stderr ---

[خطأ دلالي E0068] سطر 1:5 - 'اطبع' أمر وليست دالة تُرجع قيمة
   1 | س = اطبع("ا")
     |     ^~~~
  تلميح: استخدمها كجملة مستقلة فقط.
```


## لفظي

| المعرّف | الرسالة | رمز الخروج | المصدر | مثال يسببها |
|---|---|---|---|---|
| `E0001` | '\u…' نصف زوج بديل (surrogate) لا حرف | 2 | `lexer.py (unescape)` | — |
| `E0002` | الرمز '…' غير مدعوم | 2 | `lexer.py (tokenize)` | `tests/programs/errors/lexical_rmz_not_supported.meem` |
| `E0003` | الرمز المفرد يجب أن يحتوي على حرف واحد فقط | 2 | `lexer.py (tokenize)` | — |
| `E0004` | الصيغة '\…' تتطلب … ست عشرية بعدها | 2 | `lexer.py (unescape)` | `tests/programs/errors/lexical_form_numeric.meem` |
| `E0005` | العامل '..' أُلغي من اللغة: استخدم "+" بين نصين، أو الفاصلة داخل اطبع | 2 | `lexer.py (tokenize)` | `tests/programs/errors/colon_cancelled.meem` |
| `E0006` | المسافة البادئة (…) لا تطابق أي مستوى سابق | 2 | `lexer.py (tokenize)` | `tests/programs/errors/lexical_space_prefix.meem` |
| `E0007` | علامة تنصيص مزدوجة غير مغلقة | 2 | `lexer.py (tokenize)` | `tests/programs/errors/lexical_text_not_closed.meem` |
| `E0008` | علامة تنصيص مفردة غير مغلقة | 2 | `lexer.py (tokenize)` | — |
| `E0384` | الملف … ليس بترميز UTF-8 (بايت غير صالح 0x… عند الموضع …) | 2 | `main.py (decode_source)` | `tests/programs/safety/encoding_not_valid.meem` |
| `E0432` | '...' (عدد وسائط متغير) غير مدعوم: لا دوال متغيرة الوسائط في ميم ولا في تصريح «خارجي» | 2 | `lexer.py (tokenize)` | `tests/programs/errors/lexical_three_points.meem` |
| `E0434` | القوس '…' فُتح في السطر … ولم يُغلق | 2 | `lexer.py (tokenize)` | `tests/programs/errors/bracket_not_closes.meem` |
| `E0475` | الحرفية … '…' ناقصة أو فيها ما ليس من أرقامها | 2 | `lexer.py (tokenize)` | `tests/programs/errors/literal_hex_missing.meem` |

## نحوي

| المعرّف | الرسالة | رمز الخروج | المصدر | مثال يسببها |
|---|---|---|---|---|
| `E0009` | 'اخطاء:' بحاجة إلى اسم خطأ واحد على الأقل في سطر تالٍ | 2 | `parser.py (_parse_statement)` | — |
| `E0010` | 'والا' لا تتسلسل: عالج الخطأ مرة واحدة | 2 | `parser.py (parse_catch)` | — |
| `E0011` | اسم خطأ واحد في كل سطر | 2 | `parser.py (_parse_statement)` | — |
| `E0012` | التعبير أعقد مما يدعمه المجمّع (أكثر من … مستوى من الأقواس أو العمليات المتتالية) | 2 | `parser.py (too_complex)` | `tests/programs/safety/brackets_deeper_from_limit.meem` |
| `E0013` | التعداد '…' بحاجة إلى عضو واحد على الأقل في سطر تالٍ | 2 | `parser.py (_parse_statement)` | — |
| `E0014` | الدالة الخارجية تصريح بلا جسم: لا ':' بعدها | 2 | `parser.py (_parse_statement)` | `tests/programs/errors/syntax_kharjy.meem` |
| `E0015` | الدوال المتداخلة غير مدعومة: تعريف دالة داخل الدالة '…' | 2 | `parser.py (_parse_statement)` | `tests/programs/errors/fn_inside_fn.meem` |
| `E0016` | الطرف الأيسر من '=' لا يمكن الإسناد إليه | 2 | `parser.py (_parse_statement)` | — |
| `E0017` | الطرف الأيسر من '…' لا يمكن التعديل عليه | 2 | `parser.py (_parse_statement)` | `tests/programs/errors/syntax_builtin.meem` |
| `E0018` | القيم المسمّاة (اسم = قيمة) لإنشاء الهياكل فقط، لا لاستدعاء مؤشر دالة | 2 | `parser.py (parse_primary)` | — |
| `E0019` | انتهى السطر بشكل مفاجئ: متوقع … | 2 | `parser.py (consume)` | `tests/programs/errors/syntax_multi.meem` |
| `E0020` | انتهى الملف قبل اكتمال التعبير: متوقع قيمة أو تعبير | 2 | `parser.py (parse_primary)` | — |
| `E0021` | انتهى الملف قبل اكتمال الجملة: متوقع … | 2 | `parser.py (consume)` | — |
| `E0022` | بعد 'خاتمه' جملة بسيطة واحدة: استدعاء دالة أو إسناد | 2 | `parser.py (_parse_statement)` | `tests/programs/errors/khatmh_akhtaa.meem` |
| `E0023` | تداخل الكتل أعمق مما يدعمه المجمّع (أكثر من … مستوى) | 2 | `parser.py (parse_block)` | `tests/programs/safety/blocks_deeper_from_limit.meem` |
| `E0024` | تعبير غير مكتمل: متوقع قيمة لكن وُجد … | 2 | `parser.py (parse_primary)` | `tests/programs/errors/syntax_multi.meem` |
| `E0025` | تعريف حقل غير صالح داخل الهيكل | 2 | `parser.py (parse_struct_field)` | — |
| `E0026` | رمز غير صالح في هذا الموضع: … | 2 | `parser.py (parse_primary)` | — |
| `E0027` | رمز غير متوقع … بعد نهاية الجملة | 2 | `parser.py (parse_statement)` | — |
| `E0028` | عضو واحد في كل سطر: الاسم أو الاسم(حقل نوع) أو الاسم = قيمة | 2 | `parser.py (_parse_statement)` | — |
| `E0029` | متوقع 'حاله' داخل كتلة 'حالات' لكن وُجد … | 2 | `parser.py (_parse_statement)` | — |
| `E0030` | متوقع استدعاء أو إسناد بعد 'خاتمه' | 2 | `parser.py (_parse_statement)` | `tests/programs/errors/khatmh_akhtaa.meem` |
| `E0031` | متوقع اسم الدالة في C بين علامتي اقتباس بعد 'باسم' | 2 | `parser.py (_parse_statement)` | `tests/programs/errors/syntax_kharjy3.meem` |
| `E0032` | متوقع اسم وحدة أو مسار ملف بعد 'استورد' | 2 | `parser.py (_parse_statement)` | — |
| `E0033` | متوقع تعبير بعد '…' | 2 | `parser.py (parse_unary)` | — |
| `E0034` | متوقع قيمة بديلة أو «اسم:» بعد 'والا' | 2 | `parser.py (parse_catch)` | — |
| `E0035` | متوقع … لكن وُجد … | 2 | `parser.py (consume)` | `tests/programs/errors/bracket_no_matches.meem` |
| `E0036` | … بحاجة إلى جسم (كتلة) بعد النقطتين | 2 | `parser.py (_parse_block)` | — |
| `E0385` | البرنامج أعقد مما يدعمه المجمّع (تداخل عميق جداً في التعابير أو الكتل) | 2 | `main.py (too_deep_error)` | — |
| `E0386` | فاصلة زائدة في وسائط '…': لا توجد قيمة بعدها | 2 | `parser.py (extra_comma_error)` | `tests/programs/errors/syntax_comma_trailing.meem` |
| `E0387` | فاصلة زائدة في وسائط '…': لا توجد قيمة قبلها | 2 | `parser.py (extra_comma_error)` | `tests/programs/errors/syntax_comma_trailing.meem` |
| `E0433` | '…' كلمة محجوزة ولا تكون اسماً | 2 | `parser.py (check_name)` | `tests/programs/errors/word_reserved_name.meem` |
| `E0442` | '؟' مرة واحدة: النوع الاختياري لا يكون اختيارياً مرة أخرى | 2 | `parser.py (parse_type)` | — |
| `E0448` | 'بسبب' قبل 'مع': خطأ.اسم بسبب خ مع القيم | 2 | `parser.py (parse_error_context)` | `tests/programs/errors/context_akhtaa_order.meem` |
| `E0474` | '…' اسم دالة مدمجة ولا يكون اسم متغير أو معامل | 2 | `parser.py (binding)` | `tests/programs/errors/name_builtin_as_param.meem` |
| `E0479` | الهيكل المبهم بلا حقول لا يكون معبّأ | 2 | `parser.py (_parse_statement)` | — |
| `E0483` | قيمة عضو التعداد '…' عدد صحيح حرفي | 2 | `parser.py (_parse_statement)` | — |
| `E0484` | الصف حقلان فأكثر | 2 | `parser.py (parse_tuple_type)` | `tests/programs/errors/row_with_field_one.meem` |
| `E0485` | الحقل '…' مكرر في الصف | 2 | `parser.py (parse_tuple_type)` | — |
| `E0505` | متوقع ',' أو ']' بعد اسم معامل النوع | 2 | `parser.py (parse_type_params)` | `tests/programs/errors/generic_akhtaa.meem` |
| `E0511` | هيكل_سي '…' لا يكون معمَّماً | 2 | `parser.py (_parse_statement)` | `tests/programs/errors/hykl_c_generic.meem` |
| `E0515` | الدالة الخارجية '…' لا تكون معمَّمة | 2 | `parser.py (_parse_statement)` | `tests/programs/errors/kharjy_generic.meem` |
| `E0525` | السمة '…' لها معامل نوع واحد | 2 | `parser.py (_parse_statement)` | — |
| `E0526` | السمة '…' بحاجة إلى توقيع دالة في سطر تالٍ | 2 | `parser.py (_parse_statement)` | — |
| `E0527` | أسطر السمة تواقيع دوال بلا جسم | 2 | `parser.py (_parse_statement)` | — |
| `E0528` | توقيع واحد في كل سطر، بلا ':' ولا جسم | 2 | `parser.py (_parse_statement)` | — |
| `E0529` | السمة '…' بلا تواقيع | 2 | `parser.py (_parse_statement)` | — |
| `E0530` | هيكل_سي '…' لا يحقق سمات | 2 | `parser.py (_parse_statement)` | — |

## دلالي

| المعرّف | الرسالة | رمز الخروج | المصدر | مثال يسببها |
|---|---|---|---|---|
| `E0037` | '+' على نصين غير ثابتين يحجز من الافتراضي | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | — |
| `E0038` | '+=' على نص يحجز من الافتراضي | 2 | `semantic_analyzer.py (visit_AugAssignNode)` | — |
| `E0039` | 'اخطاء:' في المستوى الأعلى من الملف فقط | 2 | `semantic_analyzer.py (visit_ErrorSetNode)` | — |
| `E0040` | 'ارجع' لا يمكن استخدامها خارج دالة | 2 | `semantic_analyzer.py (visit_ReturnNode)` | `tests/programs/errors/semantic_functions_and_structs.meem` |
| `E0041` | 'اضف' تعمل مع القوائم فقط لكن وُجد النوع '…' | 2 | `builtin_funcs.py (emit)` | — |
| `E0042` | 'اضف' تعمل مع القوائم فقط لكن … من النوع '…' | 2 | `builtin_funcs.py (check)` | `tests/programs/errors/semantic_builtin.meem` |
| `E0043` | 'الافتراضي' مذكور | 2 | `semantic_analyzer.py (visit_VarNode)` | — |
| `E0044` | 'بلا_افتراضي' ترويسة تُكتب في أول الملف قبل أي جملة | 2 | `semantic_analyzer.py (visit_NoDefaultNode)` | `tests/programs/errors/no_default_akhtaa.meem` |
| `E0045` | 'بلا_فحص' تسبق إسناداً إلى عنصر: بلا_فحص حاوية[فهرس] = قيمة | 2 | `semantic_analyzer.py (analyze_statement)` | — |
| `E0046` | 'بلا_فحص' تسبق فهرسة أو تحويلاً إلى نوع ثابت الحجم: بلا_فحص حاوية[فهرس]، بلا_فحص عدد8(س) | 2 | `semantic_analyzer.py (visit_UncheckedNode)` | `tests/programs/errors/layer_low_akhtaa.meem` |
| `E0047` | 'تجاوز' لا يمكن استخدامها خارج حلقة | 2 | `semantic_analyzer.py (visit_ContinueNode)` | — |
| `E0048` | 'تعداد' في المستوى الأعلى من الملف فقط | 2 | `semantic_analyzer.py (visit_EnumDefNode)` | — |
| `E0049` | 'توقف' لا يمكن استخدامها خارج حلقة | 2 | `semantic_analyzer.py (visit_BreakNode)` | `tests/programs/errors/semantic_multi.meem` |
| `E0050` | 'جديد' بلا مخصص تحجز من الافتراضي | 2 | `semantic_analyzer.py (analyze_new)` | — |
| `E0051` | 'جرّب' على تعبير لا يفشل (نوعه '…') | 2 | `semantic_analyzer.py (visit_TryNode)` | `tests/programs/errors/akhtaa_misuse_use.meem` |
| `E0052` | 'جرّب' في الدالة '…' التي لا ترجع خطأ (نوعها '…') | 2 | `semantic_analyzer.py (visit_TryNode)` | `tests/programs/errors/khatmh_wala_akhtaa.meem` |
| `E0053` | 'خاتمه_عند_خطأ' في الدالة '…' التي لا ترجع خطأ | 2 | `semantic_analyzer.py (visit_DeferNode)` | — |
| `E0054` | 'رتب' على قائمة عناصرها '…' غير مدعومة | 2 | `collection_builtins.py (check)` | `tests/programs/errors/functions_main_akhtaa.meem` |
| `E0055` | 'شريحة' تأخذ مؤشراً إلى كتلة لكن وُجد '…' | 2 | `lowlevel.py (check)` | `tests/programs/errors/layer_low_akhtaa.meem` |
| `E0056` | 'شريحة_خام' تأخذ مؤشر_خام لكن وُجد '…' | 2 | `lowlevel.py (check)` | — |
| `E0057` | 'عام' تُستخدم داخل الدوال فقط | 2 | `semantic_analyzer.py (visit_GlobalDeclNode)` | `tests/programs/errors/semantic_batch_a.meem` |
| `E0058` | 'قائمة_من' تأخذ قائمة لا '…' | 2 | `builtin_funcs.py (check)` | `tests/programs/errors/boxes_with_allocator_akhtaa.meem` |
| `E0059` | 'قطعة' تأخذ شريحة لكن وُجد '…' | 2 | `lowlevel.py (check)` | `tests/programs/errors/layer_low_akhtaa.meem` |
| `E0060` | 'مخزن_ثابت' يأخذ شريحة[بايت] لا '…' | 2 | `allocators.py (check)` | `tests/programs/errors/layer_low_akhtaa.meem` |
| `E0061` | 'مدى' تُستخدم فقط في رأس حلقة 'لكل' | 2 | `builtin_funcs.py (emit)` | `tests/programs/errors/semantic_builtin.meem` |
| `E0062` | 'من_نص_سي' تأخذ نص_سي (مؤشر[طبيعي8]) لكن وُجد '…' | 2 | `lowlevel.py (check)` | `tests/programs/errors/text_c_akhtaa.meem` |
| `E0063` | 'نسخ' تعمل مع القوائم والقواميس والهياكل والمصفوفات والنصوص لكن وُجد النوع '…' | 2 | `builtin_funcs.py (check)` | `tests/programs/errors/boxes_with_allocator_akhtaa.meem` |
| `E0064` | 'نسخ' لا تعمل مع النوع '…' | 2 | `builtin_funcs.py (emit)` | — |
| `E0065` | 'نص_سي' تأخذ نصاً لكن وُجد '…' | 2 | `lowlevel.py (check)` | `tests/programs/errors/text_c_akhtaa.meem` |
| `E0066` | 'والا قيمة' على تعبير '!فراغ' لا ناتج له | 2 | `semantic_analyzer.py (visit_CatchNode)` | — |
| `E0067` | 'والا' بعد تعبير لا يفشل ولا يكون لاشيء (نوعه '…') | 2 | `semantic_analyzer.py (visit_CatchNode)` | `tests/programs/errors/akhtaa_misuse_use.meem` |
| `E0068` | '…' أمر وليست دالة تُرجع قيمة | 2 | `semantic_analyzer.py (analyze_value)` | `tests/programs/errors/semantic_atba_wsayt.meem` |
| `E0069` | '…' اسم دالة وليس متغيراً | 2 | `semantic_analyzer.py (undefined_name_error)` | — |
| `E0070` | '…' اسم هيكل وليس متغيراً | 2 | `semantic_analyzer.py (undefined_name_error)` | — |
| `E0071` | '…' اسم وحدة قياسية، وفي المشروع ملف بالاسم نفسه: … | 2 | `modules.py (locate)` | — |
| `E0072` | '…' بلا مخصص تحجز من الافتراضي (أو تحرر إليه) | 2 | `semantic_analyzer.py (analyze_builtin)` | — |
| `E0073` | '…' تأخذ … لكن وُجد النوع '…' | 2 | `collection_builtins.py (_check_container_search)` | `tests/programs/errors/functions_main_akhtaa.meem` |
| `E0074` | '…' تتطلب مؤشراً لكن الوسيط من النوع '…' | 2 | `builtin_funcs.py (_require_pointer)` | `tests/programs/errors/semantic_kharjy.meem` |
| `E0075` | '…' تحوّل عدداً لا '…' | 2 | `lowlevel.py (check)` | `tests/programs/errors/semantic_builtin.meem` |
| `E0076` | '…' تعمل مع القوائم لكن وُجد النوع '…' | 2 | `collection_builtins.py (_require_list)` | `tests/programs/errors/semantic_rtb_b.meem` |
| `E0077` | '…' تعمل مع القواميس فقط لكن وُجد النوع '…' | 2 | `builtin_funcs.py (_check_dict_and_key)` | `tests/programs/errors/semantic_builtin.meem` |
| `E0078` | '…' تعمل مع القواميس لكن وُجد النوع '…' | 2 | `collection_builtins.py (check)` | `tests/programs/errors/functions_main_akhtaa.meem` |
| `E0079` | '…' تُستخدم فقط في رأس حلقة 'لكل' | 2 | `semantic_analyzer.py (analyze_builtin)` | — |
| `E0080` | '…' خاص بالوحدة '…' (معرَّف فيها بـ 'خاص') | 2 | `modules.py (qualified)` | `tests/programs/errors/semantic_ryadyat.meem` |
| `E0081` | '…' على قائمة عناصرها '…' غير مدعومة | 2 | `collection_builtins.py (_check_container_search)` | `tests/programs/errors/functions_main_akhtaa.meem` |
| `E0082` | '…' ليست وحدة مستوردة في هذا الملف | 2 | `semantic_analyzer.py (visit_CallExprNode)` | `tests/programs/errors/semantic_call_expression.meem` |
| `E0083` | '…' متغير خاص بالوحدة '…' | 2 | `modules.py (qualified)` | `tests/programs/multi/v11b_private_name_khta.meem` |
| `E0084` | '…' متغير عام، ولا يمكن تعديله داخل الدالة '…' دون التصريح بذلك | 2 | `semantic_analyzer.py (global_write_error)` | `tests/programs/errors/semantic_batch_a.meem` |
| `E0085` | '…' متغير من النوع '…': لا يحمل الخطأ | 2 | `semantic_analyzer.py (visit_CatchNode)` | — |
| `E0086` | '…' متغير وليس دالة | 2 | `semantic_analyzer.py (visit_FuncCallNode)` | — |
| `E0087` | '…' معرّف محلياً في الدالة قبل التصريح بأنه عام | 2 | `semantic_analyzer.py (visit_GlobalDeclNode)` | `tests/programs/errors/semantic_batch_a.meem` |
| `E0088` | '…' من النوع '…' وليس دالة تُستدعى | 2 | `semantic_analyzer.py (visit_CallExprNode)` | `tests/programs/errors/semantic_call_expression.meem` |
| `E0089` | '…' من النوع '…' … لكن … | 2 | `semantic_analyzer.py (analyze_indirect_call)` | `tests/programs/errors/semantic_call_expression.meem` |
| `E0090` | '…' وحدة مستوردة وليست قيمة | 2 | `semantic_analyzer.py (undefined_name_error)` | `tests/programs/multi/v18c_module_as_value.meem` |
| `E0091` | '…' … لكن … | 2 | `semantic_analyzer.py (analyze_builtin)` | `tests/programs/errors/semantic_ptrs.meem` |
| `E0092` | '…(...)' تأخذ رقم العضو وحده | 2 | `semantic_analyzer.py (visit_FuncCallNode)` | — |
| `E0093` | '…(...)' تأخذ عدداً (رقم العضو من 0) لا '…' | 2 | `semantic_analyzer.py (visit_FuncCallNode)` | `tests/programs/errors/tadad_akhtaa.meem` |
| `E0094` | '….…' ثابت وليس دالة | 2 | `modules.py (qualified)` | — |
| `E0095` | '….…' دالة أو هيكل وليس ثابتاً | 2 | `modules.py (qualified)` | `tests/programs/multi/v18b_akhtaa_name_qualified.meem` |
| `E0096` | اسم المعامل '…' مكرر في الدالة '…' | 2 | `semantic_analyzer.py (visit_FuncDefNode)` | `tests/programs/errors/semantic_kharjy.meem` |
| `E0097` | الاسم '…' مستخدم لهيكل بالفعل | 2 | `semantic_analyzer.py (visit_FuncDefNode)` | — |
| `E0098` | الاسم '…' مستعمل لوحدتين مستوردتين في هذا الملف | 2 | `modules.py (load_module)` | `tests/programs/multi/v18_akhtaa_import.meem` |
| `E0099` | الاسم '…' معرَّف بالفعل | 2 | `semantic_analyzer.py (visit_ExternFuncNode)` | `tests/programs/errors/semantic_kharjy.meem` |
| `E0100` | الاسم '…' معرَّف في أكثر من ملف مستورد: … | 2 | `semantic_analyzer.py (imported_constant)` | `tests/programs/multi/v12b_structs_khta.meem` |
| `E0101` | الاسم '…' معرَّف هيكلاً بالفعل | 2 | `semantic_analyzer.py (visit_EnumDefNode)` | — |
| `E0102` | التعداد '…' لا عضو فيه باسم '…' | 2 | `semantic_analyzer.py (analyze_generic_enum_ctor)` | `tests/programs/errors/tadad_akhtaa.meem` |
| `E0103` | التعداد '…' معرَّف بالفعل (السطر …) | 2 | `semantic_analyzer.py (visit_EnumDefNode)` | — |
| `E0104` | التعداد '…' معرَّف في أكثر من ملف مستورد: … | 2 | `modules.py (enum_name)` | `tests/programs/multi/v25b_tadad_imported_khta.meem` |
| `E0105` | الثابت '…' غير معرَّف في وحدته | 2 | `semantic_analyzer.py (visit_VarNode)` | — |
| `E0106` | الحقل '…' بلا قيمة افتراضية ويأتي بعد الحقل '…' الذي له قيمة افتراضية | 2 | `semantic_analyzer.py (visit_StructDefNode)` | `tests/programs/errors/field_required_after_default.meem` |
| `E0107` | الحقل '…' في هيكل_سي '…' بلا نوع | 2 | `semantic_analyzer.py (visit_StructDefNode)` | `tests/programs/errors/hykl_c_akhtaa.meem` |
| `E0108` | الحقل '…' في هيكل_سي '…' من النوع '…': لا تخطيط له في C | 2 | `semantic_analyzer.py (check_c_field)` | `tests/programs/errors/hykl_c_akhtaa.meem` |
| `E0109` | الحقل '…' مكرر في الهيكل '…' | 2 | `semantic_analyzer.py (visit_StructDefNode)` | — |
| `E0110` | الحقل '…' من الهيكل '…' بلا قيمة افتراضية ويجب تمرير قيمته | 2 | `semantic_analyzer.py (analyze_struct_init)` | `tests/programs/errors/field_required_left.meem` |
| `E0111` | الخطأ '…' غير معرَّف | 2 | `semantic_analyzer.py (visit_ErrorValueNode)` | `tests/programs/errors/akhtaa_misuse_use.meem` |
| `E0112` | الخطأ '…' مكرر في 'اخطاء:' | 2 | `semantic_analyzer.py (visit_ErrorSetNode)` | `tests/programs/errors/akhtaa_misuse_use.meem` |
| `E0113` | الخطأ '…' من المجموعة القياسية: لا يُعرَّف | 2 | `semantic_analyzer.py (visit_ErrorSetNode)` | `tests/programs/errors/akhtaa_misuse_use.meem` |
| `E0114` | الدالة '…' ترجع '!فراغ': ارجع وحدها أو ارجع خطأ.اسم | 2 | `semantic_analyzer.py (fallible_return)` | — |
| `E0115` | الدالة '…' ترجع '!…': ارجع قيمة أو خطأ | 2 | `semantic_analyzer.py (fallible_return)` | — |
| `E0117` | الدالة '…' تُرجع '…' في موضع و '…' في موضع آخر | 2 | `semantic_analyzer.py (check_container_return)` | `tests/programs/errors/semantic_batch_a.meem` |
| `E0118` | الدالة '…' غير معرفة | 2 | `semantic_analyzer.py (visit_FuncCallNode)` | — |
| `E0119` | الدالة '…' لا تُؤخذ قيمة: أنواع معاملاتها أو إرجاعها غير محددة بالكامل | 2 | `semantic_analyzer.py (function_value)` | `tests/programs/errors/fn_shared_value.meem` |
| `E0120` | الدالة '…' معلنة بنوع الإرجاع '…' لكنها لا تُرجع أي قيمة | 2 | `semantic_analyzer.py (instantiate)` | `tests/programs/errors/semantic_batch_a.meem` |
| `E0121` | الدالة '…' من نوع 'فراغ' ولا تُرجع قيمة يمكن استخدامها | 2 | `semantic_analyzer.py (analyze_value)` | — |
| `E0122` | الدالة '…' من نوع 'فراغ' ولا يمكنها إرجاع قيمة | 2 | `semantic_analyzer.py (visit_ReturnNode)` | — |
| `E0123` | الدالة '…' يجب أن تُرجع قيمة من النوع '…' | 2 | `semantic_analyzer.py (visit_ReturnNode)` | — |
| `E0124` | الدالة '…' … لكن … | 2 | `semantic_analyzer.py (analyze_extern_call)` | `tests/programs/errors/semantic_kharjy.meem` |
| `E0125` | الدالة أو الهيكل '…' غير معرّف | 2 | `semantic_analyzer.py (visit_FuncCallNode)` | `tests/programs/errors/semantic_functions_and_structs.meem` |
| `E0126` | الدالة الخارجية '…' لا تُؤخذ قيمة | 2 | `semantic_analyzer.py (function_value)` | `tests/programs/errors/ptr_dalh_akhtaa.meem` |
| `E0127` | الطرف الأيسر من '…' لا يمكن الإسناد إليه: نتيجة استدعاء '…' ليست موضعاً | 2 | `semantic_analyzer.py (require_deref_target)` | `tests/programs/errors/semantic_ptrs.meem` |
| `E0128` | العدد كبير جداً | 2 | `semantic_analyzer.py (visit_NumberNode)` | — |
| `E0129` | العضو '…' مكرر في التعداد '…' | 2 | `semantic_analyzer.py (visit_EnumDefNode)` | `tests/programs/errors/tadad_akhtaa.meem` |
| `E0130` | العملية '…' غير مدعومة للأنواع '…' و '…' | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | `tests/programs/errors/semantic_kharjy.meem` |
| `E0131` | الفرع الافتراضي 'حاله _' مكرر | 2 | `semantic_analyzer.py (visit_SwitchNode)` | — |
| `E0132` | الفهرس يجب أن يكون عدداً صحيحاً لكن وُجد '…' | 2 | `semantic_analyzer.py (index_low_level)` | — |
| `E0133` | الفهرس … خارج حدود المصفوفة (الحجم …) | 2 | `semantic_analyzer.py (_check_array_bounds)` | — |
| `E0134` | القسمة على صفر | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | `tests/programs/errors/semantic_batch_a.meem` |
| `E0135` | القيم المسمّاة (اسم = قيمة) لإنشاء الهياكل فقط، و '…' ليس هيكلاً | 2 | `semantic_analyzer.py (visit_FuncCallNode)` | `tests/programs/errors/semantic_kharjy.meem` |
| `E0136` | القيمة من النوع '…' والقائمة عناصرها '…' | 2 | `collection_builtins.py (_check_container_search)` | — |
| `E0137` | المؤشر من النوع '…' لا يملك حقولاً | 2 | `semantic_analyzer.py (_struct_field)` | `tests/programs/errors/semantic_ptrs.meem` |
| `E0138` | المتغير '…' غير معرف في هذا النطاق | 2 | `semantic_analyzer.py (undefined_name_error)` | `tests/programs/errors/semantic_atba_wsayt.meem` |
| `E0139` | المتغير '…' غير معرّف: الإسناد في 'خاتمه' لا يعرّف متغيراً جديداً | 2 | `semantic_analyzer.py (visit_DeferNode)` | `tests/programs/errors/khatmh_variable_jdyd.meem` |
| `E0140` | المتغير '…' معرّف سابقاً بنوع '…' ولا يمكن إعادة تعريفه بنوع '…' | 2 | `semantic_analyzer.py (visit_AssignNode)` | — |
| `E0141` | المتغير أو الثابت '…' معرف بالفعل في هذا النطاق | 2 | `semantic_analyzer.py (visit_ConstAssignNode)` | — |
| `E0142` | المصفوفات تتطلب عنصراً واحداً على الأقل | 2 | `semantic_analyzer.py (visit_ArrayNode)` | — |
| `E0143` | المصفوفة مصرّح بأن حجمها … لكن في القيمة … | 2 | `semantic_analyzer.py (list_literal)` | `tests/programs/errors/semantic_types.meem` |
| `E0144` | المعامل '…' في الدالة الخارجية '…' دالة تستدعيها C: مرّر اسم دالة معرَّفة مباشرة | 2 | `semantic_analyzer.py (analyze_extern_call)` | `tests/programs/errors/ptr_dalh_akhtaa.meem` |
| `E0145` | المعامل المنطقي '…' يتطلب قيماً منطقية لكن وُجد النوع '…' | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | — |
| `E0146` | المقارنة '…' غير مدعومة للنوع '…' | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | `tests/programs/errors/tadad_akhtaa.meem` |
| `E0147` | المقارنة المباشرة للقوائم والمصفوفات والقواميس والهياكل غير مدعومة | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | — |
| `E0148` | الملف المستورد '…' ليس بترميز UTF-8 | 2 | `modules.py (resolve_import)` | — |
| `E0149` | الملف المستورد غير موجود: … | 2 | `modules.py (locate)` | `tests/programs/multi/v18_akhtaa_import.meem` |
| `E0150` | الموضع في '…' عدد صحيح لا '…' | 2 | `collection_builtins.py (_require_index)` | `tests/programs/errors/functions_main_akhtaa.meem` |
| `E0151` | النوع 'شريحة' يتطلب نوع عناصرها | 2 | `semantic_analyzer.py (resolve_declared)` | — |
| `E0152` | النوع 'مؤشر' يتطلب نوع ما يشير إليه | 2 | `semantic_analyzer.py (resolve_declared)` | `tests/programs/errors/semantic_ptrs.meem` |
| `E0153` | النوع '…' غير محدد بالكامل أو لا يصلح هنا | 2 | `semantic_analyzer.py (type_argument)` | — |
| `E0154` | النوع '…' في دالة تُمرَّر إلى C غير مدعوم | 2 | `semantic_analyzer.py (c_type)` | `tests/programs/errors/ptr_dalh_akhtaa.meem` |
| `E0155` | النوع '…' في … للدالة الخارجية '…': … | 2 | `semantic_analyzer.py (c_type)` | `tests/programs/errors/semantic_kharjy.meem` |
| `E0156` | النوع '…' لا يأخذ أنواع عناصر بين قوسين | 2 | `semantic_analyzer.py (resolve_container_type)` | `tests/programs/errors/semantic_types.meem` |
| `E0157` | النوع '…' لا يدعم الفهرسة | 2 | `semantic_analyzer.py (_index_container_error)` | `tests/programs/errors/semantic_texts_and_copy.meem` |
| `E0158` | النوع '…' لا يملك حقولاً | 2 | `semantic_analyzer.py (_struct_field)` | `tests/programs/errors/semantic_did_you_mean.meem` |
| `E0159` | النوع '…' نوع إرجاع دالة فقط | 2 | `semantic_analyzer.py (resolve_declared)` | `tests/programs/errors/akhtaa_misuse_use.meem` |
| `E0161` | الهيكل '…' غير معرّف | 2 | `semantic_analyzer.py (visit_StructInitNode)` | — |
| `E0162` | الهيكل '…' لا يملك حقلاً باسم '…' | 2 | `semantic_analyzer.py (_struct_field)` | `tests/programs/errors/semantic_functions_and_structs.meem` |
| `E0163` | الهيكل '…' معرَّف بعد '…' ولا يُحتوى بالقيمة قبل تعريفه | 2 | `semantic_analyzer.py (check_field_references)` | `tests/programs/errors/semantic_structs_nominal.meem` |
| `E0164` | الهيكل '…' معرَّف في أكثر من ملف مستورد: … | 2 | `modules.py (type_name)` | `tests/programs/multi/v12b_structs_khta.meem` |
| `E0165` | الهيكل '…' معرّف بالفعل (السطر …) | 2 | `semantic_analyzer.py (visit_StructDefNode)` | `tests/programs/errors/semantic_structs_nominal.meem` |
| `E0166` | الهيكل '…' يحوي نفسه بالقيمة في الحقل '…' (حجمه يصير لا نهائياً) | 2 | `semantic_analyzer.py (check_field_references)` | `tests/programs/errors/semantic_structs_nominal.meem` |
| `E0167` | الوحدة '…' غير موجودة | 2 | `modules.py (locate)` | `tests/programs/multi/v18_akhtaa_import.meem` |
| `E0168` | الوحدة '…' لا تحوي '…' | 2 | `modules.py (qualified)` | `tests/programs/errors/semantic_ryadyat.meem` |
| `E0169` | الوحدة '…' لا تحوي هيكلاً باسم '…' | 2 | `modules.py (type_expr)` | `tests/programs/multi/v12b_structs_khta.meem` |
| `E0170` | الوحدة '…' ممنوعة بالخيار --no-system | 2 | `semantic_analyzer.py (check_system_imports)` | — |
| `E0171` | الوسيط رقم 1 لـ 'دمج' يجب أن يكون قائمة نصوص لكن وُجد النوع '…' | 2 | `builtin_funcs.py (check)` | `tests/programs/errors/semantic_texts_and_copy.meem` |
| `E0172` | الوسيط رقم … لـ 'دمج_نصوص' من النوع '…' ولا يُدمج في نص | 2 | `builtin_funcs.py (check)` | `tests/programs/errors/texts_with_allocator_akhtaa.meem` |
| `E0173` | الوسيط رقم … لـ '…' لا يمكن طباعته: … | 2 | `semantic_analyzer.py (analyze_joined_arg)` | `tests/programs/errors/semantic_atba_wsayt.meem` |
| `E0174` | الوسيط رقم … لـ '…' من النوع '…' ولا يمكن وضعه في رسالة | 2 | `builtin_funcs.py (check)` | `tests/programs/errors/semantic_atba_wsayt.meem` |
| `E0175` | الوسيط رقم … لـ '…' يجب أن يكون '…' لا '…' | 2 | `std_intrinsics.py (_expect)` | — |
| `E0176` | الوسيط رقم … لـ '…' يجب أن يكون من النوع '…' لكن مُرّر '…' | 2 | `semantic_analyzer.py (analyze_indirect_call)` | `tests/programs/errors/semantic_call_expression.meem` |
| `E0177` | الوسيط رقم … لـ '…' يجب أن يكون نصاً لكن وُجد النوع '…' | 2 | `collection_builtins.py (_require_text)` | `tests/programs/errors/semantic_texts_and_copy.meem` |
| `E0178` | الوسيط رقم … لـ '…' يجب أن يكون … لكن وُجد النوع '…' | 2 | `builtin_funcs.py (_require)` | `tests/programs/errors/semantic_texts_and_copy.meem` |
| `E0179` | الوسيط للمعامل '…' في الدالة '…' يجب أن يكون من النوع '…' لكن مُرّر '…' | 2 | `semantic_analyzer.py (analyze_call)` | `tests/programs/errors/semantic_types.meem` |
| `E0180` | الوسيط للمعامل '…' في الدالة الخارجية '…' يجب أن يكون من النوع '…' (…) لكن مُرّر '…' | 2 | `semantic_analyzer.py (analyze_extern_call)` | `tests/programs/errors/semantic_kharjy.meem` |
| `E0181` | الوسيط هنا نوع مكتوب (عدد64، بايت، اسم هيكل، مؤشر[...]، شريحة[...]) لا قيمة | 2 | `semantic_analyzer.py (written)` | — |
| `E0182` | تصريح 'خارجي' في المستوى الأعلى من الملف فقط، لا داخل دالة | 2 | `semantic_analyzer.py (visit_ExternFuncNode)` | `tests/programs/errors/semantic_kharjy.meem` |
| `E0183` | تصريح 'خارجي' ممنوع بالخيار --no-ffi | 2 | `semantic_analyzer.py (visit_ExternFuncNode)` | `tests/programs/extern/PermissionDenied.meem` |
| `E0184` | تعذّر تحديد نوع ما تُرجعه الدالة '…' عند هذا الاستدعاء العودي | 2 | `semantic_analyzer.py (analyze_call)` | `tests/programs/errors/semantic_batch_a.meem` |
| `E0185` | تعريفك لـ'…'… يحجب '…' المستوردة من '…' في الملف كله، وهو لم يُعرَّف بعد عند هذا السطر | 2 | `semantic_analyzer.py (raise_if_shadowing_definition_comes_later)` | `tests/programs/library/ryadyat_shadow_before_definition.meem` |
| `E0186` | جملة 'استورد' بعد جمل أخرى | 2 | `modules.py (load_module)` | `tests/programs/multi/v18_akhtaa_import.meem` |
| `E0187` | جميع عناصر … يجب أن تكون من نفس النوع (متوقع '…' ووجد '…') | 2 | `semantic_analyzer.py (_unify_element_types)` | `tests/programs/errors/semantic_types.meem` |
| `E0188` | حجم المصفوفة يجب أن يكون 1 أو أكثر | 2 | `semantic_analyzer.py (resolve_container_type)` | `tests/programs/errors/semantic_types.meem` |
| `E0189` | حجم المصفوفة يجب أن يكون عدداً صحيحاً لكن وُجد '…' | 2 | `semantic_analyzer.py (visit_ArrayNode)` | — |
| `E0190` | حدود 'مدى' يجب أن تكون أعداداً صحيحة لكن وُجد النوع '…' | 2 | `builtin_funcs.py (check)` | `tests/programs/errors/semantic_builtin.meem` |
| `E0191` | حدّا القطعة عددان صحيحان لا '…' | 2 | `lowlevel.py (check)` | — |
| `E0192` | خطوة 'مدى' لا يمكن أن تكون صفراً | 2 | `builtin_funcs.py (check)` | `tests/programs/errors/semantic_batch_a.meem` |
| `E0193` | دالة 'طول' تعمل فقط مع القوائم والمصفوفات والقواميس والنصوص لكن وُجد النوع '…' | 2 | `builtin_funcs.py (check)` | — |
| `E0194` | دالة 'طول' لا تعمل مع النوع '…' | 2 | `builtin_funcs.py (emit)` | — |
| `E0195` | صيغة النوع '…' غير صحيحة | 2 | `semantic_analyzer.py (bad_form)` | `tests/programs/errors/semantic_types.meem` |
| `E0196` | طول الشريحة عدد صحيح لا '…' | 2 | `lowlevel.py (check)` | — |
| `E0197` | عدد العناصر في '…' عدد صحيح لا '…' | 2 | `lowlevel.py (check)` | — |
| `E0198` | عملية البتات '…' على الأعداد الصحيحة فقط لكن وُجد النوع '…' | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | `tests/programs/errors/ops_bits_akhtaa.meem` |
| `E0199` | فهرس القائمة أو المصفوفة يجب أن يكون عدداً صحيحاً لكن وُجد '…' | 2 | `semantic_analyzer.py (visit_IndexNode)` | — |
| `E0200` | فهرس النص يجب أن يكون عدداً صحيحاً لكن وُجد '…' | 2 | `semantic_analyzer.py (visit_IndexNode)` | `tests/programs/errors/semantic_texts_and_copy.meem` |
| `E0201` | قيمة البديل من النوع '…' والتعبير يرجع '…' | 2 | `semantic_analyzer.py (yields_on_every_path)` | — |
| `E0202` | قيمة الحقل '…' من النوع '…' لكن الحقل في الهيكل '…' من النوع '…' | 2 | `semantic_analyzer.py (analyze_struct_init)` | `tests/programs/errors/semantic_ptrs.meem` |
| `E0203` | قيمة حرفية تحجز من الافتراضي | 2 | `semantic_analyzer.py (check_literal_allocation)` | — |
| `E0204` | كتلة 'والا' يُنتظر منها قيمة من النوع '…' | 2 | `semantic_analyzer.py (visit_CatchNode)` | `tests/programs/errors/akhtaa_misuse_use.meem` |
| `E0205` | لا تحويل من '…' إلى '…' | 2 | `lowlevel.py (check)` | `tests/programs/errors/layer_low_akhtaa.meem` |
| `E0206` | لا تُقارن المؤشرات إلا بـ '==' و '!=' | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | `tests/programs/errors/semantic_ptrs.meem` |
| `E0207` | لا يمكن أن تكون عناصر '…' من النوع '…' | 2 | `semantic_analyzer.py (element)` | `tests/programs/errors/semantic_types.meem` |
| `E0208` | لا يمكن أن يكون الحقل '…' من النوع '…' | 2 | `semantic_analyzer.py (struct_field_type)` | `tests/programs/errors/semantic_structs_nominal.meem` |
| `E0209` | لا يمكن أن يكون نوع المعامل '…' هو '…' | 2 | `semantic_analyzer.py (visit_FuncDefNode)` | — |
| `E0210` | لا يمكن إضافة عنصر إلى المصفوفة … لأن حجمها ثابت | 2 | `builtin_funcs.py (check)` | — |
| `E0211` | لا يمكن إنشاء مؤشر إلى 'فراغ' | 2 | `semantic_analyzer.py (analyze_new)` | `tests/programs/errors/semantic_ptrs.meem` |
| `E0212` | لا يمكن إنشاء مؤشر إلى 'لاشيء' دون نوع | 2 | `semantic_analyzer.py (analyze_new)` | `tests/programs/errors/semantic_ptrs.meem` |
| `E0213` | لا يمكن إنشاء مؤشر إلى '…' | 2 | `semantic_analyzer.py (resolve_container_type)` | — |
| `E0214` | لا يمكن إنشاء … من النوع '…': نوع العناصر غير محدد بالكامل | 2 | `semantic_analyzer.py (empty_literal_type)` | `tests/programs/errors/semantic_structs_nominal.meem` |
| `E0215` | لا يمكن استخدام 'اضف' مع القاموس … | 2 | `builtin_funcs.py (check)` | `tests/programs/errors/semantic_builtin.meem` |
| `E0216` | لا يمكن استخدام الثابت '…' متغيراً للحلقة | 2 | `semantic_analyzer.py (check_loop_variable)` | `tests/programs/precision/loop_and_const.meem` |
| `E0217` | لا يمكن استخدام نوع الكسر '…' في 'حالات' | 2 | `semantic_analyzer.py (visit_SwitchNode)` | `tests/programs/errors/halat_by_float.meem` |
| `E0218` | لا يمكن استخدام النوع '…' في 'حالات' | 2 | `semantic_analyzer.py (visit_SwitchNode)` | — |
| `E0219` | لا يمكن الإسناد إلى '….…': ما تصدّره الوحدة '…' ثوابت ودوال وهياكل، ولا يُعدَّل من خارجها | 2 | `modules.py (visit)` | `tests/programs/multi/v13b_consts_khta.meem` |
| `E0220` | لا يمكن التكرار على النوع '…' | 2 | `semantic_analyzer.py (visit_ForInNode)` | `tests/programs/errors/semantic_did_you_mean.meem` |
| `E0221` | لا يمكن تحرير الثابت '…': 'حرر' يجعل المؤشر لاشيء وهذا تعديل للثابت | 2 | `builtin_funcs.py (check)` | `tests/programs/errors/semantic_ptrs.meem` |
| `E0222` | لا يمكن تحويل النوع '…' إلى عدد | 2 | `builtin_funcs.py (emit)` | — |
| `E0223` | لا يمكن تحويل النوع '…' إلى كسر | 2 | `builtin_funcs.py (emit)` | — |
| `E0224` | لا يمكن تحويل … إلى نص | 2 | `builtin_funcs.py (check)` | `tests/programs/errors/semantic_add_texts.meem` |
| `E0225` | لا يمكن تعديل قيمة الثابت '…' | 2 | `semantic_analyzer.py (visit_AssignNode)` | `tests/programs/errors/semantic_batch_a.meem` |
| `E0226` | لا يمكن جمع '…' و '…' بـ '+': النوعان مختلفان ولا تحويل تلقائياً | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | `tests/programs/errors/semantic_atba_wsayt.meem` |
| `E0227` | لا يمكن جمع '…' و '…' بـ '+=': النوعان مختلفان ولا تحويل تلقائياً | 2 | `semantic_analyzer.py (visit_AugAssignNode)` | — |
| `E0228` | لا يمكن فهرسة مؤشر | 2 | `semantic_analyzer.py (_index_container_error)` | — |
| `E0229` | لا يمكن مقارنة أنواع مختلفة '…' و '…' | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | `tests/programs/errors/tadad_akhtaa.meem` |
| `E0230` | لا يوجد متغير عام باسم '…' | 2 | `semantic_analyzer.py (visit_GlobalDeclNode)` | `tests/programs/errors/semantic_batch_a.meem` |
| `E0231` | لا … بمخصص صريح لخانة من النوع '…': فيها قيمة مُدارة (نص أو قائمة أو قاموس) | 2 | `semantic_analyzer.py (check_explicit_allocator)` | — |
| `E0232` | متغير الحلقة '…' معرّف سابقاً بالنوع '…' ولا يمكن أن يأخذ عناصر من النوع '…' | 2 | `semantic_analyzer.py (check_loop_variable)` | `tests/programs/precision/loop_and_const.meem` |
| `E0233` | معامل السالب '-' ينطبق فقط على الأعداد لكن وُجد النوع '…' | 2 | `semantic_analyzer.py (visit_UnaryOpNode)` | — |
| `E0234` | معامل النفي '!' يتطلب قيمة منطقية لكن وُجد النوع '…' | 2 | `semantic_analyzer.py (visit_UnaryOpNode)` | — |
| `E0235` | مفتاح القاموس من النوع '…' لا '…' | 2 | `collection_builtins.py (_check_container_search)` | — |
| `E0236` | مفتاح القاموس ينبغي أن يكون من النوع '…' وليس '…' | 2 | `semantic_analyzer.py (visit_IndexNode)` | `tests/programs/errors/semantic_builtin.meem` |
| `E0237` | مقارن 'رتب_ب' من النوع '…' لكن وُجد '…' | 2 | `collection_builtins.py (check)` | `tests/programs/errors/semantic_rtb_b.meem` |
| `E0238` | ناتج '…' هنا من النوع '…' ولا يمكن تخزينه في موضع من النوع '…' | 2 | `semantic_analyzer.py (visit_AugAssignNode)` | `tests/programs/errors/semantic_builtin.meem` |
| `E0239` | نفي البتات '~' على الأعداد الصحيحة فقط لكن وُجد النوع '…' | 2 | `semantic_analyzer.py (visit_UnaryOpNode)` | `tests/programs/errors/ops_bits_akhtaa.meem` |
| `E0240` | نوع الإرجاع 'لاشيء' غير مدعوم؛ استخدم 'فراغ' للدوال التي لا تُرجع قيمة | 2 | `semantic_analyzer.py (visit_FuncDefNode)` | — |
| `E0241` | نوع الإرجاع '…' غير صالح | 2 | `semantic_analyzer.py (resolve_declared)` | — |
| `E0242` | نوع الإرجاع '…' في '…' غير صالح | 2 | `semantic_analyzer.py (resolve_function_type)` | — |
| `E0243` | نوع الحالة '…' لا يطابق نوع التعبير '…' | 2 | `semantic_analyzer.py (visit_SwitchNode)` | — |
| `E0244` | نوع الحقل '…' غير محدد بالكامل: '…' | 2 | `semantic_analyzer.py (generic_field_type)` | `tests/programs/errors/semantic_structs_nominal.meem` |
| `E0245` | نوع القيمة المرجعة '…' لا يطابق '…' في نوع الإرجاع '!…' للدالة '…' | 2 | `semantic_analyzer.py (fallible_return)` | — |
| `E0246` | نوع القيمة المرجعة '…' لا يطابق نوع الإرجاع المعلن '…' للدالة '…' | 2 | `semantic_analyzer.py (visit_ReturnNode)` | `tests/programs/errors/semantic_types.meem` |
| `E0247` | نوع المعامل '…' في '…' غير صالح | 2 | `semantic_analyzer.py (resolve_function_type)` | — |
| `E0248` | نوع المفتاح '…' غير مدعوم في القواميس | 2 | `semantic_analyzer.py (dict_literal)` | `tests/programs/errors/semantic_types.meem` |
| `E0249` | نوع غير معروف '…' | 2 | `semantic_analyzer.py (resolve_declared)` | `tests/programs/errors/semantic_types.meem` |
| `E0250` | نوع ما يشير إليه المؤشر غير محدد بالكامل: '…' | 2 | `semantic_analyzer.py (resolve_container_type)` | `tests/programs/errors/semantic_ptrs.meem` |
| `E0251` | نوع مفتاح القاموس '…' لا يطابق المتوقع '…' | 2 | `semantic_analyzer.py (visit_IndexAssignNode)` | — |
| `E0252` | نوع … '…' لا يطابق النوع المحدد '…' | 2 | `semantic_analyzer.py (apply_declared)` | `tests/programs/errors/numbers_sized_akhtaa.meem` |
| `E0253` | هذا الملف برنامج لا مكتبة: فيه جملة تنفيذية في المستوى الأعلى | 2 | `modules.py (check_library_statements)` | `tests/programs/multi/v6_library_bad.meem` |
| `E0254` | وسيط المخصص الأخير لـ '…' متروك | 2 | `semantic_analyzer.py (analyze_call)` | — |
| `E0255` | … لا تكون من النوع '…': فيه قيمة مُدارة (نص أو قائمة أو قاموس) | 2 | `semantic_analyzer.py (require_raw_element)` | — |
| `E0256` | … مخصص (من النوع 'مخصص') لا '…' | 2 | `allocators.py (require_allocator)` | `tests/programs/errors/layer_low_akhtaa.meem` |
| `E0257` | … يجب أن يكون قيمة منطقية (صواب/خطاء) لكنه من النوع '…' | 2 | `semantic_analyzer.py (check_condition)` | `tests/programs/errors/semantic_multi.meem` |
| `E0258` | …: الوحدة في وضع بلا_افتراضي (لا حجز من المخصص الافتراضي) | 2 | `semantic_analyzer.py (no_default_error)` | `tests/programs/errors/no_default_akhtaa.meem` |
| `E0388` | 'حالات' على التعداد '…' لا تذكر: … | 2 | `semantic_analyzer.py (visit_SwitchNode)` | `tests/programs/errors/union_tagged_akhtaa2.meem` |
| `E0389` | آلية العدّ المرجعي استُعملت (…) وهي ممنوعة بـ MEEM_FORBID_RC | 2 | `codegen.py (forbid_rc)` | — |
| `E0390` | استيراد دائري: … | 2 | `modules.py (resolve_import)` | `tests/programs/multi/v7_circular.meem` |
| `E0391` | الحقل '…' في الهيكل '…' بلا نوع | 2 | `semantic_analyzer.py (untyped_field_error)` | `tests/programs/errors/semantic_ptrs.meem` |
| `E0392` | الصيغة القديمة لتعريف المصفوفة أُزيلت | 2 | `semantic_analyzer.py (visit_IndexAssignNode)` | `tests/programs/errors/forms_removed.meem` |
| `E0393` | خطأ داخلي في المجمّع أثناء الفحص (…): … | 2 | `main.py (check_source)` | — |
| `E0394` | فشل التحقق من كود LLVM الناتج: … | 2 | `codegen.py (finish_module)` | — |
| `E0395` | لا يمكن مقارنة '…' بـ '…' | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | `tests/programs/errors/semantic_ptrs.meem` |
| `E0396` | لا يمكن مقارنة '…' بـ '…': نوعان مختلفان من المؤشرات | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | `tests/programs/errors/semantic_ptrs.meem` |
| `E0397` | نتيجة … من النوع '!…' مهملة: قد يكون خطأً لم يُعالَج | 2 | `semantic_analyzer.py (fallible_misuse)` | `tests/programs/errors/akhtaa_misuse_use.meem` |
| `E0398` | … بلا نوع عناصر | 2 | `semantic_analyzer.py (empty_literal_type)` | `tests/programs/errors/semantic_types.meem` |
| `E0399` | … من النوع '!…' (قد يفشل) ولا يُستعمل كأنه '…' | 2 | `semantic_analyzer.py (fallible_misuse)` | `tests/programs/errors/akhtaa_misuse_use.meem` |
| `E0406` | القيمة الافتراضية للحقل '…' من النوع '…' لكن الحقل من النوع '…' | 2 | `semantic_analyzer.py (struct_field_type)` | `tests/programs/errors/semantic_structs_nominal.meem` |
| `E0407` | القيمة البديلة من النوع '…' والتعبير يرجع '…' عند النجاح | 2 | `semantic_analyzer.py (visit_CatchNode)` | `tests/programs/errors/akhtaa_misuse_use.meem` |
| `E0408` | لا يمكن تعيين قيمة من النوع '…' للمتغير '…' من النوع '…' | 2 | `semantic_analyzer.py (visit_AssignNode)` | `tests/programs/errors/semantic_types.meem` |
| `E0409` | نوع القيمة '…' لا يطابق نوع الحقل '…' وهو '…' | 2 | `semantic_analyzer.py (visit_SetFieldNode)` | `tests/programs/errors/semantic_ptrs.meem` |
| `E0410` | نوع القيمة '…' لا يطابق نوع العناصر '…' | 2 | `semantic_analyzer.py (visit_IndexAssignNode)` | — |
| `E0411` | نوع القيمة '…' لا يطابق نوع عناصر القائمة '…' | 2 | `semantic_analyzer.py (visit_IndexAssignNode)` | `tests/programs/errors/semantic_types.meem` |
| `E0412` | نوع القيمة '…' لا يطابق نوع قيم القاموس '…' | 2 | `semantic_analyzer.py (visit_IndexAssignNode)` | `tests/programs/errors/semantic_ptrs.meem` |
| `E0413` | نوع القيمة '…' لا يطابق نوع ما يشير إليه المؤشر '…' | 2 | `semantic_analyzer.py (visit_DerefAssignNode)` | `tests/programs/errors/semantic_ptrs.meem` |
| `E0414` | … لا تُكتب إلا داخل منطقة 'خطر' | 2 | `semantic_analyzer.py (require_unsafe)` | `tests/programs/errors/semantic_ptrs.meem` |
| `E0415` | … ممنوعة بالخيار --no-unsafe | 2 | `semantic_analyzer.py (forbid_when_no_unsafe)` | `tests/programs/errors/no_khtr.meem` |
| `E0423` | الحقل '…' أُعطي قيمة أكثر من مرة في إنشاء الهيكل '…' | 2 | `semantic_analyzer.py (analyze_struct_init)` | `tests/programs/errors/semantic_structs_nominal.meem` |
| `E0424` | الهيكل '…' بلا حقول لكن مُرّرت له قيم | 2 | `semantic_analyzer.py (analyze_struct_init)` | — |
| `E0425` | الهيكل '…' يملك … فقط لكن مُرّر … | 2 | `semantic_analyzer.py (analyze_struct_init)` | `tests/programs/errors/semantic_functions_and_structs.meem` |
| `E0426` | قيمة بلا اسم بعد قيم مسمّاة في إنشاء الهيكل '…' | 2 | `semantic_analyzer.py (analyze_struct_init)` | `tests/programs/errors/semantic_structs_nominal.meem` |
| `E0435` | الملف '…' ليس بالامتداد .م: الملف الرئيسي ملف ميم | 2 | `modules.py (load_program)` | — |
| `E0436` | '…' يبدأ بالقيمة لاشيء بلا نوع | 2 | `semantic_analyzer.py (visit_AssignNode)` | `tests/programs/errors/semantic_ptrs.meem` |
| `E0437` | '…' من النوع '…' لا يكون لاشيء | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | `tests/programs/errors/box_lashya.meem` |
| `E0438` | النوع '…' غير صالح: '…' … | 2 | `semantic_analyzer.py (resolve_optional)` | — |
| `E0439` | القيمة الاختيارية لا خطأ فيها يُسمّى '…' | 2 | `semantic_analyzer.py (visit_CatchNode)` | — |
| `E0440` | الوسيط رقم … لـ '…' من النوع '…' وقد يكون لاشيء | 2 | `semantic_analyzer.py (analyze_builtin)` | `tests/programs/errors/text_c_lashya.meem` |
| `E0441` | عنصر … من النوع '…' والمتوقع '…' | 2 | `semantic_analyzer.py (optional_elements)` | — |
| `E0444` | النوع 'نص_او_لاشيء' أُزيل: اكتب نص؟ | 2 | `semantic_analyzer.py (c_type)` | `tests/programs/errors/semantic_kharjy.meem` |
| `E0445` | 'مع' و'بسبب' تتبعان قيمة خطأ لكن وُجد '…' | 2 | `semantic_analyzer.py (visit_ErrorContextNode)` | `tests/programs/errors/context_akhtaa.meem` |
| `E0446` | 'بسبب' تأخذ قيمة من النوع 'خطأ' لكن وُجد '…' | 2 | `semantic_analyzer.py (visit_ErrorContextNode)` | `tests/programs/errors/context_akhtaa.meem` |
| `E0447` | 'مع' تأخذ قيماً مفردة (نص، عدد صحيح، كسر عشري، منطقي، رمز، تعداد، خطأ) لكن وُجد '…' | 2 | `semantic_analyzer.py (visit_ErrorContextNode)` | `tests/programs/errors/context_akhtaa.meem` |
| `E0449` | 'حالات' على خطأ '…' لا تذكر: … | 2 | `semantic_analyzer.py (check_error_sets)` | — |
| `E0450` | مجموعة أخطاء '…' غير معروفة هنا: أضف حاله _ | 2 | `semantic_analyzer.py (check_error_sets)` | — |
| `E0451` | '…' لا ترجع الخطأ '…' | 2 | `semantic_analyzer.py (check_error_sets)` | — |
| `E0453` | '…' قد ترجع الخطأ '…' وليس في مجموعتها المعلنة {…} | 2 | `semantic_analyzer.py (check_error_sets)` | — |
| `E0454` | لا يُخرج من كتلة 'والا' في 'خاتمه' بـ '…': الدالة تخرج أصلاً | 2 | `semantic_analyzer.py (visit_DeferNode)` | `tests/programs/errors/khatmh_wala_akhtaa.meem` |
| `E0455` | 'والا _' في جملة وحدها: لا قيمة بديلة تُعطى | 2 | `semantic_analyzer.py (visit_CatchNode)` | `tests/programs/errors/khatmh_wala_akhtaa.meem` |
| `E0456` | النوع '…' أُزيل: اكتب حجمه، … في الغالب | 2 | `semantic_analyzer.py (resolve_declared)` | — |
| `E0457` | الحرفية … خارج مدى '…' (من … إلى …) | 2 | `semantic_analyzer.py (adapt_literal)` | `tests/programs/errors/numbers_sized_akhtaa.meem` |
| `E0458` | '…' بين '…' و'…': لا نوع يسعهما | 2 | `semantic_analyzer.py (numeric_peer)` | `tests/programs/errors/numbers_sized_akhtaa.meem` |
| `E0459` | '…' لا يُسند إلى '…' ضمناً: قد لا تتسع القيمة | 2 | `semantic_analyzer.py (apply_declared)` | `tests/programs/errors/numbers_sized_akhtaa.meem` |
| `E0460` | '…' على كسر يحتاج تقريباً: رياضيات.بتر أو ارضيه أو سقف أو قرب | 2 | `lowlevel.py (check)` | `tests/programs/errors/numbers_sized_akhtaa.meem` |
| `E0461` | '-' على '…': لا سالب في الطبيعي | 2 | `semantic_analyzer.py (visit_UnaryOpNode)` | `tests/programs/errors/numbers_sized_akhtaa.meem` |
| `E0463` | الحرفية الكسرية … حيث يُنتظر عدد صحيح '…' | 2 | `semantic_analyzer.py (adapt_literal)` | `tests/programs/errors/semantic_kharjy.meem` |
| `E0464` | '…' ملتبس في الاستدعاء بالنقطة: … | 2 | `semantic_analyzer.py (try_uniform_call)` | — |
| `E0465` | لا دالة '…' تُستدعى بالنقطة على قيمة من النوع '…' | 2 | `semantic_analyzer.py (try_uniform_call)` | `tests/programs/errors/numbers_sized_akhtaa.meem` |
| `E0466` | 'حلل' تقرأ نصاً لا '…' | 2 | `builtin_funcs.py (check)` | — |
| `E0467` | 'حلل' تقرأ عدداً من الأنواع العددية لا '…' | 2 | `builtin_funcs.py (check)` | — |
| `E0468` | 'ملتف' تحوّل عدداً صحيحاً إلى نوع صحيح | 2 | `builtin_funcs.py (check)` | — |
| `E0469` | '…' على الأعداد الصحيحة لا '…' | 2 | `builtin_funcs.py (check)` | — |
| `E0470` | '…(...)' أُزيلت مع اسم النوع: اكتب … | 2 | `builtin_funcs.py (removed_conversion)` | `tests/programs/errors/convert_removed.meem` |
| `E0477` | الهيكل '…' بالقيمة في … للدالة الخارجية '…': ميم لا تمرّر الهياكل إلى C بالقيمة | 2 | `semantic_analyzer.py (c_type)` | `tests/programs/errors/semantic_kharjy.meem` |
| `E0478` | الهيكل المبهم '…' لا يُستعمل بالقيمة: لا حقول له ولا حجم | 2 | `semantic_analyzer.py (opaque_by_value)` | `tests/programs/errors/hykl_opaque_by_value.meem` |
| `E0480` | عرض التعداد '…' نوع صحيح بحجمه لا '…' | 2 | `semantic_analyzer.py (visit_EnumDefNode)` | `tests/programs/errors/tadad_values_bad.meem` |
| `E0481` | قيمة العضو '…' (…) خارج مدى '…' (من … إلى …) | 2 | `semantic_analyzer.py (visit_EnumDefNode)` | `tests/programs/errors/tadad_values_bad.meem` |
| `E0482` | القيمة … مكررة في التعداد '…': العضوان '…' و'…' | 2 | `semantic_analyzer.py (visit_EnumDefNode)` | `tests/programs/errors/tadad_values_bad.meem` |
| `E0486` | قيمة الصف بلا نوع معروف: نوعه من موضعه | 2 | `semantic_analyzer.py (visit_TupleNode)` | `tests/programs/errors/rows_bad.meem` |
| `E0487` | الصف '…' … حقول لكن القيمة فيها … | 2 | `semantic_analyzer.py (analyze_tuple)` | — |
| `E0488` | الحقل '…' في الصف من النوع '…' لكن القيمة من النوع '…' | 2 | `semantic_analyzer.py (analyze_tuple)` | `tests/programs/errors/rows_bad.meem` |
| `E0489` | التفكيك يكون لصف، والقيمة من النوع '…' | 2 | `semantic_analyzer.py (visit_DestructureNode)` | `tests/programs/errors/rows_bad.meem` |
| `E0490` | التفكيك فيه … أسماء والصف '…' فيه … حقول | 2 | `semantic_analyzer.py (visit_DestructureNode)` | `tests/programs/errors/rows_bad.meem` |
| `E0491` | نوع الحقل '…' في الصف غير صالح: '…' | 2 | `semantic_analyzer.py (resolve_tuple_type)` | — |
| `E0493` | 'نص_من_بايتات' تأخذ شريحة[بايت] لا '…' | 2 | `collection_builtins.py (check)` | — |
| `E0495` | '_شريحة_بيانات' تأخذ شريحة لا '…' | 2 | `std_intrinsics.py (check)` | — |
| `E0496` | التعداد الموسوم '…' لا يذكر نفسه بالقيمة: استعمل مؤشر[…] | 2 | `semantic_analyzer.py (visit_EnumDefNode)` | `tests/programs/errors/union_tagged_akhtaa.meem` |
| `E0497` | العضو '…' في التعداد '…' له … حقول لكن الحاله اعطت … | 2 | `semantic_analyzer.py (visit_SwitchNode)` | `tests/programs/errors/union_tagged_akhtaa2.meem` |
| `E0498` | العضو '…' في التعداد الموسوم '…' له حمولة: ابنِه بأقواس مثل ….…(…) | 2 | `semantic_analyzer.py (enum_member)` | — |
| `E0499` | التعداد الموسوم '…': العرض لا يُحدَّد للتعداد الموسوم (وسمه دائماً i64) | 2 | `semantic_analyzer.py (visit_EnumDefNode)` | — |
| `E0500` | العضو '…' في التعداد '…' لا حمولة له: استعمله بلا أقواس | 2 | `semantic_analyzer.py (analyze_generic_enum_ctor)` | — |
| `E0501` | اسم الحقل '…' مكرر في حمولة العضو '…' | 2 | `semantic_analyzer.py (visit_EnumDefNode)` | — |
| `E0502` | التعداد '…' لا يطابق تعداد التعبير '…' | 2 | `semantic_analyzer.py (visit_SwitchNode)` | — |
| `E0503` | العضو '…' في '…' يتطلب … لكن مُرّر … | 2 | `semantic_analyzer.py (analyze_generic_enum_ctor)` | — |
| `E0504` | نمط 'حاله ….…(...)' يتطلب تعداداً موسوماً لكن التعبير من النوع '…' | 2 | `semantic_analyzer.py (visit_SwitchNode)` | — |
| `E0506` | تعذّر استنتاج معامل النوع '…' في '…' | 2 | `semantic_analyzer.py (infer_enum_args)` | `tests/programs/errors/generic_akhtaa.meem` |
| `E0507` | … '…' يأخذ … (…) لكن مُرّر … | 2 | `semantic_analyzer.py (generic_bindings)` | `tests/programs/errors/generic_akhtaa.meem` |
| `E0508` | نسخ … المعمَّم '…' لا ينتهي: كل نسخة تطلب نسخة بنوع أكبر (حد العمق …) | 2 | `semantic_analyzer.py (check_generic_budget)` | — |
| `E0509` | معامل النوع '…' مكرر في … '…' | 2 | `semantic_analyzer.py (register_generic_template)` | `tests/programs/errors/generic_param_repeated.meem` |
| `E0510` | معامل النوع '…' في … '…' باسم نوع مدمج | 2 | `semantic_analyzer.py (register_generic_template)` | `tests/programs/errors/generic_param_builtin.meem` |
| `E0512` | الحقل '…' في الهيكل المعمَّم بلا نوع | 2 | `semantic_analyzer.py (generic_field_type)` | — |
| `E0513` | معاملات النوع في '…' أنواع لا أعداد | 2 | `semantic_analyzer.py (resolve_generic_type)` | — |
| `E0516` | السمة '…' غير معرَّفة | 2 | `semantic_analyzer.py (visit_TraitDefNode)` | — |
| `E0517` | '…' سمة قياسية في المجمّع ولا تُعرَّف في البرنامج | 2 | `semantic_analyzer.py (visit_TraitDefNode)` | — |
| `E0518` | السمة '…' معرَّفة بالفعل (السطر …) | 2 | `semantic_analyzer.py (visit_TraitDefNode)` | — |
| `E0519` | السمة '…' للأنواع المدمجة وحدها ولا يحققها نوع المبرمج | 2 | `semantic_analyzer.py (register_impl)` | — |
| `E0520` | '…' يعلن '…' ولا دالة '…' له ولا تُشتق: … | 2 | `semantic_analyzer.py (verify_impls)` | — |
| `E0521` | '…' لا يحقق '…' التي تطلبها '…' | 2 | `semantic_analyzer.py (check_type_constraints)` | — |
| `E0522` | الدالة '…' مكررة في السمة '…' | 2 | `semantic_analyzer.py (visit_TraitDefNode)` | — |
| `E0523` | الدالة '…' في السمة '…' لا تأخذ معاملاً من '…' | 2 | `semantic_analyzer.py (visit_TraitDefNode)` | — |
| `E0524` | '…' ليس معامل نوع في '…' | 2 | `semantic_analyzer.py (check_constraints_declared)` | — |
| `E0531` | إعلان التحقيق في المستوى الأعلى من الملف فقط | 2 | `semantic_analyzer.py (visit_ImplementsNode)` | — |
| `E0532` | 'سمة' في المستوى الأعلى من الملف فقط | 2 | `semantic_analyzer.py (visit_TraitDefNode)` | — |
| `E0533` | الاسم '…' معرَّف نوعاً بالفعل | 2 | `semantic_analyzer.py (visit_TraitDefNode)` | — |
| `E0535` | النوع '…' غير معرَّف | 2 | `semantic_analyzer.py (named_type_for_impl)` | — |
| `E0536` | '…' بين قيمتين من الاتحاد الموسوم '…' يحتاج 'يحقق قابل_للمساواة' | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | `tests/programs/errors/union_tagged_equality.meem` |
| `E0537` | '…' بين قيمتين اختياريتين ('…') غير مدعومة | 2 | `semantic_analyzer.py (visit_BinaryOpNode)` | `tests/programs/errors/optional_equality.meem` |

## تحذير

| المعرّف | الرسالة | رمز الخروج | المصدر | مثال يسببها |
|---|---|---|---|---|
| `E0259` | '…' اسم وحدة قياسية؛ استُوردت القياسية لا الملف … | 2 | `modules.py (locate)` | — |
| `E0260` | '…' ذاكرة يدوية: التحرير المزدوج والاستعمال بعد التحرير لا يُكشفان إلا مع --debug-mem | 0 | `semantic_analyzer.py (analyze_builtin)` | — |
| `E0261` | '…' مذكور في 'خاتمه' تُنفَّذ بعد هذا الإرجاع: قد يرجع ما حرّرته | 0 | `semantic_analyzer.py (visit_ReturnNode)` | — |
| `E0262` | إسناد جديد إلى '…' بعد ذكره في 'خاتمه': الخاتمة ستعمل على القيمة الجديدة لا القديمة | 2 | `semantic_analyzer.py (visit_AssignNode)` | `tests/programs/errors/khatmh_warnings.meem` |
| `E0263` | الاسم '…' محجوز لدالة مدمجة | 2 | `semantic_analyzer.py (warn_builtin_name)` | `tests/programs/errors/warning_name_reserved.meem` |
| `E0264` | الحجم المحدد (…) يختلف عن عدد العناصر (…) | 2 | `semantic_analyzer.py (visit_ArrayNode)` | — |
| `E0265` | الدالة '…' أُعيد تعريفها | 2 | `semantic_analyzer.py (visit_FuncDefNode)` | — |
| `E0266` | الدالة '…' قد تنتهي دون إرجاع قيمة | 2 | `semantic_analyzer.py (visit_FuncDefNode)` | `tests/programs/errors/semantic_batch_a.meem` |
| `E0267` | القيمة … مكررة في 'حالات' | 2 | `semantic_analyzer.py (visit_SwitchNode)` | — |
| `E0268` | المتغير '…' قد يُستخدم هنا قبل إسناد قيمة له | 0 | `semantic_analyzer.py (check_assigned)` | — |
| `E0269` | المفتاح … مكرر في القاموس | 2 | `semantic_analyzer.py (dict_literal)` | — |
| `E0271` | تعريف … '…' هنا يحجب '…' المستورد من '…' | 2 | `modules.py (warn_shadowed_imports)` | `tests/programs/errors/semantic_ryadyat.meem` |
| `E0272` | نتيجة 'جديد' مهملة: الخانة لا يمكن الوصول إليها ولا تحريرها بعد هذا السطر | 2 | `semantic_analyzer.py (analyze_statement)` | `tests/programs/errors/semantic_ptrs.meem` |
| `E0273` | هذا الإسناد يُنشئ متغيراً محلياً يحجب المتغير العام '…' | 0 | `semantic_analyzer.py (warn_shadowed_global)` | — |
| `E0274` | هذا التعبير لا يؤدي أي عمل كجملة مستقلة | 2 | `semantic_analyzer.py (analyze_statement)` | `tests/programs/errors/warnings.meem` |
| `E0275` | هذا الكود لن يُنفَّذ أبداً | 2 | `semantic_analyzer.py (_analyze_block)` | — |
| `E0276` | … '…' … الدالة المدمجة بالاسم نفسه | 0 | `semantic_analyzer.py (warn_builtin_name)` | — |
| `E0400` | (في دالة لم تُستدعَ) … | 0 | `semantic_analyzer.py (demote_unused)` | `tests/programs/errors/akhtaa_misuse_use.meem` |
| `E0452` | 'حاله _' لا تصلها قيمة: كل أخطاء '…' مذكورة | 0 | `semantic_analyzer.py (check_error_sets)` | — |
| `E0471` | لا دليل على تحرير … '…': … | 0 | `memory_check.py (check_body)` | — |
| `E0472` | … '…' يُحجز في كل … ولا يُحرَّر: … | 2 | `memory_check.py (check_body)` | `tests/programs/memory/warnings_memory.meem` |
| `E0473` | 'حرر(…)' يعيد القائمة وحدها: أجزاء 'تقسيم' فيها تبقى بلا مالك | 0 | `memory_check.py (check_body)` | — |
| `E0476` | … '…' باسم … '…' | 2 | `semantic_analyzer.py (warn_type_name)` | `tests/programs/check/name_kind_variable.meem` |
| `E0514` | … المعمَّم '…' تجاوز … نسخة | 0 | `semantic_analyzer.py (check_generic_budget)` | — |

## توليد الكود

| المعرّف | الرسالة | رمز الخروج | المصدر | مثال يسببها |
|---|---|---|---|---|
| `E0277` | 'ارجع' خارج دالة | 2 | `codegen.py (_execute_statement)` | — |
| `E0278` | 'تجاوز' خارج حلقة | 2 | `codegen.py (_execute_statement)` | — |
| `E0279` | 'توقف' خارج حلقة | 2 | `codegen.py (_execute_statement)` | — |
| `E0280` | 'جرّب' في دالة لا ترجع خطأ | 2 | `codegen.py (fail_current)` | — |
| `E0281` | 'حرر' تتطلب مؤشراً لكن وُجد النوع '…' | 2 | `codegen.py (emit_free)` | — |
| `E0282` | 'محتوى' تتطلب مؤشراً لكن وُجد النوع '…' | 2 | `codegen.py (deref_slot)` | — |
| `E0283` | 'مدى' تتطلب من وسيط واحد إلى ثلاثة وسطاء | 2 | `codegen.py (execute_range_loop)` | — |
| `E0284` | استدعاء '…' بلا نسخة دالة من المحلل الدلالي | 2 | `codegen.py (call_function)` | — |
| `E0285` | الحقل '…' بلا قيمة | 2 | `codegen.py (build_struct)` | — |
| `E0286` | الدالة '…' تتطلب … وسيطاً لكن مُرّر … | 2 | `codegen.py (call_function)` | — |
| `E0287` | الدالة أو الهيكل '…' غير معرّف | 2 | `codegen.py (_eval_expr)` | — |
| `E0288` | الدالة من نوع 'فراغ' ولا يمكنها إرجاع قيمة | 2 | `codegen.py (_execute_statement)` | — |
| `E0289` | العملية '…' غير مدعومة للأنواع '…' و '…' | 2 | `codegen.py (apply_bin_op)` | — |
| `E0290` | العملية '…' غير مدعومة للنوع '…' | 2 | `codegen.py (numeric_bin_op)` | — |
| `E0291` | المتغير '…' غير معرف | 2 | `codegen.py (lookup_var)` | — |
| `E0292` | المتغير '…' معرف بالفعل ولا يمكن إعادة تعريفه كـ ثابت | 2 | `codegen.py (_execute_statement)` | — |
| `E0293` | المعامل المنطقي '…' يتطلب قيماً منطقية لكن وُجد النوع '…' | 2 | `codegen.py (operand)` | — |
| `E0294` | النوع '…' لا يدعم الفهرسة | 2 | `codegen.py (index_slot)` | — |
| `E0295` | النوع '…' لا يدعم تعيين الفهرس | 2 | `codegen.py (_execute_statement)` | — |
| `E0296` | النوع '…' لا يملك حقولاً | 2 | `codegen.py (eval_slot)` | — |
| `E0297` | الهيكل '…' لا يملك حقلاً باسم '…' | 2 | `codegen.py (eval_slot)` | — |
| `E0298` | الهيكل '…' يملك … حقول فقط لكن مُرّر … قيمة | 2 | `codegen.py (build_struct)` | — |
| `E0299` | تعذّر توليد الكود لهذه الجملة (…): … | 2 | `codegen.py (wrap_internal_error)` | — |
| `E0300` | حدود 'مدى' يجب أن تكون أعداداً صحيحة لكن وُجد النوع '…' | 2 | `codegen.py (execute_range_loop)` | — |
| `E0301` | عقدة '…' بلا نوع من المحلل الدلالي (…) | 2 | `codegen.py (sem)` | — |
| `E0302` | فهرس القائمة أو المصفوفة يجب أن يكون عدداً صحيحاً لا '…' | 2 | `codegen.py (index_slot)` | — |
| `E0303` | فهرس النص يجب أن يكون عدداً صحيحاً لا '…' | 2 | `codegen.py (eval_string_index)` | — |
| `E0304` | لا نسخة محلَّلة للدالة '…' بالأنواع (…) | 2 | `codegen.py (function_instance)` | — |
| `E0305` | لا يمكن إعادة تعريف الثابت '…' | 2 | `codegen.py (_execute_statement)` | — |
| `E0306` | لا يمكن التكرار على النوع '…' | 2 | `codegen.py (_execute_statement)` | — |
| `E0307` | لا يمكن تحويل النوع '…' إلى '…' | 2 | `codegen.py (coerce)` | — |
| `E0308` | لا يمكن تخزين قيمة من النوع 'فراغ' في قاموس | 2 | `codegen.py (dict_runtime)` | — |
| `E0309` | لا يمكن تعديل قيمة الثابت '…' | 2 | `codegen.py (_execute_statement)` | — |
| `E0310` | لا يمكن دمج النوع '…' مع النصوص | 2 | `codegen.py (text_pieces)` | — |
| `E0311` | لا يمكن طباعة قيمة من النوع 'فراغ' | 2 | `codegen.py (emit_print_plain)` | — |
| `E0312` | لا يوجد متغير عام باسم '…' يمكن التصريح به هنا | 2 | `codegen.py (_execute_statement)` | — |
| `E0313` | نتيجة هذا الاستدعاء ليست موضعاً يمكن التعديل عليه | 2 | `codegen.py (eval_slot)` | — |
| `E0314` | نوع التعبير '…' غير مدعوم في توليد الكود | 2 | `codegen.py (_eval_expr)` | — |
| `E0315` | نوع المفتاح '…' غير مدعوم في القواميس | 2 | `codegen.py (dict_runtime)` | — |
| `E0316` | هذا التعبير ليس موضعاً يمكن التعديل عليه | 2 | `codegen.py (eval_slot)` | — |
| `E0317` | يجب أن تُرجع الدالة قيمة من النوع '…' | 2 | `codegen.py (_execute_statement)` | — |
| `E0318` | … يجب أن يكون قيمة منطقية لكنه من النوع '…' | 2 | `codegen.py (eval_condition)` | — |
| `E0416` | الرمز '…' غير موجود في … (تصريح الدالة الخارجية '…') | 2 | `codegen.py (check_extern_symbols)` | `tests/programs/extern/rmz_missing.meem` |
| `E0417` | المكتبة '…' المذكورة في تصريح الدالة الخارجية '…' غير موجودة أو تعذّر تحميلها (…) | 2 | `codegen.py (check_extern_symbols)` | `tests/programs/extern/library_missing.meem` |

## تشغيل

| المعرّف | الرسالة | رمز الخروج | المصدر | مثال يسببها |
|---|---|---|---|---|
| `E0319` | 'نص_سي' على نص قيمته لاشيء (هل حُرّر بـ حرر؟) | 3 | `lowlevel.py (emit)` | — |
| `E0320` | الشريحة أطول من كتلتها: طولها %lld عنصراً والكتلة %lld بايتاً | 3 | `lowlevel.py (emit)` | — |
| `E0321` | الفهرس %lld خارج الحدود (الحجم %lld) | 3 | `collection_builtins.py (emit)` | `tests/programs/errors/runtime_index_outside_bounds.meem` |
| `E0322` | الفهرس %lld خارج الكتلة (عدد عناصرها %lld) | 3 | `codegen.py (low_level_slot)` | `tests/programs/memory_debug/block_index_outside_it.meem` |
| `E0323` | الفهرس %lld خارج حدود الشريحة (طولها %lld) | 3 | `codegen.py (low_level_slot)` | `tests/programs/errors/runtime_slab_bounds.meem` |
| `E0324` | الفهرس %lld خارج حدود القائمة (طولها %lld) | 3 | `collection_builtins.py (_emit_list_remove)` | `tests/programs/errors/ahdhf_outside_list.meem` |
| `E0325` | الفهرس %lld خارج حدود النص (الطول %lld) | 3 | `codegen.py (eval_string_index)` | `tests/programs/errors/runtime_index_text.meem` |
| `E0326` | القطعة من %lld إلى %lld خارج الشريحة (طولها %lld) | 3 | `lowlevel.py (emit)` | — |
| `E0327` | القيمة %lld التي أرجعتها الدالة '…' خارج مدى '…' الذي تنتظره C | 3 | `codegen.py (c_callback)` | — |
| `E0328` | القيمة %lld خارج مدى '…' (من … إلى …) | 3 | `codegen.py (numeric_cast)` | `tests/programs/errors/call_callback_mda.meem` |
| `E0329` | القيمة %lld خارج مدى النوع '…' للمعامل '…' في الدالة الخارجية '…' | 3 | `codegen.py (call_extern)` | — |
| `E0332` | القيمة أكبر من مدى '…' | 3 | `codegen.py (numeric_cast)` | — |
| `E0334` | المتغير '…' استُخدم قبل إسناد قيمة له | 3 | `codegen.py (_eval_expr)` | `tests/programs/safety/not_initialized_list.meem` |
| `E0335` | المخصص أُعيد بـ 'اعد' من قبل | 3 | `allocators.py (emit)` | `tests/programs/errors/runtime_mkhss_aad_twice.meem` |
| `E0336` | المفتاح %lld غير موجود في القاموس | 3 | `codegen.py (emit_missing_key_error)` | — |
| `E0337` | المفتاح '%s' غير موجود في القاموس | 3 | `codegen.py (emit_missing_key_error)` | `tests/programs/errors/runtime_remove_key_not_present.meem` |
| `E0338` | النظام والافتراضي لا يُعادان: 'اعد' للساحة والكاشف | 3 | `allocators.py (emit)` | `tests/programs/errors/runtime_aad_alnzam.meem` |
| `E0339` | انتهت الدالة '…' دون إرجاع قيمة من النوع '…' (أضف 'ارجع' في كل المسارات) | 3 | `codegen.py (function_instance)` | — |
| `E0340` | بنية دائرية لا تُنسخ (حاوية تحوي نفسها، أو تداخل أعمق من … مستوى) | 3 | `codegen.py (emit_copy_cycle_error)` | `tests/programs/types/structs_self_sign.meem` |
| `E0341` | تجاوز النوع '…' في العملية '…' | 3 | `codegen.py (int_arith)` | `tests/programs/precision/tjawz_add.meem` |
| `E0342` | تجاوز عمق العودية: امتلأ مكدس البرنامج (هل للدالة حالة توقف؟) | 3 | `target_os.py` | `tests/programs/safety/recursion_no_end.meem` |
| `E0343` | تحرير بالمخصص الافتراضي لخانة حُجزت من مخصص آخر: حرّرها به، حرر(المؤشر, المخصص) | 3 | `codegen.py (emit_free)` | `tests/programs/memory_debug/allocators_owner_last.meem` |
| `E0344` | تحرير جزء من كتلة: حرّر الشريحة التي أرجعها احجز كاملة | 3 | `codegen.py (emit_free)` | `tests/programs/errors/runtime_free_jza_from_block.meem` |
| `E0345` | تحرير جزء من نص: حرّر النص الذي يملأ مخزنه (لا جزءاً منه ولا نصاً أُلحق بعده)، أو أنه حُرّر من قبل عبر اسم آخر | 3 | `codegen.py (emit_free_str)` | `tests/programs/errors/runtime_free_jza_from_text.meem` |
| `E0346` | تحرير حاوية بمخصص غير الذي حجزها | 3 | `codegen.py (emit_free_container)` | `tests/programs/errors/runtime_free_box_with_allocator_last.meem` |
| `E0347` | تحرير حاوية قيمتها لاشيء (هل حُرّرت من قبل؟) | 3 | `codegen.py (emit_free_container)` | `tests/programs/errors/runtime_free_box_twice.meem` |
| `E0348` | تحرير شريحة لا تملك كتلة (فارغة، أو حُرّرت من قبل، أو من شريحة_خام) | 3 | `codegen.py (emit_free)` | — |
| `E0349` | تحرير مؤشر قيمته لاشيء (هل حُرّر من قبل؟) | 3 | `codegen.py (emit_free)` | `tests/programs/memory_debug/unpack_empty.meem` |
| `E0350` | تحرير مزدوج: الحاوية حُرّرت من قبل (عبر اسم آخر يحملها) | 3 | `codegen.py (emit_free_container)` | `tests/programs/memory_debug/box_free_double.meem` |
| `E0351` | تحرير نص لا يملك مخزناً (نص حرفيّ، أو لاشيء، أو حُرّر من قبل) | 3 | `codegen.py (emit_free_str)` | — |
| `E0352` | حوّل: حجم الشريحة %lld بايتاً لا ينقسم على حجم العنصر الجديد %lld | 3 | `lowlevel.py (emit)` | — |
| `E0353` | خطأ لم يُعالَج: %s | 3 | `codegen.py (fail_current)` | `tests/programs/errors/trace_alkhta.meem` |
| `E0354` | خطوة 'مدى' لا يمكن أن تكون صفراً | 3 | `codegen.py (execute_range_loop)` | `tests/programs/errors/runtime_step_zero.meem` |
| `E0355` | رياضيات.جذر: لا جذر تربيعي لعدد سالب | 3 | `stdlib/math.meem` | `tests/programs/library/ryadyat_root_negative.meem` |
| `E0356` | رياضيات.جيب_تمام_عكسي: القيمة يجب أن تكون بين -1 و 1 | 3 | `stdlib/math.meem` | — |
| `E0357` | رياضيات.جيب_عكسي: القيمة يجب أن تكون بين -1 و 1 | 3 | `stdlib/math.meem` | `tests/programs/library/ryadyat_jyb_callback_outside.meem` |
| `E0358` | رياضيات.قرب_الى: عدد الخانات يجب أن يكون بين 0 و 15 | 3 | `stdlib/math.meem` | `tests/programs/library/ryadyat_slots_bad.meem` |
| `E0359` | رياضيات.لوغاريتم10: لا لوغاريتم لعدد غير موجب | 3 | `stdlib/math.meem` | `tests/programs/library/ryadyat_lwgharytm_zero.meem` |
| `E0360` | رياضيات.لوغاريتم2: لا لوغاريتم لعدد غير موجب | 3 | `stdlib/math.meem` | — |
| `E0361` | رياضيات.لوغاريتم: لا لوغاريتم لعدد غير موجب | 3 | `stdlib/math.meem` | — |
| `E0362` | رياضيات.نسق: عدد الخانات يجب أن يكون بين 0 و100 | 3 | `stdlib/math.meem` | — |
| `E0363` | رياضيات.نسق_عدد: العرض يجب أن يكون بين 0 و100 | 3 | `stdlib/math.meem` | — |
| `E0364` | شريحة_خام: طول سالب، أو مؤشر لاشيء بطول %lld | 3 | `lowlevel.py (emit)` | — |
| `E0365` | طول الشريحة %lld سالب | 3 | `lowlevel.py (emit)` | — |
| `E0366` | عدد عناصر الكتلة %lld غير صالح (سالب أو أكبر من الممكن) | 3 | `lowlevel.py (allocate_block)` | — |
| `E0367` | عشوائي.صحيح: الحد الأدنى أكبر من الحد الأعلى | 3 | `stdlib/random.meem` | — |
| `E0368` | فك مؤشر قيمته لاشيء (تحقق منه أولاً: المؤشر != لاشيء) | 3 | `codegen.py (require_pointer)` | `tests/programs/ptrs/use_after_release.meem` |
| `E0369` | لا يمكن استخدام نص قيمته لاشيء هنا (هل حُرّر بـ حرر؟) | 3 | `collection_builtins.py (_text)` | — |
| `E0370` | لا يمكن تحويل الكسر %s إلى عدد: خارج مدى الأعداد الصحيحة أو ليس عدداً | 3 | `builtin_funcs.py (emit)` | `tests/programs/precision/count_from_not_addy.meem` |
| `E0371` | مقدار الإزاحة %lld خارج المدى من 0 إلى … | 3 | `codegen.py (numeric_bin_op)` | `tests/programs/errors/runtime_shift_outside_range.meem` |
| `E0374` | موضع الإدراج %lld خارج القائمة (من 0 إلى %lld) | 3 | `collection_builtins.py (emit)` | — |
| `E0375` | ناتج '…' خارج مدى الأعداد الصحيحة: أصغر عدد صحيح مع المقسوم عليه -1 | 3 | `codegen.py (numeric_bin_op)` | `tests/programs/safety/rest_asghr_count.meem` |
| `E0376` | نظام.التاريخ: تعذّر تحويل الوقت إلى التاريخ المحلي | 3 | `stdlib/os.meem` | — |
| `E0377` | نظام.انهِ: رمز الخروج يجب أن يكون بين 0 و255 | 3 | `stdlib/os.meem` | — |
| `E0378` | نظام.نم: المدة بالمللي ثانية لا تكون سالبة | 3 | `stdlib/os.meem` | — |
| `E0379` | نفدت الذاكرة: تعذّر إنشاء المخصص | 3 | `allocators.py (create)` | — |
| `E0380` | نفدت الذاكرة: تعذّر حجز %lld بايتاً من المخصص | 3 | `allocators.py (allocate)` | — |
| `E0381` | نفدت الذاكرة: تعذّر حجز ذاكرة حاوية (أو أن مخصصها ساحة أُعيدت بـ 'اعد') | 3 | `runtime_lib.py (_out_of_memory)` | — |
| `E0382` | نفدت الذاكرة: تعذّر حجز كتلة من %lld عنصراً | 3 | `lowlevel.py (_allocate)` | `tests/programs/errors/runtime_buffer_const_name_full.meem` |
| `E0383` | … من مخصص أُعيد بـ 'اعد' | 3 | `allocators.py (require_live)` | `tests/programs/errors/runtime_mkhss_after_aad.meem` |
| `E0401` | استعمال شريحة بعد تحرير كتلتها: … | 3 | `codegen.py (check_slice_owner)` | `tests/programs/memory_debug/slab_after_free.meem` |
| `E0402` | استعمال مؤشر بعد تحريره: … | 3 | `codegen.py (require_pointer)` | `tests/programs/memory_debug/use_after_free_read.meem` |
| `E0403` | القسمة على صفر | 3 | `codegen.py (numeric_bin_op)` | `tests/programs/errors/runtime_div_by_zero.meem` |
| `E0404` | باقي القسمة على صفر | 3 | `codegen.py (numeric_bin_op)` | `tests/programs/errors/runtime_rest_by_zero.meem` |
| `E0405` | تحرير مزدوج: … | 3 | `codegen.py (emit_free)` | `tests/programs/memory_debug/free_double.meem` |
| `E0418` | النص المطلوب استبداله في 'استبدال' لا يمكن أن يكون فارغاً | 3 | `builtin_funcs.py (emit)` | `tests/programs/errors/runtime_astbdal_empty.meem` |
| `E0419` | تحرير بمخصص أُعيد بـ 'اعد' | 3 | `allocators.py (free)` | — |
| `E0420` | تحرير بمخصص غير الذي حجز الخانة | 3 | `allocators.py (free)` | `tests/programs/errors/runtime_mkhss_not_guard.meem` |
| `E0421` | تحرير مزدوج: الخانة حُرّرت من قبل | 3 | `allocators.py (free)` | `tests/programs/errors/runtime_mkhss_free_double.meem` |
| `E0422` | فاصل 'تقسيم' لا يمكن أن يكون نصاً فارغاً | 3 | `builtin_funcs.py (emit)` | `tests/programs/errors/runtime_tqsym_sep_empty.meem` |
| `E0427` | نفدت الذاكرة: تعذّر حجز ذاكرة نص (أو أن مخصصه ساحة أُعيدت بـ 'اعد') | 3 | `runtime_lib.py (str_buffer)` | — |
| `E0428` | الحاوية '…' استُعملت بعد تحريرها (قيمتها لاشيء) | 3 | `codegen.py (check_freed_container)` | `tests/programs/errors/box_after_free.meem` |
| `E0429` | استعمال القائمة أو القاموس بعد التحرير (…) | 3 | `codegen.py (check_freed_container)` | `tests/programs/memory/kashf_arena_after_aad.meem` |
| `E0430` | استعمال النص بعد التحرير (…) | 3 | `codegen.py (check_str_live)` | `tests/programs/memory/removing_during_passing.meem` |
| `E0431` | تحرير مزدوج: النص حُرّر من قبل (عبر اسم آخر يحمله) | 3 | `codegen.py (emit_free_str)` | `tests/programs/memory/kashf_free_text_twice.meem` |
| `E0443` | الدالة الخارجية '…' أرجعت NULL، والنوع 'نص' لا يكون لاشيء: صرّح بإرجاعها 'نص؟' | 3 | `codegen.py (call_extern)` | — |
| `E0462` | القيمة %llu خارج مدى '…' (من … إلى …) | 3 | `codegen.py (numeric_cast)` | `tests/programs/errors/runtime_tbyay64_no_fits.meem` |
| `E0492` | الموضع %lld في منتصف حرف: القطع بالبايت يكون على حدّ حرف UTF-8 | 3 | `collection_builtins.py (_utf8_boundary_check)` | `tests/programs/errors/jza_bayt_middle_letter.meem` |
| `E0494` | ملفات: الملف استُعمل بعد إغلاقه | 3 | `stdlib/fs.meem` | `tests/programs/errors/file_after_closing_it.meem` |
| `E0534` | مفتاح من النوع '…' غير موجود في القاموس | 3 | `codegen.py (emit_missing_key_error)` | — |

الرسائل: 529، ولها مثال من البرامج المرجعية: 283.
