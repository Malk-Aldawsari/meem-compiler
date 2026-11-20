# my_compiler/scripts/gen_handbook.py
"""
يولّد صفحات الكتاب المرجعي التي مصدرها الكود نفسه (docs/handbook/README.md):

  stdlib/builtins.md       المدمجات: الصيغة والوصف من builtin_funcs.BUILTINS، ومثال مشغَّل لكل منها (BUILTIN_EXAMPLES)
  stdlib/<وحدة>.md          كل وحدة قياسية من meem --list-module --json، وأمثلة «مثال: تعبير ← ناتج» في توثيقها مشغَّلة
  errors/catalog.md        كل رسالة خطأ وتحذير في مصادر المجمّع والمكتبة، بمرحلتها ورمز خروجها وموضعها، ومثال يسببها
                           من البرامج المرجعية إن وُجد
  tools/options.md         خيارات سطر الأوامر من meem --list-options --json
  examples/manifest.json   كل مثال مشغَّل في الكتاب وفي examples/: ناتجه ورمز خروجه والإصدار الذي يعمل فيه

الاستعمال (من مجلد lang):  .env/bin/python -m my_compiler.scripts.gen_handbook
tests/test_docs.py يشغّل كل مثال ويقارنه، ويتحقق أن الصفحات المولَّدة والبيان مطابقة لما يولّده هذا الملف الآن.
"""

import ast
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT = os.path.dirname(ROOT)
HANDBOOK = os.path.join(ROOT, "docs", "handbook")
# حزمة الإصدار التي يُقارن بها كل مثال؛ MEEM_RELEASE لحزمة في غير dist/ (مثل حزمة الإصدار المفكوكة)
RELEASE = os.environ.get("MEEM_RELEASE") or os.path.join(ROOT, "dist", "meem-linux-x86_64", "meem")
PAIR = re.compile(r"```ميم\n(.*?)```\s*\n\s*```(الناتج|خطأ)\n(.*?)```", re.S)

sys.path.insert(0, PROJECT)
from my_compiler import language                          # noqa: E402  (يسجّل كل المدمجات)
from my_compiler import __version__ as DEV_VERSION         # noqa: E402  (إصدار الشجرة: ما ليس في حزمة الإصدار)
from my_compiler.builtin_funcs import BUILTINS             # noqa: E402


def release_version():
    """رقم إصدار حزمة المقارنة نفسها (`meem --version`)، لا ثابتاً مكتوباً باليد يتقادم مع كل إصدار."""
    try:
        out = subprocess.run([RELEASE, "--version"], capture_output=True, text=True, timeout=120).stdout
    except (OSError, subprocess.SubprocessError):
        return DEV_VERSION
    found = re.search(r"(\d+\.\d+\.\d+)", out)
    return found.group(1) if found else DEV_VERSION


RELEASE_VERSION = release_version()

