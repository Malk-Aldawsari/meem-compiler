# my_compiler/fixer.py
"""
--fix: يعيد كتابة الصيغ القديمة بالصيغ الجديدة دون تغيير معنى البرنامج.

ما يُصلحه (وهو ما يحذّر منه المحلل الدلالي اليوم وسيصير خطأً لاحقاً):
  * تعريف المصفوفة القديم:      م[3] = [1, 2, 3]      ←  م مصفوفة[عدد, 3] = [1, 2, 3]
  * إعادة إسنادها بالصيغة نفسها:  م[3] = [4, 5, 6]      ←  م = [4, 5, 6]
  * حاوية فارغة بلا نوع عناصر:   س = []  /  س قائمة = []  ←  س قائمة[عدد] = []   (ومثلها {})
  * حقل هيكل بلا نوع:            س = 0  /  س            ←  س عدد = 0  /  س عدد
  * عامل الدمج المهجور '..':
      - وسيطاً مباشراً لـ اطبع/اقرأ:  اطبع("مج: " .. 1 + 2)   ←  اطبع("مج: ", 1 + 2)
      - في غير ذلك '+'، وكل طرف غير نصي يُغلَّف كاملاً بـ نص(...) لأن '+' أقوى ربطاً من '..':
          "مج: " .. 1 + 2   ←  "مج: " + نص(1 + 2)          "ا" + "ب" .. 3   ←  "ا" + "ب" + نص(3)

الأنواع المكتوبة هي ما استنتجه المحلل الدلالي للبرنامج كما هو، فالبرنامج المصحَّح يطابق الأصل.
الإصلاح سطري: ما لا يطابق هذه الأشكال البسيطة (مثل [] داخل تعبير) يُترك ويُذكر في التقرير.
"""

import re

from . import lexer
from .diagnostics import CompilationFailed, CompilerError
from .modules import load_program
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


def _analyze(code_text, path):
    """يحلل الملف (مع ما يستورده إن عُرف مساره) ويرجع (المحلل، مفتاح وحدته أو None)."""
    analyzer = SemanticAnalyzer(code_text)
    if path is None:
        errors, warnings = analyzer.analyze_program(parse_code(code_text))
        return analyzer, None, errors, warnings
    program = load_program(path, code_text)
    errors, warnings = analyzer.analyze_program(program)
    return analyzer, program.main.key, errors, warnings


def _concat_edits(analyzer, main_key, warnings, lines):
    """
    تعديلات '..' لكل سطر: {السطر: [(عمود بداية، عمود نهاية، بديل)...]}، ومعها ما لا يُصلح آلياً.
    الموضع الذي حُلّل بأنواع مختلفة (دالة استُدعيت بأنواع عدة) أو لم تُعرف أنواع أطرافه، أو لم يُحلَّل أصلاً
    (دالة لم تُستدعَ)، يُترك مع تحذيره: كتابة '+' بلا نص(...) حيث يلزم، أو بها حيث لا يلزم، تغيّر المعنى.
    """
    edits_by_line, skipped, covered = {}, [], {}
    for (module, line, _column), variants in sorted(analyzer.concat_fixes.items(), key=lambda item: item[0][1:]):
        if module not in (None, main_key) or not (1 <= line <= len(lines)):
            continue
        text = lines[line - 1].strip()
        if len(variants) > 1:
            skipped.append(f"سطر {line}: '..' هنا تختلف أنواع أطرافها باختلاف استدعاءات الدالة — {text}")
            continue
        edits = next(iter(variants))
        if isinstance(edits, str):
            skipped.append(f"سطر {line}: '..' لا تُصلح آلياً ({edits}) — {text}")
            continue
        edits_by_line.setdefault(line, []).extend(edits)
        covered.setdefault(line, set()).update(start for start, end, new in edits if end == start + 2 or new == ",")
    # كل '..' حُذّر منها ولم يصلها تعديل: في جسم لم يُحلَّل
    for warning in warnings:
        if warning.deprecated != "concat-dots" or warning.file not in (None, analyzer.file_label_of(main_key)):
            continue
        fixed_here = edits_by_line.get(warning.line, [])
        if not any(start <= warning.column < end for start, end, _new in fixed_here):
            already = any(item.startswith(f"سطر {warning.line}:") for item in skipped)
            if not already and 1 <= warning.line <= len(lines):
                skipped.append(f"سطر {warning.line}: '..' في دالة لم تُستدعَ فلم تُحلَّل أنواعها — "
                               f"{lines[warning.line - 1].strip()}")
    return edits_by_line, skipped


def _apply_edits(text, edits):
    """يطبّق تعديلات سطر من آخره إلى أوله (الأعمدة تبدأ من 1 وتعدّ الأحرف)."""
    for start, end, new in sorted(set(edits), key=lambda edit: (edit[0], edit[1]), reverse=True):
        text = text[:start - 1] + new + text[end - 1:]
    return text


def fix_source(code_text, path=None):
    """
    يرجع (النص المصحَّح، ما أُصلح، ما تُرك). كل عنصر في القائمتين نص وصفي يبدأ برقم السطر.
    يرفع CompilationFailed إن كان في البرنامج أخطاء (يُصلح البرنامج السليم فقط).
    """
    analyzer, main_key, errors, warnings = _analyze(code_text, path)
    if errors:
        raise CompilationFailed(errors, warnings)

    # الدالة تُحلَّل مرة لكل أنواع وسائطها: السطر الذي يختلف إصلاحه بين مرة وأخرى لا يُصلح آلياً
    by_line = {}
    for fix in analyzer.fixes:
        if fix.get("module") not in (None, main_key):
            continue                    # صيغة قديمة في ملف مستورد: يُصلح ذلك الملف على حدة
        by_line.setdefault(fix["line"], set()).add((fix["kind"], fix["name"], fix["type"]))

    lines = code_text.split("\n")
    original = list(lines)
    concat_edits, skipped = _concat_edits(analyzer, main_key, warnings, lines)
    for line_no, edits in concat_edits.items():
        lines[line_no - 1] = _apply_edits(lines[line_no - 1], edits)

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
    applied = [f"سطر {index + 1}: {old.strip()}   ←   {new.strip()}"
               for index, (old, new) in enumerate(zip(original, lines)) if old != new]
    return "\n".join(lines), applied, sorted(skipped, key=lambda item: int(item.split()[1].rstrip(":")))


def remaining_warnings(code_text, path=None):
    """تحذيرات النص بعد الإصلاح (للتقرير)، أو None إن لم يعد يُحلَّل."""
    try:
        _analyzer, _key, errors, warnings = _analyze(code_text, path)
    except (CompilerError, CompilationFailed):
        return None
    return None if errors else warnings
