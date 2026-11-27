# my_compiler/fixer.py
"""
--fix: يعيد كتابة الصيغ القديمة بالصيغ الجديدة دون تغيير معنى البرنامج.

ما يُصلحه (صيغ أُزيلت في 0.8.0 بعد أن كانت مهجورة بتحذير؛ يرفضها المحلل الدلالي بخطأ يذكر --fix):
  * تعريف المصفوفة القديم:      م[3] = [1, 2, 3]      ←  م مصفوفة[عدد, 3] = [1, 2, 3]
  * إعادة إسنادها بالصيغة نفسها:  م[3] = [4, 5, 6]      ←  م = [4, 5, 6]
  * حاوية فارغة بلا نوع عناصر:   س = []  /  س قائمة = []  ←  س قائمة[عدد] = []   (ومثلها {})
  * حقل هيكل بلا نوع:            س = 0  /  س            ←  س عدد = 0  /  س عدد
  * اسم صار كلمة محجوزة في 0.7.0 (خاتمه، خطر) لمتغير أو دالة أو معامل: يُعاد تسميته بشرطة في آخره (خاتمه_)، في كل
    مواضعه. يسبق الإصلاحات الأخرى: البرنامج بالاسم القديم لا يُحلَّل نحوياً.

ترحيل 0.7.0 (docs/migration-log.md): البرنامج القديم يعمل بلا تعديل، يحجز من المخصص الافتراضي ويعيد ذاكرته عند
الخروج؛ --fix لا يضيف حرر ولا خاتمه (أين تُعاد الذاكرة قرار لا يُخمَّن)، ولا يختار مخصصاً صريحاً.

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
_COMMENT = r"//.*"              # 0.18.1: التعليق «//» (وكان «#»)
_EMPTY_ASSIGN = re.compile(
    rf"^(\s*(?:const\s+)?)({_ID})(?:\s+{_ID})?(\s*=\s*)(\[\s*\]|\{{\s*\}})(\s*(?:{_COMMENT})?)$"
)


def _array_target(name):
    return re.compile(rf"^(\s*){re.escape(name)}\s*\[[^\]]*\]\s*=")


def _field_line(name):
    return re.compile(rf"^(\s*){re.escape(name)}(\s*(?:=.*|{_COMMENT})?)$")


def _analyze(code_text, path):
    """يحلل الملف (مع ما يستورده إن عُرف مساره) ويرجع (المحلل، مفتاح وحدته أو None)."""
    analyzer = SemanticAnalyzer(code_text)
    if path is None:
        errors, warnings = analyzer.analyze_program(parse_code(code_text))
        return analyzer, None, errors, warnings
    program = load_program(path, code_text)
    errors, warnings = analyzer.analyze_program(program)
    return analyzer, program.main.key, errors, warnings


# كلمات حُجزت في 0.7.0: صيغتها (بعدها) كما يقرؤها المحلل النحوي، وما عداها استعمال لها اسماً
NEW_KEYWORDS = ("closure", "danger")
_NAME_FOLLOWERS = ("=", "+=", "-=", "*=", "/=", "%=", "(", "[", ".", ",", ")", "]", "}", ":")


def _keyword_use(tokens, i):
    """هل الرمز رقم i (خاتمه أو خطر) مستعمل كلمةً في صيغتها، لا اسماً؟"""
    from .tokens import TOKEN_IDENT, TOKEN_NEWLINE, TOKEN_INDENT, TOKEN_DEDENT
    tok = tokens[i]
    prev = tokens[i - 1] if i > 0 else None
    nxt = tokens[i + 1] if i + 1 < len(tokens) else None
    at_start = prev is None or prev.type in (TOKEN_NEWLINE, TOKEN_INDENT, TOKEN_DEDENT) or (
        prev.type == TOKEN_IDENT and prev.value == "private")
    if not at_start or nxt is None:
        return False
    if tok.value == "danger":
        return (nxt.value == ":") or (nxt.type == TOKEN_IDENT and nxt.value == "func")
    # خاتمه: تتبعها جملة (اسم يبدأ استدعاءً أو إسناداً)، لا علامة إسناد أو قوس أو نهاية سطر
    return nxt.type == TOKEN_IDENT and nxt.value not in _NAME_FOLLOWERS


def rename_new_keywords(code_text):
    """
    (النص، ما أُصلح): كل استعمال لـ خاتمه أو خطر اسماً يُعاد تسميته (الاسم وبعده شرطة سفلية، أو أكثر إن كان
    الاسم الجديد مستعملاً). على رموز المحلل اللفظي، فالنصوص والتعليقات لا تُمسّ.
    """
    from .tokens import TOKEN_IDENT
    try:
        tokens = lexer.tokenize(code_text)
    except CompilerError:
        return code_text, []
    used = {t.value for t in tokens if t.type == TOKEN_IDENT}
    targets = {}
    for i, tok in enumerate(tokens):
        if tok.type == TOKEN_IDENT and tok.value in NEW_KEYWORDS and not _keyword_use(tokens, i):
            if tok.value not in targets:
                new = tok.value + "_"
                while new in used:
                    new += "_"
                targets[tok.value] = new
    if not targets:
        return code_text, []
    lines = code_text.split("\n")
    edits = {}
    for i, tok in enumerate(tokens):
        if tok.type == TOKEN_IDENT and tok.value in targets and not _keyword_use(tokens, i):
            edits.setdefault(tok.line, []).append(tok)
    applied = []
    for line_no, toks in sorted(edits.items()):
        text = lines[line_no - 1]
        for tok in sorted(toks, key=lambda t: t.column, reverse=True):
            start = tok.column - 1
            if text[start:start + len(tok.value)] == tok.value:
                text = text[:start] + targets[tok.value] + text[start + len(tok.value):]
        applied.append(f"line {line_no}: {lines[line_no - 1].strip()}   ←   {text.strip()}   "
                       f"(a reserved word since 0.7.0)")
        lines[line_no - 1] = text
    return "\n".join(lines), applied


def fix_source(code_text, path=None):
    """
    يرجع (النص المصحَّح، ما أُصلح، ما تُرك). كل عنصر في القائمتين نص وصفي يبدأ برقم السطر.
    يرفع CompilationFailed إن كان في البرنامج أخطاء غير الصيغ المُزالة (يُصلح البرنامج السليم فيما عداها).
    """
    code_text, renamed = rename_new_keywords(code_text)
    fixed, applied, skipped = _fix_old_forms(code_text, path)
    return fixed, renamed + applied, skipped


def _fix_old_forms(code_text, path):
    analyzer, main_key, errors, warnings = _analyze(code_text, path)
    if any(not getattr(e, "removed_form", False) for e in errors):
        raise CompilationFailed(errors, warnings)

    # الدالة تُحلَّل مرة لكل أنواع وسائطها: السطر الذي يختلف إصلاحه بين مرة وأخرى لا يُصلح آلياً
    by_line = {}
    for fix in analyzer.fixes:
        if fix.get("module") not in (None, main_key):
            continue                    # صيغة قديمة في ملف مستورد: يُصلح ذلك الملف على حدة
        by_line.setdefault(fix["line"], set()).add((fix["kind"], fix["name"], fix["type"]))

    lines = code_text.split("\n")
    original = list(lines)
    skipped = []

    for line_no in sorted(by_line):
        variants = by_line[line_no]
        if not (1 <= line_no <= len(lines)):
            continue
        text = lines[line_no - 1]
        if len(variants) > 1:
            skipped.append(f"line {line_no}: the type differs between the function's calls — {text.strip()}")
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
            skipped.append(f"line {line_no}: it needs a change by hand ({type_text or 'the type is not known'}) — {text.strip()}")
        else:
            lines[line_no - 1] = new_text
    applied = [f"line {index + 1}: {old.strip()}   ←   {new.strip()}"
               for index, (old, new) in enumerate(zip(original, lines)) if old != new]
    return "\n".join(lines), applied, sorted(skipped, key=lambda item: int(item.split()[1].rstrip(":")))


def remaining_warnings(code_text, path=None):
    """تحذيرات النص بعد الإصلاح (للتقرير)، أو None إن لم يعد يُحلَّل."""
    try:
        _analyzer, _key, errors, warnings = _analyze(code_text, path)
    except (CompilerError, CompilationFailed):
        return None
    return None if errors else warnings