# مثال لكل مدمجة: مصدر يُشغَّل ويُسجَّل ناتجه
BUILTIN_EXAMPLES = {
    # النص بالبايت (0.14.0)
    "طول_بايت": 'اطبع(طول("ميم"), " ", طول_بايت("ميم"))',
    "بايت_عند": 'اطبع(بايت_عند("abc", 1))',
    "جزء_بايت": 'اطبع(جزء_بايت("ميم: 3", 0, 6))',
    "بحث_بايت": 'اطبع(بحث_بايت("ميم: 3", ":"), " ", بحث_بايت("ميم", "x"))',
    "بايتات_نص": 'ش = بايتات_نص("ab")\nاطبع(ش)\nحرر(ش)',
    "نص_من_بايتات": 'ش = بايتات_نص("ميم")\nاطبع(نص_من_بايتات(ش) والا "؟")\nحرر(ش)',
    "اطبع": 'اطبع("س = ", 3, " ", [1, 2], " ", صواب)',
    "طول": 'اطبع(طول("مرحبا"), " ", طول([1, 2, 3]), " ", طول({"ا": 1}))',
    "اضف": 'ق = [1]\nاضف(ق, 2)\nاطبع(ق)',
    "اقرأ": 'س = اقرأ()\nاطبع("[", س, "]")',
    "حلل": 'اطبع((حلل("42", عدد64) والا 0) + 1, " ", حلل("س", عدد64) والا -1, " ", حلل("300", بايت) والا 0, " ", حلل("2.5", كسر64) والا 0.0)',
    "ملتف": 'اطبع(ملتف(300, بايت), " ", ملتف(-1, طبيعي16))',
    "جمع_ملتف": 'اطبع(جمع_ملتف(عدد8(127), عدد8(1)), " ", جمع_ملتف(طبيعي8(250), 10))',
    "طرح_ملتف": 'اطبع(طرح_ملتف(طبيعي8(0), 1))',
    "ضرب_ملتف": 'اطبع(ضرب_ملتف(طبيعي8(16), 16), " ", ضرب_ملتف(عدد64(4611686018427387904), 2))',
    "نص": 'اطبع(نص(12) + نص(0.5) + نص(صواب))',
    "يوجد": 'ق = {"ا": 1}\nاطبع(يوجد(ق, "ا"), " ", يوجد(ق, "ب"))',
    "احذف": 'ق = {"ا": 1, "ب": 2}\nاحذف(ق, "ا")\nل = [10, 20, 30]\nاحذف(ل, 1)\nاطبع(ق, " ", ل)',
    "نسخ": 'ا = [[1], [2]]\nب = نسخ(ا)\nاضف(ب[0], 9)\nاطبع(ا, " ", ب)',
    "قائمة_من": 'ساحه = ساحة(الافتراضي)\nق = قائمة_من([1, 2, 3], ساحه)\nاطبع(ق)\nاعد(ساحه)',
    "خطا_قاتل": 'اطبع("قبل")\nخطا_قاتل("توقف هنا")',
    "جديد": 'م = جديد(41)\nاطبع(محتوى(م) + 1)\nحرر(م)',
    "محتوى": 'م = جديد("نص")\nاطبع(محتوى(م))\nحرر(م)',
    "حرر": 'م = جديد(1)\nحرر(م)\nاطبع(م == لاشيء)',
    "قص": 'اطبع(قص("مرحبا بالعالم", 0, 5), "|", قص("مرحبا", 2))',
    "تقسيم": 'اطبع(تقسيم("ا,ب,,ج", ","))',
    "دمج": 'اطبع(دمج(["ا", "ب", "ج"], " - "))',
    "استبدال": 'اطبع(استبدال("قطة وقطة", "قطة", "كلب"))',
    "حروف_كبيرة": 'اطبع(حروف_كبيرة("Meem ميم"))',
    "حروف_صغيرة": 'اطبع(حروف_صغيرة("MEEM ميم"))',
    "دمج_نصوص": 'ن = دمج_نصوص("س = ", 3, "، ص = ", 4.5)\nاطبع(ن)',
    "جزء": 'ن = "مرحبا بالعالم"\nاطبع(جزء(ن, 6), "|", جزء(ن, 0, 5))',
    "مدى": 'لكل ع في مدى(0, 3):\n    اطبع(ع)',
    "ساحة": 'ساحه = ساحة(الافتراضي)\nخاتمه اعد(ساحه)\nق = تقسيم("ا ب ج", " ", ساحه)\nاطبع(ق)',
    "كاشف": 'ك = كاشف(الافتراضي)\nم = جديد(1, ك)\nحرر(م, ك)\nاعد(ك)\nاطبع("لا تسريب")',
    "مخزن_ثابت": 'خطر:\n    خام = احجز(بايت, 256)\n    م = مخزن_ثابت(خام)\n    خ = جديد(7, م)\n    اطبع(محتوى(خ))\n    اعد(م)\n    حرر(خام)',
    "اعد": 'ساحه = ساحة(الافتراضي)\nق = قائمة_من([1, 2], ساحه)\nاطبع(طول(ق))\nاعد(ساحه)',
    "احجز": 'ش = احجز(عدد32, 3)\nش[0] = 7\nاطبع(ش, " ", طول(ش))\nحرر(ش)',
    "حاول_احجز": 'ش = حاول_احجز(عدد64, 4) والا خ:\n    خطا_قاتل("لا ذاكرة")\nاطبع(طول(ش))\nحرر(ش)',
    "احجز_خام": 'خطر:\n    م = احجز_خام(عدد64, 2)\n    م[1] = 5\n    اطبع(م[0] + م[1])\n    حرر(م)',
    "حجم_النوع": 'اطبع(حجم_النوع(عدد64), " ", حجم_النوع(عدد32), " ", حجم_النوع(بايت))',
    "نص_سي": 'خ = نص_سي("ميم")\nخطر:\n    اطبع(من_نص_سي(خ), " ", خ[0])\nحرر(خ)',
    "من_نص_سي": 'خ = نص_سي("سي")\nخطر:\n    اطبع(طول(من_نص_سي(خ)))\nحرر(خ)',
    "شريحة": 'خطر:\n    م = احجز_خام(عدد64, 3)\n    ش = شريحة(م, 3)\n    ش[2] = 9\n    اطبع(ش)\n    حرر(م)',
    "شريحة_خام": 'خارجي داله نسخة(ن نص) مؤشر_خام باسم "strdup"\nخارجي داله احرر_c(م مؤشر_خام) فراغ باسم "free"\nخام = نسخة("abc")\nخطر:\n    ش = شريحة_خام(خام, بايت, 3)\n    اطبع(ش)\nاحرر_c(خام)',
    "قطعة": 'ش = احجز(عدد64, 5)\nش[3] = 3\nاطبع(قطعة(ش, 2, 4))\nحرر(ش)',
    "حوّل": 'خطر:\n    م = احجز_خام(طبيعي8, 8)\n    م[0] = 1\n    ع = حوّل(م, مؤشر[عدد64])\n    اطبع(ع[0])\n    حرر(م)',
    "عدد8": 'اطبع(عدد8(100), " ", طبيعي8(255))',
    "عدد16": 'اطبع(عدد16(-30000))',
    "عدد32": 'اطبع(عدد32(2000000000))',
    "طبيعي8": 'خطر:\n    اطبع(بلا_فحص طبيعي8(256 + 7))',
    "طبيعي16": 'اطبع(طبيعي16(65535))',
    "طبيعي32": 'اطبع(طبيعي32(4000000000))',
    "طبيعي64": 'اطبع(طبيعي64(9223372036854775807))',
    "كسر32": 'اطبع(كسر32(0.1))',
    "انتهى_الدخل": 'اسطر = 0\nطالما صواب:\n    اذا انتهى_الدخل():\n        توقف\n    س = اقرأ()\n    اسطر += 1\nاطبع("اسطر: ", اسطر)',
    "بحث": 'اطبع(بحث("مرحبا بالعالم", "بال"), " ", بحث([5, 7, 9], 9), " ", بحث([1], 4))',
    "يحوي": 'اطبع(يحوي("ميم", "ي"), " ", يحوي([1, 2], 3), " ", يحوي({"ا": 1}, "ا"))',
    "قص_الفراغات": 'اطبع("[", قص_الفراغات("  نص  \\n"), "]")',
    "يبدأ_بـ": 'اطبع(يبدأ_بـ("مرحبا", "مر"), " ", يبدأ_بـ("مرحبا", "حبا"))',
    "ينتهي_بـ": 'اطبع(ينتهي_بـ("ملف.txt", ".txt"), " ", ينتهي_بـ("ملف.txt", ".م"))',
    "ادرج": 'ق = [1, 3]\nادرج(ق, 1, 2)\nادرج(ق, 3, 4)\nاطبع(ق)',
    "رتب": 'ق = [3, 1, 2]\nرتب(ق)\nن = ["ب", "ا"]\nرتب(ن)\nاطبع(ق, " ", ن)',
    "اعكس": 'ق = [1, 2, 3]\nاعكس(ق)\nاطبع(ق)',
    "رتب_ب": ('هيكل شخص:\n    اسم نص\n    عمر عدد64\nداله اصغر(ا شخص, ب شخص) منطقي:\n    ارجع ا.عمر < ب.عمر\n'
              'ن = [شخص("علي", 30), شخص("منى", 25), شخص("سارة", 30)]\nرتب_ب(ن, اصغر)\n'
              'لكل ش في ن:\n    اطبع(ش.اسم, " ", ش.عمر)'),
    "مفاتيح": 'ق = {"ا": 1, "ب": 2}\nاطبع(مفاتيح(ق))',
    "قيم": 'ق = {"ا": 1, "ب": 2}\nاطبع(قيم(ق))',
}
# مثال مشغَّل لكل دالة وثابت في الوحدات لا يكفيه «مثال: ← » في توثيقه (يُضاف بعد التوثيق في صفحة الوحدة)
MODULE_EXAMPLES = {
    ("ملفات", "اقرأ_ملف"): ('استورد ملفات\nجرّب ملفات.اكتب_ملف("ملاحظة.txt", "سطر اول\\nسطر ثان\\n")\n'
                          'ن = جرّب ملفات.اقرأ_ملف("ملاحظة.txt")\nاطبع(طول(ن), " حرفاً")\n'
                          'غائب = ملفات.اقرأ_ملف("غائب.txt") والا خ:\n    اطبع("تعذّرت القراءة: ", خ)\n    ""'),
    ("ملفات", "اكتب_ملف"): ('استورد ملفات\nجرّب ملفات.اكتب_ملف("ناتج.txt", "مرحبا\\n")\nجرّب ملفات.اكتب_ملف("ناتج.txt", "بديل")\n'
                          'اطبع(جرّب ملفات.اقرأ_ملف("ناتج.txt"))\n'
                          'ملفات.اكتب_ملف("لا_مجلد/ناتج.txt", "س") والا خ:\n    اطبع("تعذّرت الكتابة: ", خ)'),
    ("ملفات", "الحق_بملف"): ('استورد ملفات\nجرّب ملفات.الحق_بملف("سجل.txt", "حدث اول\\n")\n'
                           'جرّب ملفات.الحق_بملف("سجل.txt", "حدث ثان\\n")\nاطبع(جرّب ملفات.اقرأ_ملف("سجل.txt"))'),
    ("ملفات", "يوجد_ملف"): ('استورد ملفات\nجرّب ملفات.اكتب_ملف("هنا.txt", "")\n'
                          'اطبع(ملفات.يوجد_ملف("هنا.txt"), " ", ملفات.يوجد_ملف("غائب.txt"), " ", ملفات.يوجد_ملف("."))'),
    ("ملفات", "اقرأ_سطور"): ('استورد ملفات\nجرّب ملفات.اكتب_ملف("قائمة.txt", "خبز\\nحليب\\nتمر")\n'
                           'لكل سطر في جرّب ملفات.اقرأ_سطور("قائمة.txt"):\n    اطبع("- ", سطر)'),
    ("ملفات", "سرد_مجلد"): ('استورد ملفات\nجرّب ملفات.انشئ_مجلد("صور")\nجرّب ملفات.اكتب_ملف("صور/ب.png", "")\n'
                          'جرّب ملفات.اكتب_ملف("صور/ا.png", "")\nاطبع(جرّب ملفات.سرد_مجلد("صور"))\n'
                          'س = ملفات.سرد_مجلد("صور/ا.png") والا خ:\n    اطبع("ليس مجلداً: ", خ)\n    [""]'),
    ("ملفات", "انشئ_مجلد"): ('استورد ملفات\nجرّب ملفات.انشئ_مجلد("ناتج")\n'
                           'ملفات.انشئ_مجلد("ناتج") والا خ:\n    اطبع("مرة ثانية: ", خ)\n'
                           'ملفات.انشئ_مجلد("لا/فرعي") والا خ:\n    اطبع("بلا الأب: ", خ)'),
    ("ملفات", "احذف_ملف"): ('استورد ملفات\nجرّب ملفات.اكتب_ملف("مؤقت.txt", "س")\nجرّب ملفات.احذف_ملف("مؤقت.txt")\n'
                          'اطبع(ملفات.يوجد_ملف("مؤقت.txt"))\n'
                          'ملفات.احذف_ملف("مؤقت.txt") والا خ:\n    اطبع("مرة ثانية: ", خ)'),
    ("نظام", "تاريخ"): ('استورد نظام\nت = نظام.التاريخ()\nاطبع(ت.شهر >= 1 و ت.شهر <= 12, " ", ت.يوم >= 1 و ت.يوم <= 31, " ",\n'
                       '     ت.ساعة < 24, " ", ت.دقيقة < 60)'),
    ("نظام", "انهِ"): 'استورد نظام\nاطبع("قبل الإنهاء")\nنظام.انهِ(4)\nاطبع("لا يُطبع")',
    ("نظام", "نم"): ('استورد نظام\nبداية = نظام.مؤقت()\nنظام.نم(50)\nاطبع(نظام.مؤقت() - بداية >= 0.05)'),
    ("رياضيات", "نسق_عدد"): ('استورد رياضيات\nلكل ع في [7, 42, 1234]:\n    اطبع("[", رياضيات.نسق_عدد(ع, 4, خطاء), "] ",'
                            ' رياضيات.نسق_عدد(ع, 4, صواب))'),
    ("عشوائي", "بذرة"): ('استورد عشوائي\nعشوائي.بذرة(42)\nا = عشوائي.صحيح(1, 100)\nعشوائي.بذرة(42)\n'
                         'ب = عشوائي.صحيح(1, 100)\nاطبع(ا == ب)'),
    ("رياضيات", "باي"): 'استورد رياضيات\nاطبع(رياضيات.نسق(رياضيات.باي, 5), " ", رياضيات.نسق(2 * رياضيات.باي * 3.0, 2))',
    ("رياضيات", "اويلر"): 'استورد رياضيات\nاطبع(رياضيات.نسق(رياضيات.اويلر, 5), " ", رياضيات.نسق(رياضيات.لوغاريتم(رياضيات.اويلر), 1))',
}

