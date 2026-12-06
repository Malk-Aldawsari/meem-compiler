# عقد الأدوات

ما يعتمد عليه المحرر وأي أداة أخرى تستعمل `meem`. كل ما في هذه الصفحة مستقر: لا يتغير دون رفع رقم العقد.

## الأرقام

| الرقم | أين يظهر | متى يزيد |
|---|---|---|
| **العقد** `contract` | `meem --version --json`، وفي خرج `--list-keywords`/`--list-types`/`--list-modules` | أي تغيير كاسر في أي خرج منظّم، أو في معاني حقوله، أو في رموز الخروج |
| `version` في `--check --json` (اليوم 3) | الخرج نفسه، و`check_json` في `--version --json` | تغيير كاسر في ذلك الخرج |
| `version` في `--list-keywords --json` (اليوم 2) | الخرج نفسه، و`language_info` في `--version --json` | تغيير كاسر في وصف اللغة |
| `version` في `--list-module` و`--list-modules` (اليوم 1) | الخرج نفسه | تغيير كاسر فيه |
| إصدار المجمّع | `meem --version` | كل إصدار |

**إضافة حقل جديد ليست كسراً**: الأداة تتجاهل ما لا تعرفه. حذف حقل، أو تغيير نوعه أو معناه، كسر.
العقد اليوم: **2** (منذ 0.8.0؛ 1 حتى 0.7.x). ما تغيّر في القسم «ما تغيّر في 0.8.0» أدناه.

```
$ meem --version
meem 0.5.0+35c346d
$ meem --version --json
{"name": "meem", "version": "0.5.0", "build": "0.5.0+35c346d", "commit": "35c346d5dd27…", "dirty": false, "contract": 1, "language_info": 2, "check_json": 2, "python": "...", "llvmlite": "...", "bundled": false}
```

- **`version`**: رقم الإصدار `x.y.z` وحده.
- **`build`**: ما يميّز هذا البناء بعينه، وهو ما يطبعه `meem --version`: الإصدار، ثم `+` وأول سبعة أحرف من تجزئة
  الإيداع الذي بُني منه، ثم `.dirty` إن بُني من شجرة فيها تعديل غير مودَع. **للمقارنة بنسخة مثبَّتة قارن `build`**:
  بناءان من إيداعين مختلفين يختلفان فيه ولو تساوى `version`.
- **`commit`** التجزئة كاملة أو `null`، و**`dirty`** منطقي. إن لم تُعرف التجزئة (نسخة منسوخة بلا مستودع ولا ملف
  بناء) كان `build` مساوياً لـ`version`.

`bundled` صواب في الحزمة القائمة بذاتها ([bundle.md](bundle.md)). وبجوار تلك الحزمة ملف `bundle-info.json` فيه
هذه الحقول ومعها `platform` و`commit` و`dirty` و`built`.

**`meem --self-test`** (للمحرر عند البدء): يتحقق أن التثبيت يعمل كله. النجاح سطر واحد على stdout بالصيغة
`meem <build>: check self passed (...)` ورمز خروج 0؛ والفشل سطر `meem: الفحص الذاتي فشل عند «الخطوة»: السبب` **على
stderr** (منذ 0.5.1) ورمز خروج 1. يأخذ نحو ثانية.

السطر النصي ثابت الصيغة: `meem` ثم فراغ ثم `number.number.number`، ثم اختيارياً `+` وسبعة أحرف ست عشرية، ثم اختيارياً `.dirty`.

## رموز الخروج

`0` نجاح · `1` خطأ استعمال أو خطأ داخلي · `2` أخطاء ترجمة (لم يُنفَّذ شيء) · `3` خطأ تشغيل · `4` مع `--debug-mem=fail` وحده: بقي ما لم يُحرَّر عند الخروج (منذ 0.13.0) · `130` أوقفه المستخدم.
التفصيل في [استعمال المجمّع من الطرفية](cli.md).

**المنصات.** الدعم الرسمي لينكس x86-64 وحده. ويندوز وماك **غير مُختبَرَين**: لم يُشغَّل عليهما المجمّع ولا المثبّت ولا
شيء من هذا العقد.

**خطأ التشغيل على stderr.** سطره الأول `[error runtime E0000] file:line:amwd - message` (بلا `file:` في برنامج من ملف واحد، وبلا
المعرّف لرسالة `panic` يكتبها البرنامج؛ المعرّف منذ 0.8.0) ثم نص السطر. إن وقع الخطأ داخل ملف مستورد تبعه سطران: `  pos call in brnamjk: file:line:amwd` ثم نص ذلك السطر؛
وهو موضع في الملف الرئيسي يصلح المحرر للقفز إليه. السطران اختياريان (لا يظهران في خطأ أثناء تهيئة وحدة).

**مجاري الخرج: كل تشخيص على stderr.** stdout لثلاثة أشياء فقط: مخرجات البرنامج، ونتيجة `--json`، وما تطلبه
الأداة صراحةً (`--list-*`، `--version`، `--help`، سطر نجاح `--self-test`، وسطر «لا توجد أخطاء» وتقرير `--fix`).
وعلى stderr: التحذيرات، أخطاء الترجمة (رمز 2)، أخطاء التشغيل (رمز 3)، تقرير `--debug-mem`، **وأخطاء الاستعمال**
(رمز 1: خيار غير معروف، ملف غير موجود، `meem` بلا وسائط)، وسطر فشل `--self-test`، والخطأ الداخلي.

> **تغيّر في 0.5.0:** أخطاء الترجمة في الوضع النصي كانت على stdout وصارت على stderr (ومعها رسائل `--fix` عن
> برنامج فيه أخطاء، وخطأ ترميز الملف، والخطأ الداخلي). **وفي 0.5.1** لحقت بها أخطاء الاستعمال وسطر فشل
> `--self-test`. أداة كانت تقرأ نص الخطأ من stdout تقرؤه الآن من stderr؛ `--check --json` لم يتغير. رمز الخروج
> هو ما يميّز الحالات لا المجرى.

## الفحص: `meem --check --json`

```
meem --check --json file.me
meem --check --json --stdin file.me < المحتوى       # المحتوى من الإدخال؛ «file.me» يحدد الاسم ومجلد الاستيراد
meem --check --json file.me --overlay path=content_file   # ملف مستورَد لم يُحفظ
```

سطر JSON واحد على stdout. رمز الخروج 0 إن لم توجد أخطاء، و2 إن وُجدت.

