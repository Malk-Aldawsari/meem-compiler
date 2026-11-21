# my_compiler/tests/test_fuzz_parser.py
"""
تشويش المحلل اللفظي والنحوي والدلالي (منذ 0.8.0): مصادر البرامج المرجعية تُقطع وتُشوَّه ببذور ثابتة (حذف، تكرار، إدراج
رموز وكلمات، قطع عند موضع عشوائي، تبديل أسطر، بايتات عشوائية)، ويُحلَّل كل ناتج في العملية نفسها. المقبول: لا خطأ، أو
تشخيص ترجمة (CompilerError / CompilationFailed). غير ذلك — أي استثناء آخر، أي «خطأ داخلي» — يُفشل الاختبار.

    FUZZ_PARSER_CASES=20000 python -m unittest my_compiler.tests.test_fuzz_parser
"""

import glob
import os
import random
import unittest

from ..diagnostics import CompilerError, CompilationFailed, PHASE_INTERNAL
from ..parser import parse_code
from ..semantic_analyzer import SemanticAnalyzer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CASES = int(os.environ.get("FUZZ_PARSER_CASES", "1500"))
PIECES = ["(", ")", "[", "]", "{", "}", ":", ",", ".", "=", "==", "+", "-", "*", "/", "%", "!", "<", ">", "&", "|",
          "^", "~", "<<", "\"", "'", "\\", "\\x", "\\u12", "#", "\n", "\t", "    ", "0", "9223372036854775808", "1.5e",
          "if", "غير ذلك", "while", "for", "in", "func", "struct", "enum", "errors", "try", "iferr", "closure",
          "err_closure", "danger", "return", "import", "const", "extern", "match", "case", "!عدد", "pointer[", "list[",
          "func(count) count", "print(", "nil", "true", "‏", "﻿", "ـ", "\x00"]


def corpus():
    sources = []
    for path in sorted(glob.glob(os.path.join(ROOT, "tests", "programs", "**", "*.meem"), recursive=True)):
        try:
            with open(path, encoding="utf-8") as f:
                sources.append(f.read())
        except UnicodeDecodeError:
            continue
    return sources


def mutate(r, text):
    kind = r.randrange(7)
    n = len(text)
    at = r.randrange(n + 1) if n else 0
    if kind == 0:                                   # قطع: مصدر انتهى فجأة
        return text[:at]
    if kind == 1:                                   # حذف مقطع
        return text[:at] + text[at + r.randint(1, 12):]
    if kind == 2:                                   # إدراج رمز أو كلمة
        return text[:at] + r.choice(PIECES) + text[at:]
    if kind == 3:                                   # تكرار مقطع
        piece = text[at:at + r.randint(1, 40)]
        return text[:at] + piece * r.randint(2, 30) + text[at:]
    if kind == 4:                                   # تبديل سطرين
        lines = text.split("\n")
        if len(lines) > 1:
            i, j = r.randrange(len(lines)), r.randrange(len(lines))
            lines[i], lines[j] = lines[j], lines[i]
        return "\n".join(lines)
    if kind == 5:                                   # حروف عشوائية من مدى واسع
        return text[:at] + "".join(chr(r.choice((r.randint(0x20, 0x7e), r.randint(0x600, 0x6ff), r.randint(1, 0xffff))))
                                   for _ in range(r.randint(1, 8))) + text[at:]
    return text[:at] + "(" * r.randint(50, 400) + text[at:]   # تداخل عميق


def analyze(source):
    """يحلل المصدر كما يفعل --check لملف واحد؛ يرفع ما ليس تشخيص ترجمة."""
    try:
        nodes = parse_code(source)
        errors, _warnings = SemanticAnalyzer(source).analyze_program(nodes)
    except (CompilerError, CompilationFailed) as e:
        errors = e.errors if isinstance(e, CompilationFailed) else [e]
    except RecursionError:
        return                                      # main يحوّلها إلى رسالة «البرنامج أعقد مما يدعمه المجمّع»
    internal = [e for e in errors if e.kind == PHASE_INTERNAL]
    if internal:
        raise AssertionError("error inner: " + internal[0].message)


class ParserFuzzTests(unittest.TestCase):
    def test_digits_that_are_not_decimal_are_not_numbers(self):
        """كشفه التشويش (0.8.0): ❻ و² «أرقام» عند str.isdigit ولا يقرؤها int فانهار المحلل اللفظي؛ والأرقام الهندية تبقى أعداداً."""
        for text in ('x = ❻\n', 'x = 1²\n', 'print(③)\n'):
            with self.subTest(text=text):
                analyze(text)
        nodes = parse_code('x = 34 + 1\n')
        self.assertEqual(nodes[0].value_expr.left.value, 34)

    def test_mutated_sources_give_diagnostics_never_internal_errors(self):
        sources = corpus()
        self.assertGreater(len(sources), 100)
        r = random.Random(20261024)
        failures = []
        for case in range(CASES):
            text = sources[r.randrange(len(sources))]
            for _ in range(r.randint(1, 3)):
                text = mutate(r, text)
            try:
                analyze(text)
            except Exception as e:                  # كل ما ليس تشخيصاً: انهيار في المجمّع
                failures.append((case, f"{type(e).__name__}: {e}", text))
                if len(failures) >= 5:
                    break
        if failures:
            case, error, text = failures[0]
            path = os.path.join(os.environ.get("TMPDIR", "/tmp"), f"meem-fuzz-parser-{case}.meem")
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            self.fail(f"{len(failures)} حالة انهارت؛ الأولى ({case}) mhfwza in {path}: {error}")


if __name__ == "__main__":
    unittest.main()