# أكثر الرسائل ظهوراً في البرامج المرجعية (عُدّت بـ build_catalog) مما ليس في errors/common.md: مثال يسبب كلاً منها
# (0.17.0: الدرجات التي خرجت من الوضع الافتراضي إلى --warn-unproven لا مثال لها هنا، فأمثلة الفهرس
#  تُشغَّل بلا خيارات؛ وجدول مصائر التحذيرات في docs/release-0.17.0.md)
CATALOG_EXAMPLES = [
    ("وسيط مدمجة من نوع آخر", 'اطبع(طول(5))'),
    ("وسيط دالة من نوع آخر", 'داله ضعف(س عدد64) عدد64:\n    ارجع س * 2\nاطبع(ضعف("اثنان"))'),
    ("هيكل غير معرَّف", 'ن = نقطه(1, 2)'),
    ("متوقع شيء ووُجد غيره (نحوي)", 'اطبع(1 2)'),
    ("عملية لا تدعمها الأنواع", 'اطبع(صواب * 2)'),
    ("خطأ لم يُعالَج في المستوى الأعلى", 'ن = جرّب حلل("ليس عدداً", عدد64)'),
    ("وضع بلا_افتراضي", 'بلا_افتراضي\nق = [1, 2]'),
    ("مفتاح غائب (تشغيل)", 'ق = {"ا": 1}\nاطبع(ق["ب"])'),
    # منذ 0.8.0: مثال لكل رسالة ظهرت مرتين على الأقل في مخرجات البرامج المرجعية ولا مثال لها في الكتاب؛ والعنصر الثالث
    # جزء من نص الرسالة: التوليد يفشل إن لم يطبعه المثال
    ('وسيط مدمجة يجب أن يكون نصاً', 'اطبع(حروف_كبيرة(5))', 'يجب أن يكون نصاً لكن وُجد النوع'),
    ('اسم خاص بوحدة', 'استورد رياضيات\nاطبع(رياضيات.جذر_c(4.0))', 'خاص بالوحدة'),
    ('حقل بلا نوع (صيغة مُزالة)', 'هيكل نقطة:\n    س\n    ص عدد64\nن = نقطة(1, 2)\nاطبع(ن.ص)', "بلا نوع"),
    ('تعبير بلا عمل (خطأ)', 'س = 1\nس + 1\nاطبع(س)', 'لا يؤدي أي عمل'),
    ('نوع غير مسموح في توقيع خارجي', 'خارجي "c" داله طول_c(ن قائمة[عدد64]) عدد64 باسم "strlen"', 'للدالة الخارجية'),
    ('تعريف يحجب اسماً مستورداً (خطأ)', 'استورد رياضيات\nداله جذر(س كسر64) كسر64:\n    ارجع س\nاطبع(جذر(4.0))', 'يحجب'),
    ('حقل هيكل_سي بلا تخطيط C', 'هيكل_سي نافذة:\n    عنوان نص', 'لا تخطيط له في C'),
    ('كسر خارج مدى العدد (تشغيل)', 'استورد رياضيات\nس = 1.0\nلكل ع في مدى(0, 30):\n    س = س * 10000000000.0\nاطبع(رياضيات.بتر(س))', 'لا يمكن تحويل الكسر'),
    ('نص قيمته لاشيء (تشغيل)', 'ن = "ا" + نص(1)\nحرر(ن)\nاطبع(طول(ن))', 'نص قيمته لاشيء'),
    ('تجاوز حدود 64 بت (تشغيل)', 'س = 9223372036854775807\nاطبع(س + 1)', 'تجاوز النوع'),
    ('قيمة حقل من نوع آخر', 'هيكل شخص:\n    اسم نص\n    عمر عدد64\nش = شخص("سارة", "ثلاثون")', 'قيمة الحقل'),
    ('حقل غير موجود', 'هيكل نقطة:\n    س عدد64\nن = نقطة(1)\nاطبع(ن.ع)', 'لا يملك حقلاً باسم'),
    ('نوع القيمة المرجعة', 'داله نصف(س عدد64) عدد64:\n    ارجع "نصف"\nاطبع(نصف(4))', 'نوع القيمة المرجعة'),
    ('قيمة لا تُطبع', 'داله سجّل() فراغ:\n    س = 1\nاطبع("الناتج: ", سجّل())', 'لا يمكن طباعته'),
    ('تعديل ثابت', 'ثابت حد = 10\nحد = 20', 'لا يمكن تعديل قيمة الثابت'),
    ('مخصص من نوع آخر', 'م = جديد(1, 5)', 'مخصص'),
    ('فك مؤشر قيمته لاشيء (تشغيل)', 'م مؤشر[عدد64] = لاشيء\nاطبع(محتوى(م))', 'فك مؤشر قيمته لاشيء'),
    ('جملة غير بسيطة بعد خاتمه', 'خاتمه اذا صواب:\n    اطبع(1)', "بعد 'خاتمه'"),
    ('تعديل متغير عام في دالة', 'عداد قائمة[عدد64] = [0]\nس = 0\nداله زد() فراغ:\n    س += 1\nزد()', 'متغير عام'),
    ('نوع غير معروف', 'س عددي = 1', 'نوع غير معروف'),
    ('صيغة نوع غير صحيحة', 'ق قائمة[عدد64, نص] = []', 'صيغة النوع'),
    ('حقل إلزامي متروك', 'هيكل نقطة:\n    س عدد64\n    ص عدد64\nن = نقطة(س = 1)', 'بلا قيمة افتراضية ويجب تمرير قيمته'),
    ('قيم مسمّاة لغير هيكل', 'داله جمع(ا عدد64, ب عدد64) عدد64:\n    ارجع ا + ب\nاطبع(جمع(ا = 1, ب = 2))', 'القيم المسمّاة'),
    ('نتيجة جديد مهملة (خطأ)', 'جديد(5)\nاطبع("تم")', "نتيجة 'جديد' مهملة"),
    ('عملية بتات على غير عدد64', 'اطبع(1.5 & 1)', 'عملية البتات'),
    ('مدمجة تحجز بلا مخصص في بلا_افتراضي', 'بلا_افتراضي\nن = نص(5)', 'بلا مخصص تحجز من الافتراضي'),
    ('نسخ على غير حاوية', 'اطبع(نسخ(5))', "'نسخ' تعمل مع"),
    ('الوحدة لا تحوي الاسم', 'استورد رياضيات\nاطبع(رياضيات.جذرر(4.0))', 'لا تحوي'),
    ('العامل .. ملغى', 'اطبع("ا" .. "ب")', 'أُلغي من اللغة'),
    ('نص غير مغلق', 'اطبع("مرحبا)', 'علامة تنصيص مزدوجة غير مغلقة'),
    ('تعبير غير مكتمل', 'س = 1 +\nاطبع(س)', 'تعبير غير مكتمل'),
    ('وحدة في موضع قيمة', 'استورد رياضيات\nس = رياضيات\nاطبع(س)', 'وحدة مستوردة وليست قيمة'),
    ('نوع بلا أنواع عناصر يأخذها', 'س عدد64[نص] = 1', 'لا يأخذ أنواع عناصر'),
    ('مقارنة غير مدعومة', 'تعداد لون:\n    احمر\n    اخضر\nاطبع(لون.احمر < لون.اخضر)', 'غير مدعومة للنوع'),
    ('هيكل معرّف مرتين', 'هيكل نقطة:\n    س عدد64\nهيكل نقطة:\n    ص عدد64', 'معرّف بالفعل'),
    ('مقارنة نوعين مختلفين', 'اطبع(1 == "1")', 'لا يمكن مقارنة أنواع مختلفة'),
    ('عناصر من أنواع مختلفة', 'ق = [1, "اثنان", 3]', 'يجب أن تكون من نفس النوع'),
    ('مصفوفة بحجم مخالف', 'م مصفوفة[عدد64, 3] = [1, 2]', 'مصرّح بأن حجمها'),
    ('متغير الحلقة بنوع آخر', 'ع = "نص"\nلكل ع في مدى(0, 3):\n    اطبع(ع)', 'متغير الحلقة'),
    ('هيكل يحوي نفسه', 'هيكل عقدة:\n    قيمة عدد64\n    التالي عقدة', 'يحوي نفسه بالقيمة'),
    ('دمج على غير قائمة نصوص', 'اطبع(دمج([1, 2], ","))', 'قائمة نصوص'),
    ('اضف على غير قائمة', 'ن = "نص"\nاضف(ن, "س")', "'اضف' تعمل مع القوائم فقط"),
    ('خطوة مدى صفر', 'لكل ع في مدى(0, 10, 0):\n    اطبع(ع)', "خطوة 'مدى' لا يمكن أن تكون صفراً"),
    ('أمر في موضع قيمة', 'س = اطبع("ا")', 'أمر وليست دالة'),
]