```json
{
  "version": 3,
  "ok": false,
  "file": "main.me",
  "path": "/project/main.me",
  "summary": {"errors": 1, "warnings": 0},
  "diagnostics": [ { ... } ],
  "imports": [ { ... } ],
  "files": [ { ... } ]
}
```

`path` المسار الكامل للملف الرئيسي، أو `null` حين لا اسم ملف (`--stdin` بلا اسم).

### التشخيص

| الحقل | النوع | المعنى |
|---|---|---|
| `id` | نص أو `null` | **معرّف الرسالة الثابت** (منذ 0.8.0): `E0001` ... من سجلّ `message_ids.py`، لا يتغير بتحسين النص ولا يُعاد استعماله. `null` لرسالة داخلية أو غير مسجَّلة. **للتعرّف على رسالة اعتمد عليه، لا على `message`** |
| `file` | نص | اسم الملف للعرض (قاعدته أدناه) |
| `path` | نص أو `null` | المسار الكامل للملف. **هذا ما تعتمد عليه الأداة**؛ `file` للعرض |
| `severity` | `"error"` / `"warning"` | |
| `advisory` | منطقي | تحذير استشاري: يبقى تحذيراً مع `--strict` (القائمة أدناه) |
| `unsafe` | نص، **يُذكر حين يوجد فقط** | معرّف خطأ المنطقة الخطرة (منذ 0.7.0): `unsafe-required` (عملية خارج `danger`)، `unsafe-disabled` (`--no-unsafe`)، `unsafe-managed` (قيمة مُدارة في ذاكرة خام). غيابه كـ`null` |
| `phase` | `lexical` / `syntax` / `semantic` / `codegen` / `internal` | المرحلة، باسم ثابت |
| `phase_label` | نص | اسم المرحلة كما يُعرض (`lexical` و`syntax` و`semantic` و`codegen` و`warning` و`internal`) |
| `message` | نص | الرسالة |
| `line`، `column` | عدد | يبدآن من 1. `0` حين لا موضع |
| `length` | عدد | طول الموضع بالحروف (نقاط ترميز) |
| `hint` | نص أو `null` | اقتراح الإصلاح |
| `notes` | قائمة نصوص | ملاحظات للعرض |
| `related` | قائمة | مواضع مرتبطة منظَّمة (أدناه) |
| `source_line` | نص أو `null` | نص السطر |

### التحذيرات الاستشارية

تحذير `advisory: true` لا يرقّيه `--strict` إلى خطأ: هو تنبيه إلى ما قد يكون مقصوداً. اليوم **أربعة**:

| الرسالة | متى |
|---|---|
| `هذا الإسناد يُنشئ متغيراً محلياً يحجب المتغير العام 'س'` | إسناد داخل دالة إلى اسم متغير عام معرَّف قبل الدالة، بلا `global x` |
| `fn 'بحث' thjb fn builtin by_name nfsh` | تعريف باسم مدمجة أُضيفت **بعد 0.7.0** (`find` `contains` `insert` `sort` `reverse` `keys` `values` `trim` `starts_with` `ends_with` `c_str` `from_c_str`): برنامج كان صحيحاً مع `--strict` يبقى صحيحاً. الحجب لمدمجات 0.7.0 وما قبلها تحذير عادي |

| `E0471` `لا دليل على تحرير النص 'ن': ...` | **افتراضياً** (منذ 0.13.0، يحلّ محل `E0270` الذي كان مع `--strict` وحده): محلي يُحرَّر في بعض المسارات، أو قبل خروج مبكر، أو يُعاد إسناده في حلقة ولا يُحرَّر السابق |
| `E0473` `'حرر(ك)' yayd list whdha: ...` | **افتراضياً** (منذ 0.13.0): `free` على قائمة من `split` وأجزاؤها لا تُحرَّر |

كل تحذير آخر غير استشاري يصير خطأ مع `--strict`. و**`E0472`** (التسريب المؤكد: حجز محلي في دالة لا يهرب ولا يُذكر في أي
`free`) كان تحذيراً استشارياً في 0.13.0، و**صار خطأ ترجمة منذ 0.14.0** (`severity: "error"`، رمز 2؛ `memory_policy.py`).

### أخطاء مرحلة توليد الكود (`phase: "codegen"`)

تظهر بعد نجاح الفحص الدلالي وقبل تنفيذ أي شيء، برمز الخروج 2. المثال الذي يبلغه المستخدم اليوم: رمز دالة خارجية غير
موجود في مكتبتها (يُفحص قبل التشغيل):

```
[codegen error E0416] line 3:1 - the symbol 'no_such_function_xyz' is not in libm.so.6 (the extern declaration of 'odd')
   3 | extern "m" func odd(x f64) f64 as "no_such_function_xyz"
     | ^~~~~~
  hint: check the C function's name after 'as', and the library's name after 'extern'.
```

`--check` لا يبلغ هذه المرحلة (لا يولّد كوداً)، فهذا الخطأ يظهر عند التشغيل وحده. ما عداه من أخطاء هذه المرحلة شبكة
أمان: برنامج يمرّ من الفحص الدلالي ثم يرفضه المولّد علامة نقص في الفحص يُبلَّغ عنه.

### قيمة `file`

- تشخيص في **الملف الرئيسي**: اسم الملف وحده (`main.me`).
- في **ملف مستورَد داخل مجلد الملف الرئيسي** (أو تحته): مساره نسبةً لذلك المجلد، بفاصل النظام (`tools/texts.me`).
- في **وحدة قياسية**: العلامة الثابتة `<stdlib>/` ثم اسم الملف (`<stdlib>/math.me`)، أياً كان مكان تثبيت المجمّع.
- في **ملف آخر من خارجه** (`MEEM_PATH`، أو مسار مقتبس يصعد بـ`..`): **المسار الكامل**.

`file` هو ما يظهر في الرسائل النصية أيضاً. للمطابقة مع ملف مفتوح استعمل `path` دائماً.

### المواضع المرتبطة `related`

```json
"related": [{"kind": "origin", "file": "shared.me", "path": "/project/shared.me", "line": 3, "column": 15}]
```

| `kind` | متى |
|---|---|
| `origin` | خطأ داخل دالة من ملف آخر عُرض عند موضع الاستدعاء؛ هذا موضعه الأصلي |
| `imported_from` | خطأ في ملف مستورَد («برنامج لا مكتبة»)؛ هذا سطر `import` الذي جلبه |
| `first_definition` | تعريف مكرر؛ هذا التعريف الأول |
| `candidate` | اسم معرَّف في أكثر من ملف مستورَد؛ موضع لكل تعريف |
| `shadowed` | تعريف يحجب اسماً مستورداً؛ هذا التعريف المحجوب |
| `shadowing_definition` | اسم مستورَد استُعمل قبل سطر تعريف محلي يحجبه في الملف كله؛ هذا التعريف المحلي |
| `conflicting_file` | ملف يتعارض اسمه مع وحدة قياسية (`line` = 0) |

