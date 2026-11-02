# my_compiler/diagnostics.py
"""
نظام التشخيص الموحّد للمجمّع.

كل مراحل المجمّع (اللفظي، النحوي، الدلالي، توليد الكود) تستخدم الصنف
CompilerError لإبلاغ المستخدم بالمشكلة مع:
  - المرحلة التي حدث فيها الخطأ
  - رقم السطر والعمود
  - مقتطف من الكود المصدري مع سهم يشير لموضع الخطأ
  - تلميح (اقتراح) للإصلاح عند توفره

ويستخدم CompilationFailed لتجميع عدة أخطاء وعرضها معاً بدلاً من التوقف
عند أول خطأ.
"""

import os
import difflib

# أسماء المراحل
PHASE_LEXICAL = "لفظي"
PHASE_SYNTAX = "نحوي"
PHASE_SEMANTIC = "دلالي"
PHASE_CODEGEN = "توليد الكود"
PHASE_INTERNAL = "داخلي"

# أقصى عرض لسطر الكود المعروض مع الخطأ؛ الأطول يُقتطع حول موضع الخطأ
MAX_SNIPPET_WIDTH = 100

SEVERITY_ERROR = "خطأ"
SEVERITY_WARNING = "تحذير"

# أسماء ثابتة (لا تُترجم) للمراحل في الخرج المنظّم --json
PHASE_CODES = {
    PHASE_LEXICAL: "lexical",
    PHASE_SYNTAX: "syntax",
    PHASE_SEMANTIC: "semantic",
    PHASE_CODEGEN: "codegen",
    PHASE_INTERNAL: "internal",
}


# المرحلة في سجلّ المعرّفات (message_ids.py) لكل مرحلة تشخيص، وما يُبحث فيه بعدها: رسالة الدلالي قد تأتي من مولّد
# الكود والعكس، والتحذير المرقّى بـ --strict خطأ بنص تحذير
_ID_PHASES = {
    (PHASE_LEXICAL, SEVERITY_ERROR): ("لفظي",),
    (PHASE_SYNTAX, SEVERITY_ERROR): ("نحوي",),
    (PHASE_SEMANTIC, SEVERITY_ERROR): ("دلالي", "تحذير", "توليد الكود"),
    (PHASE_SEMANTIC, SEVERITY_WARNING): ("تحذير", "دلالي"),
    (PHASE_CODEGEN, SEVERITY_ERROR): ("توليد الكود", "دلالي"),
    (PHASE_CODEGEN, SEVERITY_WARNING): ("تحذير", "توليد الكود"),
}


def lookup_id(kind, severity, message):
    """معرّف الرسالة الثابت (E0001...) بنصها ومرحلتها، أو None (رسالة داخلية أو غير مسجَّلة)."""
    phases = _ID_PHASES.get((kind, severity))
    if not phases:
        return None
    from .message_ids import message_id
    return message_id(phases[0], message, phases[1:])


# الأسماء الداخلية لدوال الوحدات المستوردة وهياكلها (وحدة.اسم) -> الاسم كما يُعرض للمستخدم: الاسم الذي كتبه،
# ومع الوحدة فقط إن عُرّف الاسم نفسه في أكثر من ملف. يملؤه محمِّل الوحدات.
NAME_DISPLAY = {}


def display_names(text, lengths=None):
    """
    يستبدل بكل اسم داخلي بين علامتي اقتباس مفردتين ('وحدة.اسم') الاسمَ المعروض. lengths (اختياري): قائمة
    تُضاف إليها أزواج (طول الاسم الداخلي، طول الاسم المكتوب) لما استُبدل، لتصحيح طول السهم.
    """
    if not text or not NAME_DISPLAY or "." not in text:
        return text
    parts = text.split("'")
    for index in range(1, len(parts), 2):           # ما بين علامتي اقتباس
        shown = NAME_DISPLAY.get(parts[index])
        if shown is not None:
            if lengths is not None:
                lengths.append((len(parts[index]), len(parts[index].rsplit(".", 1)[-1])))
            parts[index] = shown
    return "'".join(parts)