# الأمثلة تُشغَّل بإدخال فارغ (كما في tests/test_docs.py): اقرأ ترجع نصاً فارغاً، وانتهى_الدخل صواب
STDIN_FOR = {}


EXAMPLE_FLAGS = ("--debug-mem", "--strict")      # كما يشغّل tests/test_examples.py أمثلة examples/


def run(source, meem=None, stdin="", flags=()):
    """(stdout، stderr، رمز الخروج) لمصدر في مجلد مؤقت؛ بالمجمّع الجاري أو بحزمة."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "مثال.م")
        with open(path, "w", encoding="utf-8") as f:
            f.write(source)
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=PROJECT)
        env.pop("MEEM_PATH", None)
        command = ([meem, path] if meem else [sys.executable, "-m", "my_compiler.main", path]) + list(flags)
        proc = subprocess.run(command, input=stdin.encode("utf-8"), capture_output=True, cwd=tmp, env=env, timeout=60)
        return proc.stdout.decode("utf-8"), proc.stderr.decode("utf-8"), proc.returncode


def example_block(source, stdin=""):
    out, err, code = run(source, stdin=stdin)
    if code == 0 and not err:
        return f"```ميم\n{source}\n```\n\n```الناتج\n{out}```\n"
    return f"```ميم\n{source}\n```\n\n```خطأ\n{error_body(code, out, err)}```\n"


def error_body(code, out, err):
    """كتلة ```خطأ: رمز الخروج ثم stdout ثم stderr كما هما (tests/test_docs.py يقرؤها بـ parse_error_body)."""
    return f"رمز الخروج: {code}\n--- stdout ---\n{out}--- stderr ---\n{err}"


def parse_error_body(body):
    head, rest = body.split("\n", 1)
    code = int(head.split(":")[1])
    out, err = rest[len("--- stdout ---\n"):].split("--- stderr ---\n", 1)
    return code, out, err


# ------------------------------------------------------------------ المدمجات

def builtins_page(catalog):
    lines = ["# المدمجات", "",
             "**مولَّدة** من `builtin_funcs.BUILTINS` بـ`scripts/gen_handbook.py`؛ لا تُحرَّر باليد. المدمجة لا تحتاج استيراداً.",
             "كل مثال يُشغَّل في `tests/test_docs.py`. الأخطاء المذكورة لكل مدمجة هي رسائل مصدرها (الفهرس:",
             "[../errors/catalog.md](../errors/catalog.md)).", ""]
    seen = set()
    for name, b in sorted(BUILTINS.items(), key=lambda kv: kv[0]):
        if b.internal or id(b) in seen or name != b.names[0]:
            continue
        seen.add(id(b))
        lines += [f"## `{name}`", "", f"**الصيغة:** `{b.usage}`" if b.usage else "", ""]
        if len(b.names) > 1:
            lines += ["صيغ أخرى للاسم: " + "، ".join(f"`{n}`" for n in b.names[1:]), ""]
        lines += [b.summary, ""]
        if getattr(b, "takes_allocator", False):
            lines += ["المخصص الأخير اختياري (يُعرف بنوعه): ما تبنيه يُحجز منه، وإلا من الافتراضي.", ""]
        errors = sorted({e["message"] for e in catalog if e["owner"] == type(b).__name__})
        if errors:
            lines += ["**أخطاؤها:**", ""] + [f"- {m}" for m in errors] + [""]
        source = BUILTIN_EXAMPLES.get(name)
        if source:
            lines += [example_block(source, STDIN_FOR.get(name, ""))]
        else:
            lines += ["(لا مثال بعد)", ""]
    return "\n".join(lines).rstrip() + "\n"


# ------------------------------------------------------------------ الوحدات القياسية

def module_info(name):
    proc = subprocess.run([sys.executable, "-m", "my_compiler.main", "--list-module", name, "--json"],
                          capture_output=True, cwd=PROJECT, env=dict(os.environ, PYTHONPATH=PROJECT), timeout=60)
    return json.loads(proc.stdout.decode("utf-8"))


def module_page(name):
    info = module_info(name)
    lines = [f"# الوحدة `{name}`", "",
             f"**مولَّدة** من تعليقات الشرح في `stdlib/{name}.م` (`meem --list-module {name} --json`). تُستورد بـ`استورد {name}`",
             f"وتُستدعى دوالها `{name}.دالة(...)`. الشرح الأطول وأمثلته في [../../stdlib.md](../../stdlib.md).", ""]
    for fn in info.get("functions", []):
        lines += [f"## `{fn['name']}`", "", f"**التوقيع:** `{fn['usage']}`" + (f" ← `{fn['returns']}`" if fn.get("returns") else ""), ""]
        examples = []
        for doc in fn.get("doc", []):
            m = re.match(r"\s*example:\s*(.+?)\s+←\s+(.+)$", doc)
            if m:
                examples.append((m.group(1), m.group(2)))
            else:
                lines.append(doc)
        lines.append("")
        if fn["params"] and fn["params"][-1]["type"] == "مخصص":
            lines += ["المخصص الأخير اختياري: إن تُرك فالافتراضي.", ""]
        for expr, result in examples:
            source = f"استورد {name}\nاطبع({name}.{expr})" if expr.split("(")[0] == fn["name"] else \
                f"استورد {name}\nاطبع({expr})"
            lines.append(example_block(source))
        if (name, fn["name"]) in MODULE_EXAMPLES:
            lines.append(example_block(MODULE_EXAMPLES[(name, fn["name"])]))
    for const in info.get("constants", []):
        lines += [f"## `{const['name']}` (ثابت)", "", f"النوع: `{const.get('type')}`. " + " ".join(const.get("doc", [])), ""]
        if (name, const["name"]) in MODULE_EXAMPLES:
            lines.append(example_block(MODULE_EXAMPLES[(name, const["name"])]))
    for struct in info.get("structs", []):
        fields = "، ".join(f"`{f['name']} {f['type']}`" for f in struct.get("fields", []))
        lines += [f"## `{struct['name']}` (هيكل)", "", fields, ""] + list(struct.get("doc", [])) + [""]
        if (name, struct["name"]) in MODULE_EXAMPLES:
            lines.append(example_block(MODULE_EXAMPLES[(name, struct["name"])]))
    return "\n".join(lines).rstrip() + "\n"


# ------------------------------------------------------------------ فهرس الأخطاء

SOURCES = ("lexer.py", "parser.py", "semantic_analyzer.py", "builtin_funcs.py", "lowlevel.py", "allocators.py",
           "collection_builtins.py", "std_intrinsics.py", "modules.py", "codegen.py", "runtime_lib.py", "dict_impl.py",
           "target_os.py", "main.py", "memory_check.py")
COMPILE_CALLS = {"raise_error", "report", "make_error", "no_default_error", "error", "removed_form", "unsafe_error"}
# warn_advisory: غلاف warn للتحذير الاستشاري (0.17.0)؛ ونصوصه تُجمع كما تُجمع نصوص warn
WARN_CALLS = {"warn", "warn_advisory"}
RUNTIME_CALLS = {"emit_runtime_error_if": 2, "emit_runtime_error": 1, "runtime_text": 0}
PHASE_OF = {"lexer.py": "لفظي", "parser.py": "نحوي", "codegen.py": "توليد الكود", "main.py": "سطر الأوامر"}


def template(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        parts = []
        for value in node.values:
            parts.append(value.value if isinstance(value, ast.Constant) else "…")
        return "".join(parts)
    return None


def templates(node, assigns, depth=0):
    """
    قوالب نص الرسالة في وسيط نداء (منذ 0.8.0): النص الحرفي، وفرعا الشرط (ا if ش else ب)، والدمج بـ +، والمتغير المحلي
    بكل ما أُسند إليه في دالته. وما لا يُعرف «…» (فالدمج الذي كله «…» يُهمل لاحقاً).
    """
    if depth > 4:
        return ["…"]
    single = template(node)
    if single is not None:
        return [single]
    if isinstance(node, ast.IfExp):
        return templates(node.body, assigns, depth + 1) + templates(node.orelse, assigns, depth + 1)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return [a + b for a in templates(node.left, assigns, depth + 1) for b in templates(node.right, assigns, depth + 1)]
    if isinstance(node, ast.Name) and node.id in assigns:
        found = []
        for value in assigns[node.id]:
            found += [t for t in templates(value, assigns, depth + 1) if t != "…"]
        return found or ["…"]
    return ["…"]


def _local_assigns(function):
    """{الاسم: [القيم المسندة إليه]} في دالة (بلا الدوال المتداخلة فيها)."""
    assigns = {}
    for node in ast.walk(function):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            assigns.setdefault(node.targets[0].id, []).append(node.value)
        elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Tuple) \
                and isinstance(node.value, ast.Tuple) and len(node.targets[0].elts) == len(node.value.elts):
            for target, value in zip(node.targets[0].elts, node.value.elts):
                if isinstance(target, ast.Name):
                    assigns.setdefault(target.id, []).append(value)
        elif isinstance(node, ast.For) and isinstance(node.iter, (ast.Tuple, ast.List)):
            # for رمز, رسالة in ((ا, "..."), (ب, "...")): كل عنصر من الأزواج قيمة للمتغير المقابل
            targets = node.target.elts if isinstance(node.target, ast.Tuple) else [node.target]
            for item in node.iter.elts:
                values = item.elts if isinstance(item, ast.Tuple) else [item]
                for target, value in zip(targets, values):
                    if isinstance(target, ast.Name):
                        assigns.setdefault(target.id, []).append(value)
    return assigns


KIND_PHASE = {"PHASE_LEXICAL": "لفظي", "PHASE_SYNTAX": "نحوي", "PHASE_SEMANTIC": "دلالي", "PHASE_CODEGEN": "توليد الكود"}


def scan_python():
    found = []
    for name in SOURCES:
        path = os.path.join(ROOT, name)
        tree = ast.parse(open(path, encoding="utf-8").read())
        owners, funcs, scopes = {}, {}, {}
        for cls in ast.walk(tree):
            if isinstance(cls, ast.ClassDef):
                for child in ast.walk(cls):
                    owners[id(child)] = cls.name
        # الدالة المحيطة (الأعمق): الموضع في الفهرس «الملف (الدالة)» لا رقم السطر، كي لا يتغير مع كل تعديل
        def mark(node, name, scope):
            for child in ast.iter_child_nodes(node):
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    inner, inner_scope = child.name, _local_assigns(child)
                else:
                    inner, inner_scope = name, scope
                funcs[id(child)] = inner
                scopes[id(child)] = inner_scope
                mark(child, inner, inner_scope)
        mark(tree, None, {})

        def add(arg, phase, code, node):
            for text in templates(arg, scopes.get(id(node), {})):
                found.append((text, phase, code, name, funcs.get(id(node)), owners.get(id(node))))

        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            if isinstance(node.func, ast.Name):
                callee = node.func.id
                if callee in ("lex_error", "EscapeError"):
                    add(node.args[0], "لفظي", 2, node)
                elif callee in ("runtime_id", "runtime_label"):
                    add(node.args[0], "تشغيل", 3, node)
                elif callee == "_emit_not_empty" and len(node.args) > 3:
                    add(node.args[3], "تشغيل", 3, node)
                elif callee == "fail":           # دالة محلية تبلّغ خطأ ترجمة (المولّد، وإنشاء الهيكل في المحلل)
                    add(node.args[0], PHASE_OF.get(name, "دلالي"), 2, node)
                elif callee == "CompilerError":
                    kind = next((k.value for k in node.keywords if k.arg == "kind"), None)
                    phase = KIND_PHASE.get(getattr(kind, "id", None)) or (kind.value if isinstance(kind, ast.Constant)
                                                                        else "دلالي")
                    severity = next((k.value for k in node.keywords if k.arg == "severity"), None)
                    if getattr(severity, "id", None) == "SEVERITY_WARNING":
                        phase = "تحذير"
                    if phase in PHASE_ORDER:
                        add(node.args[0], phase, 0 if phase == "تحذير" else 2, node)
                continue
            if not isinstance(node.func, ast.Attribute):
                continue
            attr = node.func.attr
            if attr in RUNTIME_CALLS:
                index = RUNTIME_CALLS[attr]
                if len(node.args) > index:
                    add(node.args[index], "تشغيل", 3, node)
                continue
            if attr == "check_assignable" and len(node.args) > 3:
                add(node.args[3], "دلالي", 2, node)
                continue
            if attr in COMPILE_CALLS | WARN_CALLS:
                if name == "main.py" and attr != "error":
                    continue
                warn = attr in WARN_CALLS
                phase = "تحذير" if warn else PHASE_OF.get(name, "دلالي")
                add(node.args[0], phase, 0 if warn else (1 if name == "main.py" else 2), node)
    return found


def scan_stdlib():
    """رسائل خطا_قاتل في الوحدات القياسية، بقالبها كما يحسبه المولّد (builtin_funcs.fatal_template)."""
    from my_compiler.parser import parse_code
    from my_compiler.ast_nodes import ASTNode, FuncCallNode
    from my_compiler.builtin_funcs import fatal_template
    found = []
    for name in sorted(os.listdir(os.path.join(ROOT, "stdlib"))):
        with open(os.path.join(ROOT, "stdlib", name), encoding="utf-8") as f:
            stack = list(parse_code(f.read()))
        while stack:
            node = stack.pop()
            if isinstance(node, (list, tuple)):
                stack.extend(node)
                continue
            if not isinstance(node, ASTNode):
                continue
            if isinstance(node, FuncCallNode) and node.name == "خطا_قاتل" and node.args:
                text = fatal_template(node.args[0])
                if text:
                    found.append((text, "تشغيل", 3, f"stdlib/{name}", None, None))
            stack.extend(v for v in vars(node).values() if isinstance(v, (ASTNode, list, tuple)))
    return found


def reference_outputs():
    texts = []
    base = os.path.join(ROOT, "tests", "programs")
    for root, dirs, files in os.walk(base):
        dirs.sort()                 # ترتيب ثابت في كل نظام ملفات: الفهرس يذكر أول برنامج بكل رسالة
        for f in sorted(files):
            if f.endswith(".out"):
                with open(os.path.join(root, f), encoding="utf-8") as fh:
                    texts.append((os.path.relpath(os.path.join(root, f[:-4] + ".م"), ROOT), fh.read()))
    return texts


PHASE_ORDER = {"لفظي": 0, "نحوي": 1, "دلالي": 2, "تحذير": 3, "توليد الكود": 4, "تشغيل": 5, "سطر الأوامر": 6}


def scanned_messages():
    """كل رسالة ثابتة القالب في مصادر المجمّع والمكتبة القياسية، مرة لكل (المرحلة، النص)، بأول موضع لها."""
    found, seen = [], set()
    for text, phase, code, source, line, owner in scan_python() + scan_stdlib():
        text = " ".join(text.split())
        if not re.sub(r"%[-.*0-9]*l*[a-z]|…|[\W_]", "", text) or (phase, text) in seen:   # بلا نص ثابت (%.*s)
            continue
        seen.add((phase, text))
        found.append({"message": text, "phase": phase, "exit": code, "source": f"{source} ({line})" if line else source,
                      "owner": owner})
    return found


def build_catalog():
    """الفهرس: كل رسالة بمعرّفها الثابت من سجلّ message_ids.py، وأول برنامج مرجعي يطبعها (بمعرّفها في خرجه)."""
    from my_compiler.message_ids import MESSAGES
    from my_compiler import memory_policy, warning_policy
    ids = {(phase, text): ident for ident, phase, text in MESSAGES}
    outputs = reference_outputs()
    entries = []
    for entry in scanned_messages():
        ident = ids.get((entry["phase"], entry["message"]))
        marker = f" {ident}]" if ident else None
        entry["id"] = ident or "—"
        if ident in memory_policy.LEVELS and memory_policy.severity(ident) == "error":
            entry["exit"] = 2       # درجة ذاكرة صارت خطأ بإعداد memory_policy (E0472 منذ 0.14.0)
        elif warning_policy.severity(ident) == "error":
            entry["exit"] = 2       # تحذير صار خطأ ترجمة بسياسة التحذيرات (0.17.0، warning_policy.py)
        entry["example"] = next((path for path, out in outputs if marker and marker in out), None)
        entries.append(entry)
    entries.sort(key=lambda e: (PHASE_ORDER.get(e["phase"], 9), e["id"]))
    return entries


def catalog_page(entries):
    lines = ["# فهرس رسائل الأخطاء والتحذيرات", "",
             "**مولَّد** من مصادر المجمّع والمكتبة القياسية بـ`scripts/gen_handbook.py` (كل نداء يبلّغ رسالة ثابتة النص؛ `…`",
             "موضع جزء متغير). لا يُحرَّر باليد.", "",
             "- **المعرّف** ثابت (منذ 0.8.0): يطبعه المجمّع في وسم الرسالة (`[خطأ دلالي E0123]`) وفي `--check --json`",
             "  (الحقل `id`)، وسجلّه الواحد `message_ids.py`. لا يتغير بتحسين نص الرسالة، ولا يُعاد استعمال معرّف رسالة حُذفت.",
             "  رسالة يكتبها البرنامج نفسه (`خطا_قاتل` في شيفرتك) بلا معرّف.",
             "- **رمز الخروج:** 2 لأخطاء الترجمة (لا يُنفَّذ شيء)، 3 لأخطاء التشغيل، 1 لسطر الأوامر، 0 للتحذير (يصير 2 مع",
             "  `--strict` إلا الاستشاري). ([cli.md](../../cli.md))",
             "- **ما في قسم «تحذير» ورمز خروجه 2** تحذير صار **خطأ ترجمة** بسياسة التحذيرات (منذ 0.17.0،",
             "  `my_compiler/warning_policy.py`): مرحلته في السجلّ تبقى «تحذير» لأن معرّفه لا يتغير. وما بقي منها برمز 0",
             "  إمّا خلف `--warn-unproven` فلا يُعرض افتراضياً، وإمّا تحذير افتراضي.",
             "- **مثال يسببها:** أول برنامج مرجعي في `tests/programs/` يطبع معرّفها؛ «—» حين لا برنامج يطبعها بعد. الأخطاء الشائعة",
             "  بسببها وإصلاحها مشغَّلين في [common.md](common.md).",
             "- رسائل `توليد الكود` غير رمز خارجي مفقود شبكة أمان: لا يبلغها برنامج يمرّ من الفحص الدلالي.", ""]
    lines += ["## أكثر الرسائل ظهوراً، بمثال", "",
              "عُدّت في مخرجات البرامج المرجعية. ما ليس منها في [common.md](common.md) (هناك بسببه وإصلاحه):", ""]
    for title, source, *want in CATALOG_EXAMPLES:
        block = example_block(source)
        if want and want[0] not in block:
            raise SystemExit(f"مثال الفهرس «{title}» لا يطبع رسالته: {want[0]}")
        lines += [f"### {title}", "", block]
    phase = None
    for e in entries:
        if e["phase"] != phase:
            phase = e["phase"]
            lines += ["", f"## {phase}", "", "| المعرّف | الرسالة | رمز الخروج | المصدر | مثال يسببها |", "|---|---|---|---|---|"]
        message = e["message"].replace("|", "\\|")
        example = f"`{e['example']}`" if e["example"] else "—"
        lines.append(f"| `{e['id']}` | {message} | {e['exit']} | `{e['source']}` | {example} |")
    covered = sum(1 for e in entries if e["example"])
    lines += ["", f"الرسائل: {len(entries)}، ولها مثال من البرامج المرجعية: {covered}."]
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ المفردات

def lexicon_page():
    d = language.describe_language()
    esc = lambda t: str(t).replace("|", "\\|")
    lines = ["# المفردات", "",
             "**مولَّدة** من `language.describe_language()` (ما يطبعه `meem --list-keywords --json`)؛ والاختبار",
             "`tests/test_language.py` يتحقق أنها تطابق ما يعرفه المحلل اللفظي والنحوي.", "",
             f"- امتداد الملفات: `{d['file_extension']}`. التعليق: `{d['comment']}` إلى آخر السطر.",
             f"- الكتل بالمسافة البادئة بعد `:`، لا بأقواس: المستوى {d['indent']['unit']} مسافات، والجدولة تُعدّ "
             f"{d['indent']['tab_width']}.",
             f"- النص بين `\"` و`\"`، والرمز (حرف واحد) بين `'` و`'`. الصيغ داخل النص والرمز: `\\n` `\\r` `\\t` `\\\\` `\\'` `\\\"`"
             " `\\0` (`lexer._ESCAPES`)، و`\\xHH` برقمين ست عشريين و`\\uHHHH` بأربعة: الحرف بنقطة ترميزه (`\\x41` هو `A`،"
             " و`\\u0628` هو `ب`) (منذ 0.8.0). صيغة رقمية ناقصة خطأ لفظي، وأي صيغة أخرى تبقى كما كُتبت.",
             "- الاسم تتابع أحرف (ومنها الأرقام و`_` والكشيدة) ينتهي عند مسافة أو أحد هذه: "
             + " ".join(f"`{c}`" for c in d["identifier_stop_chars"]) + "." if d.get("identifier_stop_chars") else "", "",
             "## الكلمات المفتاحية", "",
             "«سياقية» تبقى اسماً عادياً خارج صيغتها؛ وغيرها محجوز.", "",
             "| الكلمة | صيغ أخرى | الصنف | سياقية | الوصف |", "|---|---|---|---|---|"]
    for k in d["keywords"]:
        lines.append(f"| `{k['word']}` | {'، '.join(k['aliases']) or '—'} | {k['kind']} | {'نعم' if k['contextual'] else '—'} "
                     f"| {esc(k['description'])} |")
    for c in d["compound_keywords"]:
        lines.append(f"| `{c['words']}` | — | {c['kind']} | — | {esc(c['description'])} |")
    lines += ["", "## القيم الثابتة", "", "| الاسم | النوع | الوصف |", "|---|---|---|"]
    lines += [f"| `{c['word']}` | {c['type']} | {esc(c['description'])} |" for c in d["constants"]]
    lines += ["", "## الأنواع", "", "| النوع | الوصف |", "|---|---|"]
    lines += [f"| `{t['word']}` | {esc(t['description'])} |" for t in d["types"]]
    lines += ["", "صيغ الأنواع المركّبة:", "", "| الصيغة | مثال |", "|---|---|"]
    lines += [f"| `{f['form']}` | `{f['example']}` |" for f in d["type_forms"]]
    lines += ["", "أنواع تواقيع `خارجي` وما يقابلها في C:", "", "| النوع | C |", "|---|---|"]
    lines += [f"| `{t['word']}` | {esc(t['c_type'])} |" for t in d["extern_types"]]
    lines += ["", "## المعاملات", "", "| الرمز | الصنف | الوصف |", "|---|---|---|"]
    lines += [f"| `{esc(o['symbol'])}` | {o['kind']} | {esc(o['description'])} |" for o in d["operators"]]
    lines += ["", "علامات الترقيم: " + " ".join(f"`{p}`" for p in d["punctuation"]) + "."]
    lines += ["", "المدمجات في [../stdlib/builtins.md](../stdlib/builtins.md)."]
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ الخيارات