`line` و`column` يبدآن من 1، و`0` حين يشير الموضع إلى ملف لا إلى سطر. قيم `kind` جديدة قد تُضاف؛ تجاهل ما لا تعرفه.
النص المقابل يبقى في `notes` للعرض.

### الاستيراد: `imports` و`files`

`imports`: ما يستورده **الملف الرئيسي مباشرة**، بترتيب كتابته:

| الحقل | المعنى |
|---|---|
| `target` | ما كُتب بعد `import` (اسم أو مسار) |
| `quoted` | هل كُتب بين علامتي اقتباس |
| `alias` | الاسم المؤهَّل في هذا الملف (ما بعد `as`، أو اسم الوحدة) |
| `module` | اسم الوحدة (اسم الملف بلا امتداد) |
| `line`، `column` | موضع جملة الاستيراد |
| `file`، `path` | الملف الذي حُلّت إليه (بقاعدة `file` أعلاه) |
| `standard` | هل هي من المكتبة القياسية |

`files`: **كل ملفات البرنامج** (المباشرة وغير المباشرة) بترتيب التحميل، والرئيسي آخرها: `{file, path, standard, main}`.

القائمتان فارغتان إن فشل التحميل نفسه (استيراد غير موجود، خطأ نحوي في ملف): الخطأ في `diagnostics`.

### المحتوى غير المحفوظ

- **الملف المفتوح نفسه**: `--stdin` مع اسمه. الاستيراد يُحل نسبةً لمسار الاسم.
- **ملفات مستوردة غير محفوظة**: `--overlay path=file_almhtwa` لكل ملف (يتكرر؛ ويُقبل `--overlay=path=file`). حيث يحتاج
  المجمّع قراءة «مسار» يقرأ «ملف_المحتوى» بدله. «مسار» قد لا يكون موجوداً على القرص بعد (ملف جديد).
  بهذا لا يحتاج المحرر نسخة ظل للproject: يكتب المحتوى غير المحفوظ في ملفات مؤقتة ويمرر أزواجها.
- المسار يُطابَق بعد حلّه إلى مسار حقيقي. ملف التراكب يُقرأ UTF-8؛ تعذّر قراءته خطأ استعمال (رمز 1).

`--overlay` يعمل مع التشغيل أيضاً، لا مع الفحص وحده.

## وصف اللغة: `meem --list-keywords --json`

مصدر التلوين والإكمال. الحقول: `version`، `contract`، `features`، `file_extension`، `comment`،
`block_comment`، `indent`، `string`، `identifier_stop_chars`، `keywords`، `compound_keywords`، `types`،
`type_forms`، `extern_types`، `constants`، `builtins`، `operators`، `punctuation`.

**التعليقات (منذ 0.18.1):** `comment` علامة تعليق السطر (`"//"`)، وهو نصّ واحد كما كان فلا يكسر
قارئاً قديماً. و`block_comment` حقل مضاف لتعليق الأسطر المتعددة:
`{"open": "/*", "close": "*/", "nested": true, "shebang": "#!"}` — و`nested` يعني أن كل `/*` داخل
التعليق يلزمه `*/` خاصّ به. وإضافة اسم ليست كسراً، فرقم `contract` لم يتغيّر.

### `features`

أسماء ما يدعمه هذا المجمّع من سطر الأوامر؛ الأداة تتحقق من الاسم قبل استعمال الخيار، فتعمل مع إصدار أقدم.
كل اسم خيار بلا `--` إلا ما ذُكر:

| الاسم | المعنى |
|---|---|
| `check` `json` `stdin` `strict` `fix` `debug-mem` `overlay` `no-ffi` `version` `emit-ir` | الخيار بالاسم نفسه |
| `list-keywords` `list-types` `list-modules` `list-module` | أوامر الوصف (`list-deprecated` أُزيل في 0.8.0) |
| `build` | الأمر `meem build` وخرجه `--json` (منذ 0.5.0) |
| `self-test` | `meem --self-test` (منذ 0.5.0 في القائمة) |
| `modules` `ffi` | اللغة تدعم الوحدات (`import`) والدوال الخارجية (`extern`) |
| `errors-on-stderr` | أخطاء الترجمة في الوضع النصي على stderr (منذ 0.5.0). غيابه: إصدار أقدم يكتبها على stdout |
| `usage-on-stderr` | أخطاء الاستعمال (رمز 1) وسطر فشل `--self-test` على stderr (منذ 0.5.1) |
| `program-args` | `meem file.me -- args`: ما بعد `--` يصل البرنامج في `os.args()` (منذ 0.5.1) |
| `build-opt` | `meem build -O`، والحقل `build.optimized` في خرج البناء (منذ 0.5.2) |
| `list-options` | `meem --list-options [--json]` (منذ 0.5.2) |
| `build-o0` | `meem build` محسَّن افتراضياً (O2) و`-O0` يوقفه (منذ 0.6.0). بغيابه: البناء بلا O2 إلا مع `-O` |
| `cpu-native` | `meem build --cpu=native` (منذ 0.6.0) |
| `stack-guard` | تجاوز عمق العودية يلتقطه حارس المكدس: رسالة بلا سطر ولا اسم دالة (منذ 0.6.0) |
| `defer` | الكلمة `closure` (منذ 0.7.0؛ في `--list-keywords` بالدور `defer`) |
| `allocators` | النوع `allocator` والمدمجات `arena` و`tracker` و`reset` و`fixed_buffer`، و`system` و`default` في `constants` (منذ 0.7.0) |
| `unsafe` `low-level` | المنطقة `danger` ومدمجات الطبقة المنخفضة؛ والحقل `unsafe` في التشخيص (أدناه) (منذ 0.7.0) |
| `no-unsafe` | `--no-unsafe`: `danger` خارج المكتبة القياسية خطأ ترجمة (منذ 0.7.0) |
| `bit-operators` | المعاملات `& \| ^ ~ << >>` (منذ 0.7.0؛ في `operators` بالصنف `bitwise`) |
| `no-default-allocator` | الترويسة `no_default` والعلَم `--no-default-allocator` (منذ 0.7.0) |
| `no-system` | الخيار `--no-system`: استيراد `fs` و`os` في برنامج المستخدم خطأ ترجمة (منذ 0.7.0، للملعب) |
| `error-handling` | وجود معالجة أخطاء قابلة للاسترداد: `errors:` و`error.name` والمدمجات (منذ 0.7.0) |
| `errors-as-values` | **صيغة 0.19.0**: الخطأ قيمة إرجاع أخيرة `error?`، والتوقيع `(T, error?)`، وخطأ لا يُفحص خطأ ترجمة؛ و`!T` و`try` و`iferr` و`err_closure` أُزيلت وخرجت من المحجوزات ([design-errors-go.md](design-errors-go.md)). بلا هذا العلَم المجمّع 0.18 أو أقدم |
| `enums` | `enum` (منذ 0.7.0، [enums.md](enums.md)) |
| `c-struct` | `cstruct` و`cstruct packed`، و`pointer[kind C]` في `extern` (منذ 0.7.0) |
| `function-pointer` | النوع `func(...) kind`، واسم الدالة قيمة، والاستدعاء العكسي من C (منذ 0.7.0) |
| `c-string` | النوع `c_str` (مؤشر[طبيعي8]) و`c_str(n[, m])` و`from_c_str(e)`، و`convert` من `raw_pointer` إلى مؤشر (منذ 0.7.0) |
| `call-expression` | استدعاء تعبير قيمته `func(...)`: `q[0](x)` و`z.f(x)` و`pick(1)(9)` (منذ 0.8.0) |
| `enum-iteration` | `for l in color:`، ومفتاح القاموس من التعداد، والتعداد في وحدة مستوردة (منذ 0.8.0) |

