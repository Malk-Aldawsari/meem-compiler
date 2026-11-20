# my_compiler/warning_policy.py
"""
مصير كل تحذير في المجمّع، في موضع واحد (قرار المالك 2026-11-09 في CLAUDE.md المستودع):

  * **المشكلة المؤكدة أو المهمة خطأ ترجمة**، لا تحذير: ما يثبته المجمّع ويضرّ البرنامج يوقفه.
  * **وما لا يثبته المجمّع لا يُعرض افتراضياً**: يبقى خلف خيار يطلبه المبرمج (`--warn-unproven`)،
    أو يُترك للكاشف (`--debug-mem`) الذي يراه وقت التشغيل.
  * **التحذير الوحيد المقبول** مستقبلاً من نوع «متغير لم يُستعمل»؛ ولا يُضاف تحذير جديد بغيره.

الشدّة:
    "error"     خطأ ترجمة يوقف التجميع (رمز 2)
    "unproven"  لا يُعرض افتراضياً؛ يظهر تحذيراً مع --warn-unproven
    "warning"   يبقى تحذيراً افتراضياً (صنف «لم يُستعمل» وحده)

درجات الذاكرة في memory_policy.py، فهي تُضبط هناك (وتُذكر هنا للجدول وحده).
"""

# (أ) ما يثبته المجمّع ويضرّ: صار خطأ ترجمة في 0.17.0
AS_ERROR = {
    "E0259": "importing a standard module with the same name as a file in the directory: which one is imported is ambiguous",
    "E0262": "a new assignment after the name is named in 'closure': the closure works on the new value",
    "E0263": "the name is reserved for a builtin",
    "E0264": "the array's written size differs from how many items it holds",
    "E0265": "the function was defined again",
    "E0266": "a path in the function ends without returning a value",
    "E0267": "a repeated value in 'match': the second branch is never reached",
    "E0269": "a repeated key in a map literal",
    "E0271": "a definition that shadows an imported name",
    "E0272": "the result of 'new' is dropped: the slot is neither freed nor read",
    "E0274": "an expression that does nothing as a statement of its own",
    "E0275": "code that never runs",
    "E0476": "a variable named after a function or a type (x2 in design-generics): it is confused with 'f[0]' after generics",
}

# (ب) خارج الوضع الافتراضي، خلف --warn-unproven: ما لا يثبته المجمّع، **وما يثبته ولا يعدّه عيباً**
# (ما كان المجمّع نفسه يعلّمه advisory: نمط مقصود في برامج صحيحة، لا مشكلة). والقاعدة الجديدة لا
# تُبقي تحذيراً افتراضياً إلا من صنف «لم يُستعمل»، فهذه تخرج من الافتراضي ولا تصير أخطاء.
AS_UNPROVEN = {
    "E0260": "an advisory note about manual memory, not a proven problem",
    "E0273": "an assignment that makes a local shadowing a global: often a deliberate pattern (was advisory in the compiler)",
    "E0276": "the name shadows a builtin: deliberate, and a builtin newer than the program does not break it (was advisory)",
    "E0452": "'case _' is never reached: keeping it guards against what may be added later (was advisory)",
    "E0261": "\"may return what it freed\": it depends on the path taken",
    "E0268": "\"may be used before assignment\": a path analysis that may warn falsely",
    "E0270": "a temporary str in a loop: no proof that it leaks (the owner's decision)",
    "E0400": "the errors of a function never called: it was never tried with real types",
    "E0471": "\"no evidence that it is freed\": absence of evidence is not evidence of absence (the owner's decision)",
    "E0473": "'free' on a list from 'split': its parts may be owned elsewhere",
    "E0514": "more than 256 generic instances: a cost, not an error (the owner's decision)",
}

# (ج) ما يبقى تحذيراً: صنف «لم يُستعمل» وحده (لا تحذير منه اليوم؛ محفوظ للسياسة)
AS_WARNING = {}

# درجات الذاكرة المضبوطة في memory_policy.py (للجدول في وثيقة الإصدار)
IN_MEMORY_POLICY = {"E0471": "unproven", "E0472": "error (since 0.14.0)", "E0473": "unproven"}


def severity(message_id):
    """شدّة التحذير بمعرّفه: 'error' أو 'unproven' أو 'warning' (الافتراضي للمجهول)."""
    if message_id in AS_ERROR:
        return "error"
    if message_id in AS_UNPROVEN:
        return "unproven"
    return "warning"


def table():
    """(المعرّف، المصير، السبب) لكل تحذير مصنَّف، مرتَّباً بالمعرّف: يقرؤها مولّد جدول وثيقة الإصدار."""
    rows = [(i, "a compile error", why) for i, why in AS_ERROR.items()]
    rows += [(i, "behind --warn-unproven", why) for i, why in AS_UNPROVEN.items()]
    return sorted(rows)