def options_page():
    proc = subprocess.run([sys.executable, "-m", "my_compiler.main", "--list-options", "--json"], capture_output=True,
                          cwd=PROJECT, env=dict(os.environ, PYTHONPATH=PROJECT), timeout=60)
    info = json.loads(proc.stdout.decode("utf-8"))
    lines = ["# خيارات سطر الأوامر", "",
             "**مولَّدة** من `meem --list-options --json` (العقد " + str(info.get("contract")) + ")؛ الشرح في",
             "[../../cli.md](../../cli.md) و[../../tools-contract.md](../../tools-contract.md).", "",
             "| الخيار | القيمة | النطاق | منذ | الوصف |", "|---|---|---|---|---|"]
    for o in info["options"]:
        value = o.get("value") or ("—" if not o.get("takes_value") else "قيمة")
        lines.append(f"| `{o['name']}` | {value} | {o.get('scope')} | {o.get('since') or '—'} | "
                     f"{o.get('description', '').replace('|', '\\|')} |")
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ البيان

def manifest(pages):
    items = []
    for page in sorted(pages):
        with open(os.path.join(HANDBOOK, page), encoding="utf-8") as f:
            text = f.read()
        title = next((l[2:].strip() for l in text.splitlines() if l.startswith("# ")), page)
        topic = page.split("/")[0] if "/" in page else "عام"
        for index, (source, kind, expected) in enumerate(PAIR.findall(text), 1):
            items.append(_entry(f"docs/handbook/{page}#{index}", title, topic, source, ()))
    examples = os.path.join(ROOT, "examples")
    for root, dirs, files in os.walk(examples):
        dirs.sort()
        for f in sorted(files):
            if f.endswith(".م"):
                path = os.path.join(root, f)
                with open(path, encoding="utf-8") as fh:
                    source = fh.read()
                items.append(_entry(os.path.relpath(path, ROOT), f[:-2], os.path.basename(root), source, EXAMPLE_FLAGS))
    return items