إضافة اسم ليست كسراً؛ الأسماء لا تُحذف ولا يتغير معناها ضمن رقم `contract` واحد.

### الكلمات المفتاحية

```json
{"word": "استورد", "aliases": [], "kind": "declaration", "role": "import",
 "description": "...", "opens_block": false, "contextual": false}
```

- **`role`**: دور الكلمة باسم ثابت. **اعتمد عليه، لا على نص `description`** (الوصف للعرض وقد يُعاد صوغه).
- **`contextual`**: كلمة سياقية. مفتاحية في موضعها فقط، واسم عادي في غيره، فلا تُلوَّن كلمة محجوزة حيث هي اسم.
- `opens_block`: سطرها ينتهي بـ`:` ويتبعه جسم بمسافة بادئة.

| `role` | الكلمة | سياقية؟ |
|---|---|---|
| `if`، `else`، `else_if` | `if`، `else`، `elif` | |
| `switch`، `case`، `default_case` | `match`، `case`، `_` | |
| `while`، `for`، `for_in` | `while`، `for`، `in` | |
| `break`، `continue`، `return` | `stop`، `skip`، `return` | |
| `function_definition` | `func` | |
| `struct_definition` | `struct` | |
| `constant_declaration` | `const` | |
| `global_declaration` | `global` | لا: محجوزة منذ 0.11.0 (كانت سياقية) |
| `import` | `import` | لا: محجوزة |
| `alias` | `as` | نعم: بعد هدف `import`، وبعد توقيع `extern` |
| `private_modifier` | `private` | لا: محجوزة منذ 0.11.0 (كانت سياقية) |
| `extern_declaration` | `extern` | لا: محجوزة |
| `and`، `or` | `and`، `or` | |
| `enum_definition`، `error_set` | `enum`، `errors` | لا: محجوزتان منذ 0.11.0 (كانتا سياقيتين) |

الكلمة المحجوزة اسماً (متغيراً أو دالة أو معاملاً أو حقلاً) خطأ نحوي `E0433` منذ 0.11.0. و`try` و`iferr` و`err_closure` خرجت من المحجوزات في 0.19.0 فصارت أسماءً عادية.
والسياقية الباقية: `as` و`unchecked` و`no_default` و`cstruct` و`packed`. و`error` اسم عادي إلا قبل `.`.

أدوار جديدة قد تُضاف مع كلمات جديدة.

### الأنواع

- `types`: أنواع اللغة `{word, description}`، ومنها **`raw_pointer`** (مؤشر من مكتبة C: يُخزَّن ويُمرَّر ويُقارن بـ`nil`).
- `type_forms`: صيغ الأنواع المركّبة `{form, example}` (`list[...]`، `map[...]`، `array[...]`، `pointer[...]`).
- **`extern_types`**: الأنواع المقبولة في تواقيع `extern` وما يقابلها في C: `{word, c_type}`. بعضها أنواع لغة (`i64`، `str`)،
  وبعضها يُكتب في تواقيع `extern` فقط (`owned_str`، `c_str`، `raw_pointer`، `void`؛ و`str?` منذ 0.11.0 بدل `نص_او_لاشيء`
  المزال). والأسماء المزالة في 0.12.0 (`count`، `float`، `size`) ليست فيها: الأحجام بأسمائها (`i8`..`i64`،
  `u8`..`u64`، `f32`، `f64`، `byte`). يُلوَّن نوعاً داخل
  توقيع `extern`، واسماً عادياً خارجه.

`meem --list-types [--json]` يعطي الأقسام الثلاثة وحدها: `{version, contract, types, type_forms, extern_types}`.

### صيغة `extern`

```
extern ["library"] func name(param type, ...) return_type [as "c_name"]
```

سطر واحد بلا `:` ولا جسم. الدالة المصرَّح بها تُستدعى كأي دالة، وتظهر في `--list-module`.

## الوحدات المتاحة: `meem --list-modules [file.me] --json`

ما يجده `import name` من مجلد «file.me» (ويُعدّ هو الملف الرئيسي للproject)، أو من المجلد الحالي إن لم يُذكر ملف.

```json
{"version": 1, "contract": 1, "directory": "/project",
 "modules": [{"name": "math", "origin": "standard", "path": "/.../stdlib/math.me", "shadowed": false}]}
```

- `origin`: `standard` (القياسية) · `local` (مجلد الملف) · `project` (`libraries/`) · `path` (`MEEM_PATH`)، بهذا الترتيب.
- `shadowed`: الاسم نفسه ظهر في مستوى أسبق، فهذا الملف لا يصل إليه `import name`.
- القائمة تضم كل ملف `.me` في تلك المجلدات، ومنها برامج ليست libraries؛ المجمّع لا يميّزها قبل استيرادها.

## وصف وحدة: `meem --list-module name|path --json`

