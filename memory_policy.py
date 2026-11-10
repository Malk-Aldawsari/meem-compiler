# my_compiler/memory_policy.py
"""
شدّة درجات الذاكرة (docs/design-memory-visibility.md، قرارات المالك 2026-11-07) في موضع واحد: التبديل بين التحذير والخطأ هنا
وحده، والمحلل (memory_check.py) والأدوات تقرأ منه.

    "warning"  تحذير لا يوقف التجميع
    "error"    خطأ ترجمة يوقفه

strict_promotes: هل يرفعه --strict إلى خطأ كبقية التحذيرات (False: استشاري، يبقى تحذيراً مع --strict).
"""

LEVELS = {
    # (أ) ما لا يثبت المجمّع تحريره: محلي يُحرَّر في بعض المسارات، أو يُعاد إسناده في حلقة في المستوى الأعلى، أو حاوية
    # يعيد حرر رأسها ويترك أجزاءها. يحلّ محل E0270 (قرار المالك 3)
    "E0471": {"severity": "warning", "strict_promotes": False},
    # ومن الدرجة نفسها: حرر على قائمة من تقسيم يعيد رأسها وتبقى أجزاؤها
    "E0473": {"severity": "warning", "strict_promotes": False},
    # الدرجة (1): التسريب المؤكد، حجز محلي في دالة لا يهرب ولا يُذكر في أي تحرير. تحذير في 0.13.0، و**خطأ منذ 0.14.0**
    # (قرار المالك 4) بعد قياسه: 370 ملفاً (tests/programs وexamples) و290 مثالاً في الكتاب، أربعة مواضع كلها تسريب
    # حقيقي أكّده تقرير --debug-mem، ولا إنذار كاذب (docs/experiments/e0472-0.14)
    "E0472": {"severity": "error", "strict_promotes": False},
}

# الدرجة (2) --strict-memory (0.17.0، قرار المالك 5): كل حجز يلزمه تحرير مثبت في وحدته، فدرجات
# «لا دليل على التحرير» تصير أخطاء. اختيارية لبرنامج المستخدم، وافتراضية للمكتبة القياسية وحدها.
STRICT_MEMORY = ("E0471", "E0473")

# الدرجة (3) --debug-mem=fail: رمز خروج البرنامج إن بقيت كتل عند الخروج (قرار المالك 9)
DEBUG_MEM_FAIL_EXIT = 4


def severity(message_id):
    return LEVELS[message_id]["severity"]


def strict_promotes(message_id):
    return LEVELS[message_id]["strict_promotes"]


def strict_memory_promotes(message_id):
    """هل يرفع --strict-memory هذه الدرجة إلى خطأ؟ (الدرجة 2: التحرير مثبت أو لا يُقبل)"""
    return message_id in (STRICT_MEMORY or ())