def _tags(source):
    words = ("خاتمه", "ساحة", "حرر", "خطر", "خارجي", "هيكل_سي", "هيكل", "داله", "استورد", "لكل", "طالما", "قاموس",
             "مؤشر", "شريحة", "بلا_افتراضي")
    return [w for w in words if w in source]


def _entry(path, title, topic, source, flags):
    out, err, code = run(source, flags=flags)
    version = DEV_VERSION
    if os.path.exists(RELEASE) and run(source, meem=RELEASE, flags=flags) == (out, err, code):
        version = RELEASE_VERSION
    return {"path": path, "title": title, "topic": topic, "tags": _tags(source), "flags": list(flags), "stdout": out,
            "stderr": err, "exit": code, "version": version}


def generated():
    """الصفحات المولَّدة: {المسار داخل الكتاب: النص}."""
    catalog = build_catalog()
    pages = {"stdlib/builtins.md": builtins_page(catalog), "errors/catalog.md": catalog_page(catalog),
             "tools/options.md": options_page(), "language/01-lexicon.md": lexicon_page()}
    for name in sorted(os.listdir(os.path.join(ROOT, "stdlib"))):
        if name.endswith(".م"):
            pages[f"stdlib/{name[:-2]}.md"] = module_page(name[:-2])
    return pages