```json
{"version": 1, "module": "math", "file": "/.../math.me", "standard": true,
 "functions": [{"name": "جذر", "usage": "جذر(س كسر)", "params": [{"name": "س", "type": "كسر"}],
                "returns": "كسر", "summary": "...", "doc": ["...", "..."], "line": 12}],
 "structs":   [{"name": "...", "fields": [{"name": "...", "type": "...", "has_default": false}],
                "summary": "...", "doc": [], "line": 3}],
 "constants": [{"name": "باي", "type": "كسر", "summary": "...", "doc": [], "line": 2}]}
```

- العلني فقط؛ ما سُبق بـ`private` لا يظهر. الدوال الخارجية (`extern`) تظهر مع الدوال.
- `doc`: أسطر `///` المتتالية فوق التعريف (كانت `##` حتى 0.18.0)، و`summary` أولها.
- الاسم يُبحث عنه كما يبحث `import name` من المجلد الحالي؛ ما فيه `/` أو ينتهي بـ`.me` مسار.
- **عند الخطأ** (وحدة غير موجودة، خطأ نحوي فيها): رمز الخروج 2، والخرج **بصيغة `--check --json` نفسها**
  (`ok: false` و`diagnostics`)، لا نص حر. ميّز الحالتين بوجود `diagnostics`.

## ملف ليس بترميز UTF-8

`--check --json` (ومعه `--stdin`) على مصدر ليس UTF-8 يطبع **سطر JSON صالحاً** برمز الخروج 2 (منذ 0.6.0؛ قبلها نصاً
على stderr، ومع `--stdin` انهياراً). التشخيص الوحيد فيه:

| الحقل | القيمة |
|---|---|
| `phase` | `lexical` |
| `line`، `column` | سطر أول بايت غير صالح وعموده (بعدد الأحرف قبله في سطره) |
| `message` | `file <name> not btrmyz UTF-8 (byte not2 valid 0xNN at position N)`؛ مع `--stdin` الاسم هو المذكور في الأمر |
| `hint` | تحويل الملف إلى UTF-8 (وذكر Windows-1256) |
| `source_line` | السطر بعد استبدال البايتات غير الصالحة بـ`�` |

وبلا `--json` رسالة نصية على stderr، والرمز 2. ملف **مستورَد** ليس UTF-8 تشخيص `semantic` على سطر `import`، كما كان.

## البناء: `meem build file.me [-o result] --json`

سطر JSON واحد على stdout، بصيغة `--check --json` نفسها (`ok`، `diagnostics`، `imports`، `files`...) ومعها:

```
{"version": 1, "ok": true, "diagnostics": [ ... ], ...,
 "build": {"output": "/مسار/برنامجي", "object": false, "static": true,
           "linker": "/مسار/الرابط", "target": "x86_64-linux-musl", "libraries": []}}
```

| الحقل | المعنى |
|---|---|
| `build` | `null` إن فشل البناء (والسبب في `diagnostics`)، وإلا وصف الناتج |
| `build.output` | المسار الكامل للملف الناتج |
| `build.object` | صواب مع `--emit-obj` (الناتج ملف كائني، و`static` و`linker` عندها `null`) |
| `build.static` | صواب: ملف ساكن بلا اعتماد. خطاء: يعتمد على مكتبة C للنظام وعلى `libraries` |
| `build.linker` | مسار الرابط الذي استُعمل (المضمَّن في الحزمة، أو مجمّع C للنظام) |
| `build.target` | `x86_64-linux-musl` أو `x86_64-linux-gnu`، أو `null` مع مجمّع C للنظام |
| `build.libraries` | libraries C التي طلبتها تصريحات `extern` المستدعاة |
| `build.optimized` | صواب إن بُني بمسار O2 (الافتراضي منذ 0.6.0)، وخطاء مع `-O0`. (في 0.5.2: صواب مع `-O`) |

- `version` هنا نسخة خرج البناء (اليوم 1)، لا نسخة `--check --json`.
- رمز الخروج: 0 بُني الملف، 2 خطأ ترجمة أو ربط (`ok: false`، `build: null`، ولا ملف)، 1 خطأ استعمال (نص لا JSON).
- فشل الربط تشخيص بلا موضع (`line` = 0)، `phase` = `codegen`.
- بلا `--json`: لا يُطبع شيء عند النجاح؛ التحذيرات على stderr وأخطاء الترجمة كما في التشغيل.
- الملف المبني يُشغَّل مباشرة (`./myprogram`)؛ مخرجاته ورموز خروجه وأخطاء تشغيله بصيغة التشغيل المباشر نفسها.
  التفاصيل في [build.md](build.md).

## خيارات سطر الأوامر: `meem --list-options --json`

للأداة التي تبني سطر أوامر المجمّع أو تعرض خياراته، بدل أن تحفظها:

```
{"version": 1, "contract": 1,
 "options": [
   {"name": "-O0", "takes_value": false, "value": null, "value_optional": false, "repeatable": false,
    "scope": "build", "since": "0.6.0", "description": "بناء بلا تحسين O2: أسرع بناءً وأبطأ تنفيذاً ..."},
   {"name": "--overlay", "takes_value": true, "value": "مسار=ملف", "value_optional": false, "repeatable": true,
    "scope": "check", "since": null, "description": "..."}, ...]}
```

| الحقل | المعنى |
|---|---|
| `name` | الخيار كما يُكتب (`--strict`، `-o`، `--`) |
| `takes_value` | هل يأخذ قيمة |
| `value` | وصف القيمة للعرض (`file`، `path=file`)، أو `null` |
| `value_optional` | القيمة اختيارية وتُكتب بصيغة `khyar=value` (`--emit-ir`، `--emit-ir=file`) |
| `repeatable` | يتكرر في السطر الواحد |
| `scope` | أين يعمل: `run` (التشغيل، ومعه البناء)، `build` (مع `build` وحده)، `check` (مع `--check`)، `tool` (أمر مستقل)، `any` |
| `since` | الإصدار الذي أُضيف فيه. `null`: سبق سجل التغييرات (0.4.0 أو قبله) |
| `description` | سطر وصف بالعربية |

- القائمة هي نفسها ما يقبله المحلل (مصدر واحد في `main.py`): خيار ليس فيها خطأ استعمال، وخيار فيها مقبول.
- إضافة خيار ليست كسراً. الأداة تتحقق من وجود الخيار في القائمة (أو من اسمه في `features`) قبل استعماله.
- بلا `--json`: قائمة نصية للقراءة.

## ما تغيّر في 0.8.0 (للمحرر والموقع)