class CompilerError(Exception):
    def __init__(
        self,
        message: str,
        line: int = 0,
        column: int = 0,
        source_code: str = "",
        kind: str = PHASE_SEMANTIC,
        hint: str = None,
        length: int = 1,
        severity: str = SEVERITY_ERROR,
        notes=None,
        file: str = None,
        path: str = None,
        related=None,
    ):
        self.file = file                # اسم الملف في برنامج متعدد الملفات (None في برنامج من ملف واحد)
        self.path = path                # المسار الكامل للملف إن عُرف (للأدوات؛ لا يظهر في النص)
        # مواضع مرتبطة منظَّمة (للأدوات): [{"file", "path", "line", "column", "kind"}]
        self.related = list(related) if related else []
        # الأسماء تُعرض كما كتبها المستخدم؛ والسهم بطول الاسم المكتوب لا الداخلي
        replaced = []
        self.message = display_names(message, replaced)
        self.line = line
        self.column = column
        self.source_code = source_code
        self.kind = kind
        self.hint = display_names(hint)
        length = max(1, length or 1)
        for internal_length, written_length in replaced:
            if length == internal_length:
                length = written_length
                break
        self.length = length
        self.severity = severity
        self.notes = [display_names(note) for note in notes] if notes else []
        self.advisory = False           # تحذير استشاري: يبقى تحذيراً حتى مع --strict
        self.unsafe = None              # معرّف خطأ المنطقة الخطرة (docs/low-level.md): unsafe-required ...
        # تعديلات الترحيل (0.12.0، scripts/migrate-numerics.py): [{"line", "column", "length", "text"}] تكتب البديل؛
        # تظهر في --check --json مع MEEM_MIGRATION_FIXES=1 وحده، ولا --fix للمستخدم (قرار المالك)
        self.migration_fixes = []
        self.id = lookup_id(self.kind, self.severity, self.message)    # معرّف الرسالة الثابت (message_ids.py)
        super().__init__(self.format_error())

    @property
    def is_warning(self) -> bool:
        return self.severity == SEVERITY_WARNING

    def set_file(self, file):
        """يضبط اسم الملف (أو يحذفه) ويعيد بناء نص الرسالة."""
        self.file = file
        self.args = (self.format_error(),)
        return self

    def attach_source(self, source_code: str):
        """ربط الكود المصدري بخطأ تم إنشاؤه قبل توفره، وإعادة بناء الرسالة."""
        if not self.source_code:
            self.source_code = source_code
            self.args = (self.format_error(),)
        return self

    def to_dict(self) -> dict:
        """الصيغة المنظّمة للتشخيص (--json): السطر والعمود يبدآن من 1، والطول بعدد الأحرف."""
        lines = self.source_code.splitlines() if self.source_code else []
        source_line = lines[self.line - 1] if 1 <= self.line <= len(lines) else None
        result = {
            "id": self.id,
            "file": self.file,
            "severity": "warning" if self.is_warning else "error",
            "phase": PHASE_CODES.get(self.kind, "internal"),
            "phase_label": self.kind,
            "message": self.message,
            "line": self.line,
            "column": self.column,
            "length": self.length,
            "hint": self.hint,
            "notes": list(self.notes),
            "related": [dict(item) for item in self.related],
            "path": self.path,
            "source_line": source_line,
        }
        if self.unsafe is not None:
            # معرّف خطأ المنطقة الخطرة (منذ 0.7.0): يُذكر حين يوجد فقط، فلا يتغير خرج تشخيص قائم
            result["unsafe"] = self.unsafe
        if self.migration_fixes and os.environ.get("MEEM_MIGRATION_FIXES") == "1":
            result["migration_fixes"] = [dict(fix) for fix in self.migration_fixes]
        return result

    def format_error(self) -> str:
        label = f"[{self.severity} {self.kind} {self.id}]" if self.id else f"[{self.severity} {self.kind}]"
        if self.line and self.line > 0:
            # اسم الملف يظهر في برنامج متعدد الملفات فقط؛ برنامج الملف الواحد يبقى بصيغته
            where = f"{self.file}:{self.line}:{self.column}" if self.file else f"سطر {self.line}:{self.column}"
            head = f"\n{label} {where} - {self.message}"
        elif self.file:
            head = f"\n{label} {self.file} - {self.message}"
        else:
            head = f"\n{label} {self.message}"

        out = [head]

        lines = self.source_code.splitlines() if self.source_code else []
        if 1 <= self.line <= len(lines):
            line_str = lines[self.line - 1]
            col_pos = min(self.column - 1, len(line_str)) if self.column and self.column > 0 else 0
            # سطر طويل جداً: نعرض نافذة حول موضع الخطأ فقط
            if len(line_str) > MAX_SNIPPET_WIDTH:
                start = max(0, min(col_pos - MAX_SNIPPET_WIDTH // 2, len(line_str) - MAX_SNIPPET_WIDTH))
                clipped = line_str[start:start + MAX_SNIPPET_WIDTH]
                prefix = "…" if start > 0 else ""
                suffix = "…" if start + MAX_SNIPPET_WIDTH < len(line_str) else ""
                line_str = prefix + clipped + suffix
                col_pos = col_pos - start + len(prefix)
            gutter = f"{self.line:>4} | "
            blank = " " * (len(gutter) - 2) + "| "
            out.append(f"{gutter}{line_str}")
            if self.column and self.column > 0:
                # نحافظ على التبويبات كما هي كي يبقى السهم محاذياً للنص
                pad = "".join("\t" if ch == "\t" else " " for ch in line_str[:col_pos])
                width = min(self.length, max(1, len(line_str) - col_pos)) if col_pos < len(line_str) else 1
                pointer = "^" + "~" * (width - 1)
                out.append(f"{blank}{pad}{pointer}")

        for note in self.notes:
            out.append(f"  ملاحظة: {note}")
        if self.hint:
            out.append(f"  تلميح: {self.hint}")
        return "\n".join(out)


def related_position(kind, line, column=0, file=None, path=None):
    """موضع مرتبط بتشخيص، بصيغته المنظَّمة للأدوات. kind: origin / imported_from / first_definition / candidate / shadowed / shadowing_definition / conflicting_file"""
    return {"kind": kind, "file": file, "path": path, "line": line, "column": column}


def _arabic_count(n: int, one: str, two: str, few: str, many: str) -> str:
    if n == 1:
        return one
    if n == 2:
        return two
    if 3 <= n <= 10:
        return f"{n} {few}"
    return f"{n} {many}"


def dedupe_diagnostics(items):
    """يزيل التكرار (نفس الموضع والرسالة) ويرتب حسب السطر ثم العمود."""
    seen = set()
    unique = []
    for e in items:
        key = (getattr(e, "file", None), e.line, e.column, e.message)
        if key not in seen:
            seen.add(key)
            unique.append(e)
    return sorted(unique, key=diagnostic_order)


def diagnostic_order(e):
    """ترتيب العرض: بالملف (حيث يُذكر) ثم السطر ثم العمود."""
    return (getattr(e, "file", None) or "", e.line, e.column)


class CompilationFailed(Exception):
    """يجمع عدة أخطاء (وتحذيرات) اكتُشفت في مرحلة واحدة أو أكثر."""

    def __init__(self, errors, warnings=None):
        self.errors = dedupe_diagnostics(errors)
        self.warnings = dedupe_diagnostics(warnings or [])
        super().__init__(self.format_all())

    def format_all(self) -> str:
        items = sorted(self.errors + self.warnings, key=diagnostic_order)
        parts = [e.format_error() for e in items]
        if len(self.errors) > 1 or self.warnings:
            count = _arabic_count(len(self.errors), "خطأ واحد", "خطآن", "أخطاء", "خطأً")
            summary = f"\nتعذّر الإكمال: تم العثور على {count}"
            if self.warnings:
                wcount = _arabic_count(len(self.warnings), "تحذير واحد", "تحذيران", "تحذيرات", "تحذيراً")
                summary += f" و{wcount}"
            parts.append(summary + ".")
        return "\n".join(parts)


def format_warnings(warnings) -> str:
    return "\n".join(w.format_error() for w in warnings)


_NORMALIZE = str.maketrans({
    "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ؤ": "و", "ئ": "ي", "ى": "ي", "ة": "ه", "ـ": None,
    **{chr(c): None for c in range(0x064B, 0x0653)},        # التشكيل: التنوين والحركات والشدة والسكون
    "ٰ": None,
})


def normalize_arabic(name: str) -> str:
    """صورة الاسم بعد توحيد الهمزات والتاء المربوطة/الهاء والألف المقصورة وحذف التشكيل والتطويل."""
    return name.translate(_NORMALIZE)


def suggest_similar(name: str, candidates, cutoff: float = 0.6):
    """
    يرجع أقرب اسم متشابه من القائمة أو None. اسم يطابق المكتوب بعد التطبيع (أكبر/اكبر، قائمه/قائمة،
    مَربع/مربع) مقدَّم على أي تشابه آخر: هو الخطأ الإملائي الأشيع في الأسماء العربية.
    """
    pool = [c for c in candidates if isinstance(c, str) and c != name]
    wanted = normalize_arabic(name)
    same = sorted(c for c in pool if normalize_arabic(c) == wanted)
    if same:
        return same[0]
    matches = difflib.get_close_matches(name, pool, n=1, cutoff=cutoff)
    return matches[0] if matches else None


def did_you_mean(name: str, candidates, extra: str = None):
    """يبني نص تلميح 'هل تقصد ...؟' إن وجد اسم قريب."""
    match = suggest_similar(name, candidates)
    if match:
        return f"هل تقصد '{match}'؟"
    return extra