def main(argv):
    pages = generated()
    for rel, text in pages.items():
        path = os.path.join(HANDBOOK, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
    md = []
    for root, dirs, files in os.walk(HANDBOOK):
        dirs.sort()
        md += [os.path.relpath(os.path.join(root, f), HANDBOOK) for f in files if f.endswith(".md")]
    data = {"generated_by": "scripts/gen_handbook.py", "release": RELEASE_VERSION, "development": DEV_VERSION,
            "examples": manifest(md)}
    os.makedirs(os.path.join(HANDBOOK, "examples"), exist_ok=True)
    with open(os.path.join(HANDBOOK, "examples", "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print(f"{len(pages)} صفحة مولَّدة، و{len(data['examples'])} مثالاً في البيان")


if __name__ == "__main__":
    main(sys.argv)


def refresh_ids(path):
    """
    صفحة يدوية: كل ```خطأ يخالف ما يطبعه مثاله الآن بمعرّفات الرسائل وحدها (منذ 0.8.0) يُكتب بالخرج الجديد. ما يخالفه بغير
    ذلك يُترك ويُرجَع (للمراجعة باليد). أداة كتابة لا تُستدعى في الاختبار.
    """
    with open(path, encoding="utf-8") as f:
        text = f.read()
    strip = lambda t: re.sub(r" E[0-9]{4}\]", "]", t)
    left = []

    def refresh(m):
        source, kind, body = m.group(1), m.group(2), m.group(3)
        if kind != "خطأ":
            return m.group(0)
        out, err, code = run(source.rstrip("\n"))
        new = error_body(code, out, err)
        if new == body or strip(new) != strip(body):
            if new != body:
                left.append(source.splitlines()[0])
            return m.group(0)
        return m.group(0).replace(body, new)

    text = PAIR.sub(refresh, text)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return left


def fill_placeholders(path):
    """
    صفحة يدوية: كل ```الناتج فيها «؟؟» وحدها تُملأ بما يطبعه المثال فعلاً (أو تصير ```خطأ). أداة كتابة لا تُستدعى في
    الاختبار؛ ما تكتبه يُراجَع باليد ثم يتحقق منه tests/test_docs.py.
    """
    with open(path, encoding="utf-8") as f:
        text = f.read()

    def fill(m):
        source = m.group(1)
        if m.group(3).strip() != "؟؟":
            return m.group(0)
        return example_block(source.rstrip("\n"))

    text = PAIR.sub(fill, text)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