المرجع الكامل لما تحتاجه أداة كانت تعمل مع 0.7.0. كل مثال أدناه خرج المجمّع الفعلي (`meem 0.8.0+36cff0b`).

### 1. الأرقام وكيف تعرف الأداة أنها أمام 0.8

| الرقم | 0.7.0 | 0.8.0 | أين |
|---|---|---|---|
| `contract` | 1 | **2** | `meem --version --json`، وخرج `--list-keywords` و`--list-types` و`--list-modules` و`--list-options` |
| `check_json` (`version` في `--check --json`) | 2 | **3** | `--version --json` والخرج نفسه |
| `language_info` (`version` في `--list-keywords --json`) | 2 | 2 | لم يتغير: الإضافات فيه حقول جديدة |
| `version` في `--list-module(s)` | 1 | 1 | |
| `version` في `--list-options --json` | 1 | 1 | خياران أقل (أدناه) |
| `version` في `meem build --json` | 1 | 1 | |

```
$ meem --version --json
{"name": "meem", "version": "0.8.0", "build": "0.8.0+36cff0b", "commit": "36cff0b20e660dd924f855250024020a5899b4e5",
 "dirty": false, "contract": 2, "language_info": 2, "check_json": 3, ...}
```

الأداة تفحص `contract` أولاً: 2 يعني كل ما في هذا القسم. وللتفصيل تفحص `features` (القسم 6).

### 2. التشخيص: الحقل `id` (جديد)

كل تشخيص في `--check --json` فيه `id` أولَ حقوله: نص `E` ثم أربعة أرقام، أو `null`.

```json
{"version": 3, "ok": false, "file": "example.me", "path": "/project/example.me",
 "summary": {"errors": 1, "warnings": 1},
 "diagnostics": [
  {"id": "E0274", "file": null, "severity": "warning", "phase": "semantic", "phase_label": "semantic",
   "message": "this expression does no work as a statement of its own", "line": 2, "column": 3, "length": 1,
   "hint": "use print(...) to show the value, or assign it to a variable.", "notes": [], "related": [],
   "path": "/project/example.me", "source_line": "x + 1", "advisory": false},
  {"id": "E0138", "file": null, "severity": "error", "phase": "semantic", "phase_label": "semantic",
   "message": "the variable 'not_defined' is not defined in this scope", "line": 3, "column": 7, "length": 11, ...}],
 "imports": [], "files": [...]}
```

- **ثابت**: لا يتغير بتحسين نص الرسالة، ولا يُعاد استعماله لرسالة أخرى؛ رسالة حُذفت يُحجز معرّفها (`RETIRED` في
  `message_ids.py`). **للتعرّف على رسالة بعينها (لون، رابط إلى شرحها، تجاهل) اعتمد على `id` لا على `message`.**
- **`null`** لثلاث حالات فقط: خطأ داخلي في المجمّع (`phase: "internal"`)، ورسالة `panic` يكتبها البرنامج نفسه (خطأ
  تشغيل، لا يظهر في `--check`)، ورسالة لم تُسجَّل (لا ينبغي أن تحدث: `tests/test_message_ids.py` يفشل حينها).
- السجلّ اليوم 538 معرّفاً (527 رسالة حيّة و11 محجوزة في `RETIRED`)؛ والقائمة الكاملة بمعرّفاتها ونصوصها ومراحلها في فهرس الكتاب
  (`docs/handbook/errors/catalog.md`، عمود «المعرّف»).
- **الموقع:** فهرس الكتاب كان يشتق معرّفاً مؤقتاً من نص الرسالة (`M47EAAE`)؛ صار المعرّف الثابت (`E0274`). مراسي صفحة
  الفهرس المبنية على المعرّف المؤقت تتغير مرة واحدة الآن ثم تثبت.

### 3. التشخيص النصي: المعرّف في الوسم

السطر الأول من كل تشخيص على stderr يحمل المعرّف بعد اسم المرحلة:

```
[semantic error E0138] line 3:7 - the variable 'not_defined' is not defined in this scope
[semantic warning E0274] line 2:3 - this expression does no work as a statement of its own
[runtime error E0321] line 2:7 - the index 5 is out of bounds (the size is 1)
[runtime error E0405] line 8:1 - a double free: the slot was made on line 4 and freed on line 6
[error in the file E0384] line 1 - the file x.me is not UTF-8 (an invalid byte 0xff at position 10)
[runtime error] line 1:1 - stopped                ← panic("stopped") من البرنامج: بلا معرّف
```

أداة تحلل النص تقبل الوسم بالنمط:

```
^\[(خطأ|تحذير) (لفظي|نحوي|دلالي|توليد الكود|تشغيل|في الملف|داخلي في المجمّع)( E[0-9]{4})?\]
```

ما بعد الوسم (الموضع ثم ` - ` ثم الرسالة، وسطر الشيفرة، و`note:` و`hint:`) كما كان. والأفضل لكل أداة: `--check --json`.

### 4. ما حُذف (كاسر)

| ما حُذف | كان | الأداة |
|---|---|---|
| `deprecated` في كل تشخيص | نص أو `null` | لا تقرأه |
| `summary.deprecated` | عدد | `summary` فيه `errors` و`warnings` وحدهما |
| `--list-deprecated` و`--deny-deprecated` | خياران | لم يعودا في `--list-options`؛ تمريرهما خطأ استعمال، رمز الخروج **1** |
| `deny-deprecated` و`list-deprecated` في `features` | | تحقق من الميزة قبل الخيار، كما كان |

### 5. الصيغ المهجورة صارت أخطاء ترجمة

برنامج 0.7 كان يُترجم بتحذير فيها؛ اليوم رمز الخروج **2** وتشخيص `severity: "error"`. تلميح كلٍّ منها ينتهي بـ
`(aw start --fix fyktbha ank)`.

| المعرّف | الرسالة | المثال |
|---|---|---|
| `E0398` | `… بلا نوع عناصر` (قائمة أو قاموس) | `q = []` |
| `E0392` | `الصيغة القديمة لتعريف المصفوفة أُزيلت` | `m[3] = [1, 2, 3]` |
| `E0391` | `field '…' in alhykl '…' no kind` | `struct point:` ثم `    x` |
| `E0110` | `الحقل '…' من الهيكل '…' بلا قيمة افتراضية ويجب تمرير قيمته` | حقل لم تُمرَّر قيمته (كان يُملأ بالصفر) |

```
[خطأ دلالي E0398] سطر 1:5 - قائمة فارغة بلا نوع عناصر
   1 | ق = []
     |     ^
  تلميح: حدّد النوع عند التعريف، مثل: الاسم قائمة[نص] = [] (أو شغّل --fix فيكتبها عنك)
```

