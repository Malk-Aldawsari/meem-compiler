# my_compiler/fixer.py
"""
--fix: يعيد كتابة الصيغ القديمة بالصيغ الجديدة دون تغيير معنى البرنامج.

ما يُصلحه (وهو ما يحذّر منه المحلل الدلالي اليوم وسيصير خطأً لاحقاً):
  * تعريف المصفوفة القديم:      م[3] = [1, 2, 3]      ←  م مصفوفة[عدد, 3] = [1, 2, 3]
  * إعادة إسنادها بالصيغة نفسها:  م[3] = [4, 5, 6]      ←  م = [4, 5, 6]
  * حاوية فارغة بلا نوع عناصر:   س = []  /  س قائمة = []  ←  س قائمة[عدد] = []   (ومثلها {})
  * حقل هيكل بلا نوع:            س = 0  /  س            ←  س عدد = 0  /  س عدد

الأنواع المكتوبة هي ما استنتجه المحلل الدلالي للبرنامج كما هو، فالبرنامج المصحَّح يطابق الأصل.
الإصلاح سطري: ما لا يطابق هذه الأشكال البسيطة (مثل [] داخل تعبير) يُترك ويُذكر في التقرير.
"""

import re

from . import lexer
from .diagnostics import CompilationFailed, CompilerError
from .parser import parse_code
from .semantic_analyzer import SemanticAnalyzer

_ID = "[^\\s" + re.escape("".join(sorted(set(lexer.IDENT_STOP)))) + "]+"
_EMPTY_ASSIGN = re.compile(
    rf"^(\s*(?:ثابت\s+)?)({_ID})(?:\s+{_ID})?(\s*=\s*)(\[\s*\]|\{{\s*\}})(\s*(?:#.*)?)$"
)


def _array_target(name):
    return re.compile(rf"^(\s*){re.escape(name)}\s*\[[^\]]*\]\s*=")


def _field_line(name):
    return re.compile(rf"^(\s*){re.escape(name)}(\s*(?:=.*|#.*)?)$")


def fix_source(code_text):
    """
    يرجع (النص المصحَّح، ما أُصلح، ما تُرك). كل عنصر في القائمتين نص وصفي يبدأ برقم السطر.
    يرفع CompilationFailed إن كان في البرنامج أخطاء (يُصلح البرنامج السليم فقط).
    """
    ast_nodes = parse_code(code_text)
    analyzer = SemanticAnalyzer(code_text)
    errors, warnings = analyzer.analyze_program(ast_nodes)
    if errors:
        raise CompilationFailed(errors, warnings)

    # الدالة تُحلَّل مرة لكل أنواع وسائطها: السطر الذي يختلف إصلاحه بين مرة وأخرى لا يُصلح آلياً
    by_line = {}
    for fix in analyzer.fixes:
        by_line.setdefault(fix["line"], set()).add((fix["kind"], fix["name"], fix["type"]))

    lines = code_text.split("\n")
    applied, skipped = [], []
    for line_no in sorted(by_line):
        variants = by_line[line_no]
        if not (1 <= line_no <= len(lines)):
            continue
        text = lines[line_no - 1]
        if len(variants) > 1:
            skipped.append(f"سطر {line_no}: النوع يختلف باختلاف استدعاءات الدالة — {text.strip()}")
            continue
        kind, name, type_text = next(iter(variants))
        new_text = text
        if kind == "array_decl":
            new_text = _array_target(name).sub(lambda m: f"{m.group(1)}{name} {type_text} =", text, count=1)
        elif kind == "array_reassign":
            new_text = _array_target(name).sub(lambda m: f"{m.group(1)}{name} =", text, count=1)
        elif kind == "empty":
            new_text = _EMPTY_ASSIGN.sub(
                lambda m: f"{m.group(1)}{m.group(2)} {type_text}{m.group(3)}{m.group(4)}{m.group(5)}", text, count=1,
            )
        elif kind == "field" and type_text:
            new_text = _field_line(name).sub(lambda m: f"{m.group(1)}{name} {type_text}{m.group(2)}", text, count=1)
        if new_text == text:
            skipped.append(f"سطر {line_no}: يحتاج تعديلاً يدوياً ({type_text or 'النوع غير معروف'}) — {text.strip()}")
        else:
            lines[line_no - 1] = new_text
            applied.append(f"سطر {line_no}: {text.strip()}   ←   {new_text.strip()}")
    return "\n".join(lines), applied, skipped


def remaining_warnings(code_text):
    """تحذيرات النص بعد الإصلاح (للتقرير)، أو None إن لم يعد يُحلَّل."""
    try:
        errors, warnings = SemanticAnalyzer(code_text).analyze_program(parse_code(code_text))
    except (CompilerError, CompilationFailed):
        return None
    return None if errors else warnings