`meem --fix file.me` يكتب `file_fixed.me` (رمز 0) ما دام لا خطأ في الملف غير هذه الصيغ؛ وإلا رمز 2 وسطر يقول ذلك.
**المحرر**: زر «إصلاح» يناسب هذه التشخيصات بالتحديد (معرّفاتها أعلاه).

### 6. `--list-keywords --json`: ما أُضيف

| الحقل | القيمة | للأداة |
|---|---|---|
| `features` | أُضيفت `call-expression` و`enum-iteration` و`message-ids` و`numeric-escapes`، وحُذفت `deny-deprecated` و`list-deprecated` | |
| `string.escapes` | `["\"", "'", "0", "\\", "n", "r", "t"]`: أُضيف `r` | |
| `string.numeric_escapes` | **جديد**: `{"x": 2, "u": 4}` | عدد الأرقام الست عشرية بعد `\x` و`\u` |
| `builtins` | أُضيف `sort_by` (`sort_by(list, before)`) | |
| `operators` | لم يتغير | |

تلوين الصيغ داخل النص والرمز بالنمط: `\\([nrt0\\'"]|x[0-9A-Fa-f]{2}|u[0-9A-Fa-f]{4})`. وصيغة رقمية ناقصة (`"\x4"`)
خطأ لفظي عند موضعها؛ وغير ذلك من `\` وحرف يبقى كما كُتب.

### 7. الوحدات (`--list-modules` و`--list-module`)

| الوحدة | الجديد |
|---|---|
| `path` | **وحدة جديدة**: `join(first, second[, m])`، `file_name(path)`، `dir_name(path)`، `extension(path)`؛ نصوص فقط، مسموحة مع `--no-system` |
| `math` | `format_int(z, width, asfar[, m])` |
| `os` | `format_date(tt[, m])`، `sleep(mlly)` |
| `fs` | `read_lines` تزيل `\r` من آخر السطر |

المخصص الأخير الاختياري في التوقيع (`m allocator`) كما في سائر المكتبة. **الملعب**: `path` تُستورد فيه (`--no-system`
يمنع `fs` و`os` وحدهما).

### 8. تقرير `--debug-mem`

الكتل الباقية مجمَّعة بموضع الحجز بدل كتلة في كل سطر (التفصيل في القسم التالي):

```
[memory] note: blocks not freed from default: 1000 (26890 bytes), returned to the system at exit
  line 3: 1000 blocks, 26890 bytes
  hint: a repeated allocation on one line (a loop, most likely) is returned with  closure free(...)  right after it is made, or with an arena for the stage
```

سطر الموضع: `  [file, ]line x: <count> block(s), <size> bytes`، وعدد الكتل مفرداً أو جمعاً (`1 block`، `2 blocks`).
أداة تقرأ الحجم تأخذ آخر عدد قبل `bytes`.

### 9. تحذير استشاري جديد مع `--strict`

`E0270`: `text '…' ybna in all round from almkhss default wla yhrr: ybqa klh hta khrwj program`، بـ`advisory: true`؛
يظهر مع `--strict` وحده، ولا يمنع التنفيذ.

### 10. ما لم يتغير

رموز الخروج (0 و1 و2 و3)، و`related` و`imports` و`files`، ومعنى `file` و`path`، و`--list-types`، و`meem build --json`.
وسلوك البرامج الصحيحة بلا تحذير في 0.7: كما هو، إلا ناتج `"\x.."` و`"\u...."` و`"\r"` في النصوص (صارت صيغاً).

## ما تغيّر في 0.14.0 (للمحرر والموقع)

- **`E0472` خطأ** (`severity: "error"`، رمز 2)، لم يعد تحذيراً استشارياً.
- **`features`** الجديدة في `--list-keywords --json`: `number-bases`، `enum-values`، `opaque-c-struct`، `tuples`، `optional-struct`،
  `file-reader-writer`، `binary-files`، `text-bytes`، `system-error`، `fallible-function-pointers`. **لا كلمة جديدة** في `keywords`.
- **الحرفيات** `0x...` و`0b...` أعداد (التلوين)، والحرفية الناقصة `E0475` (`phase: "lexical"`).
- **نوع الصف** يظهر في الرسائل بصيغته المكتوبة `(outside i64, rest i64)`، ونوع الهيكل `struct name` كما كان.
- **المعرّفات الجديدة** `E0474`–`E0495`، و`E0116` اعتُزل؛ والفهرس في [handbook/errors/catalog.md](handbook/errors/catalog.md).
- لا تغيير في العقد (`contract` يبقى 2) ولا في `--check --json` (3) ولا في رموز الخروج.

## ما تغيّر في 0.13.0 (للمحرر والموقع)

لا كسر في `contract` (2) ولا `check_json` (3) ولا `language_info` (2). الجديد:

- **تحذيرات الذاكرة افتراضية** (`E0471`، `E0472`، `E0473`، استشارية: `advisory: true`)، و`E0270` أُزيل (في `RETIRED`): محرر
  يعرض التحذيرات يراها في برامج كانت بلا تحذير. ونصوصها وقواعدها في [design-memory-visibility.md](design-memory-visibility.md).
- **`--debug-mem=fail`** (في `--list-options`: `value` «fail» اختيارية): بعد التقرير، ما بقي عند الخروج يُنهي التشغيل **برمز 4**
  وسطر `[memory] --debug-mem=fail: n left unfreed at exit, so the run failed`. وقيمة غير `fail` خطأ استعمال (رمز 1).
- **تقرير `--debug-mem`**: المواضع كلها حتى 256 (كانت عشرة)، وسطر الموضع قد يحمل **موضع النداء**:
  `  [file, ]line x[ (ndaa from [file, ]line n)]: <count blocks>, <size> byte`. أداة تقرأ الحجم تأخذ آخر عدد قبل `byte` كما كانت.
- **`remove(map, key)` ترجع قيمة** (نوعها في `--list-keywords`: «نوع قيم القاموس»)، و`copy` تقبل النص.

## ما تغيّر في 0.10.0 (للمحرر والموقع)

لا كسر في العقد: `contract` 2، و`check_json` 3، و`language_info` 2. الجديد:

- **الخيار `--release`** (في `--list-options`، `since` 0.10.0)، و`--debug` صار يشمل كاشف الذاكرة. والمحرر الذي يشغّل
  `meem program.me` يحصل على الكاشف افتراضياً: الاستعمال بعد التحرير خطأ تشغيل برمز 3 (`E0428` و`E0429` و`E0430` و`E0431`،
  في الفهرس كغيرها) بدل ناتج خاطئ أو سقوط. والتشغيل أبطأ وأثقل ذاكرة؛ ومن يقيس الأداء يمرّر `--release`.
- تقرير `--debug-mem` بصيغته؛ ولا تقرير بلا `--debug-mem` (الكاشف الافتراضي لا يطبع شيئاً عند النهاية).

## ما تغيّر في 0.9.1 (للمحرر والموقع)

لا شيء: العقد والأرقام و`features` والرسائل كما في 0.9.0. الجديد في الحزمة ملفا الرخصة `LICENSE` و`LICENSE.en` في جذرها.

## ما تغيّر في 0.9.0 (للمحرر والموقع)

لا شيء في العقد: `contract` 2، و`check_json` 3، و`language_info` 2، وقائمة `features` نفسها، كما في 0.8.0. الجديد للأدوات
رسالتان بمعرّفيهما فقط، في الفهرس كغيرهما: `E0427` (خطأ تشغيل برمز 3، «نفدت الذاكرة: تعذّر حجز ذاكرة نص») بدل سقوط
البرنامج، و`E0385` («البرنامج أعقد مما يدعمه المجمّع»، رمز 2) يظهر الآن لسلسلة استدعاء عميقة جداً كانت «خطأ داخلي» (رمز 1).

## تقرير الذاكرة: `--debug-mem`

على stderr عند النهاية الطبيعية للبرنامج، وصيغته ثابتة:

```
[memory] slots not freed: 2 of 3 (24 bytes)
  main.me, line 5: pointer[i64] × 1
  line 9: pointer[struct node] × 1
```

أو `[memory] every slot was freed (3 of them).`

- **لا يُطبع شيء إن لم يحجز البرنامج أي خانة** (`new`).
- **بعده تقرير المخصصات** (منذ 0.7.0؛ «القيم المُدارة» لم تعد: لا عدّ مراجع). لكل مخصص بقي فيه ما لم يُحرَّر:

  ```
  [memory] note: blocks not freed from default: 3 (88 bytes), returned to the system at exit
    line 7: 2 blocks, 25 bytes
  [memory] alert: blocks not freed from the tracker made on line 2: 1 (8 bytes)
    main.me, line 3: 1 block, 8 bytes
  ```

  «معلومة» لما بقي من الافتراضي (القرار 5)، و«إنذار» لمخصص صريح (كاشف، أو النظام مع `--debug-mem`). تحت كلٍّ مواضع
  الحجز (منذ 0.8.0): لكل سطر عدد كتله وحجمها كله، الأكبر أولاً، حتى 256 موضعاً (كانت عشرة قبل 0.13.0) ثم `wmwada akhra: n block (hh byte)`، وموضع النداء لما حُجز داخل دالة (منذ 0.13.0)؛
  وللافتراضي سطر `hint:` إن تكرر حجز في سطر واحد. لا يُطبع شيء لمخصص لم يبقَ فيه شيء. والكاشف الصريح يبلّغ أيضاً عند `reset` له.
  `MEEM_RC_REPORT` لا أثر له منذ 0.7.0 (كان يطبع سطر «كل القيم المُدارة حُرّرت»).
- اسم الملف يسبق السطر في برنامج متعدد الملفات فقط.
- لا تقرير عند خطأ تشغيل. رمز الخروج لا يتغير بالتسريب، إلا مع `--debug-mem=fail` (رمز 4، منذ 0.13.0).

### أخطاء الذاكرة التي يكشفها `--debug-mem`

خطأ تشغيل عادي (stderr، رمز الخروج 3) بصيغة أخطاء التشغيل نفسها؛ الرسالة تذكر أين أُنشئت الخانة وأين حُرّرت:

```
[خطأ تشغيل E0405] سطر 8:1 - تحرير مزدوج: أُنشئت الخانة في السطر 4 وحُرّرت في السطر 6
  حرر(ب)
```

```
[خطأ تشغيل E0402] سطر 7:6 - استعمال مؤشر بعد تحريره: أُنشئت الخانة في السطر 2 وحُرّرت في السطر 5
  اطبع(محتوى(ب))
```

| الخطأ | نص ثابت في الرسالة | متى |
|---|---|---|
| تحرير مزدوج | `free double:` | `free` على خانة حُرّرت من قبل، بأي اسم |
| استعمال بعد التحرير | `use pointer after thryrh:` | قراءة أو كتابة عبر مؤشر حُرّرت خانته، بأي اسم |

- بعد النقطتين دائماً `anshyt slot in line N freed_it in line M`؛ وفي برنامج متعدد الملفات
  `anshyt slot in file:N freed_it in file:M`.
- السطر الأول يحمل موضع الخطأ نفسه (سطر:عمود، ومع اسم الملف في برنامج متعدد الملفات)، والثاني نص ذلك السطر.
- بلا `--debug-mem`: `free(m)` ثم `free(m)` بالاسم نفسه خطأ تشغيل «تحرير مؤشر قيمته لاشيء (هل حُرّر من قبل؟)» لأن
  `free` يجعل وسيطه `nil`؛ أما عبر اسم آخر فالسلوك غير معرَّف (وهذا ما يكشفه الخيار).
- كل سطر يبدأ بـ`[memory]` أو بمسافتين، فيُميَّز عن مخرجات البرنامج (التي على stdout).

## ما يحتاجه المحرر من FFI

- **`extern` كلمة محجوزة** (`role: extern_declaration`، `contextual: false`): لا تصلح اسماً.
- **`raw_pointer` نوع** في `types`، كبقية الأنواع.
- **`extern_types`** في وصف اللغة: أنواع تواقيع `extern`. تظهر في `--list-keywords` و`--list-types` (نصاً و JSON).
- **`as`** بعد توقيع `extern` يتبعها نص (اسم الدالة في C)، وبعد هدف `import` يتبعها اسم.
- المدمجة **`panic`** في `builtins` كغيرها.
- الخيار `--no-ffi` في `features` (`no-ffi`): للتشغيل في وضع لا يثق بالبرنامج.

## ما ليس في العقد

- نص الرسائل والتلميحات والأوصاف العربية: للعرض، وقد يُعاد صوغه.
- الخرج النصي (بلا `--json`) لـ`--check` و`--list-*`.
- ملف `.ll` الناتج عن `--emit-ir`.
- ترتيب المفاتيح داخل كائن JSON.
