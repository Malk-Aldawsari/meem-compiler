# my_compiler/tests/test_language.py
"""
يضمن أن وصف اللغة (--list-keywords) لا يتقادم: كل كلمة يتعرف عليها المحلل اللفظي أو النحوي
يجب أن تكون في جداول language.py، وكل كلمة في الجداول يجب أن يكون المحللان يعرفانها.
"""

import ast
import json
import os
import subprocess
import sys
import unittest

from .. import language, lexer
from ..builtin_funcs import BUILTINS
from ..lang_types import ARABIC_TYPES

PACKAGE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(PACKAGE_DIR)


# ما يُقارن في المحللين وليس كلمة لغة: أسماء داخلية ووسوم لا تظهر في وصف اللغة
NOT_KEYWORDS = frozenset({"tzamn", "x"})      # "x": نوع هروب رقمي في المحلل اللفظي (\x41)


def is_word(text):
    """كلمة لغة محتملة: حروف إنجليزية صغيرة و_ وحدها، لا رسالة ولا رمز."""
    if not text.strip() or len(text) > 16 or text in NOT_KEYWORDS:
        return False
    return all(ch == "_" or "a" <= ch <= "z" for ch in text)


def words_compared_in(module_file):
    """النصوص العربية التي تُقارن بها قيمة رمز/اسم في الملف (== أو in أو consume(نوع, "كلمة"))."""
    with open(os.path.join(PACKAGE_DIR, module_file), "r", encoding="utf-8") as f:
        tree = ast.parse(f.read())
    found = set()

    def collect(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and is_word(node.value):
            found.add(node.value)
        elif isinstance(node, (ast.Tuple, ast.List, ast.Set)):
            for item in node.elts:
                collect(item)

    for node in ast.walk(tree):
        if isinstance(node, ast.Compare):
            collect(node.left)
            for comparator in node.comparators:
                collect(comparator)
        elif isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "consume" and len(node.args) >= 2:
            collect(node.args[1])
    return found


# كلمات أُزيلت من اللغة ويعرفها المحلل اللغوي ليقول «أُزيلت في كذا» ويرشد إلى البديل (0.19.0):
# ليست محجوزة، وتصلح أسماءً عادية، فلا تُنتظر في جداول language.py
REMOVED_WORDS = {"try", "iferr", "err_closure"}


class LanguageTableTests(unittest.TestCase):
    def test_keyword_tables_match_lexer_and_parser(self):
        recognised = (words_compared_in("parser.py") | words_compared_in("lexer.py")) - REMOVED_WORDS

        table = set()
        for kw in language.KEYWORDS:
            table.add(kw.word)
            table.update(kw.aliases)
        table.update(c["word"] for c in language.CONSTANTS)

        self.assertEqual(
            recognised - table, set(),
            "words the compiler knows that are not in language.py (add them to KEYWORDS or CONSTANTS)",
        )
        self.assertEqual(
            table - recognised, set(),
            "words in language.py that neither the lexer nor the parser knows",
        )

    def test_description_covers_types_builtins_and_operators(self):
        info = language.describe_language()
        self.assertEqual({t["word"] for t in info["types"]}, set(ARABIC_TYPES))
        described = set()
        for b in info["builtins"]:
            described.add(b["name"])
            described.update(b["aliases"])
            self.assertTrue(b["usage"] and b["summary"], f"the builtin {b['name']} has no usage or summary")
        # الدوال الداخلية للمكتبة القياسية (std_intrinsics) لا تظهر في وصف اللغة
        self.assertEqual(described, {name for name, builtin in BUILTINS.items() if not builtin.internal})
        self.assertTrue(any(builtin.internal for builtin in BUILTINS.values()))
        symbols = {op["symbol"] for op in info["operators"]}
        for symbol in lexer.ASSIGN_OPERATORS + lexer.COMPARE_OPERATORS + ("and", "or"):
            self.assertIn(symbol, symbols)
        for op in info["operators"]:
            self.assertTrue(op["description"], f"the operator {op['symbol']} has no description")

    def test_library_returns_no_sentinels(self):
        """
        فحص تحويل المكتبة (0.11.0، docs/design-0.11.md القسم 14.3): ما يرجع غياباً نوعه اختياري (عدد؟، نص؟) لا قيمة
        حارسة (-1، نص فارغ، لاشيء في نص). وصف المدمجة أو الدالة القياسية الذي يذكر الغياب يلزمه إرجاع اختياري.
        """
        from ..lang_types import is_optional
        from ..modules import describe_module, stdlib_dir
        mentions = ("or nil", "nil when", "nil if", "-1 when", "an empty str when", "gives nil")
        seen = set()
        for builtin in BUILTINS.values():
            if id(builtin) in seen or builtin.internal:
                continue
            seen.add(id(builtin))
            if any(m in builtin.summary for m in mentions):
                self.assertTrue(is_optional(builtin.returns), f"{builtin.names[0]}: it mentions absence and returns {builtin.returns}")
        for name in ("os", "fs", "path", "math", "random"):
            info = describe_module(name, stdlib_dir())
            for fn in info["functions"]:
                doc = " ".join(fn.get("doc", [])) if isinstance(fn.get("doc"), list) else str(fn.get("doc", ""))
                if any(m in doc for m in mentions):
                    self.assertIn("?", str(fn.get("returns", "")),
                                  f"{name}.{fn['name']}: it mentions absence and returns {fn.get('returns')}")

    def test_runtime_state_is_made_by_thread_state_alone(self):
        """
        حالة وقت التشغيل التي تكون لكل خيط مع التزامن (docs/design-concurrency.md القسم 9.5، العمل 3) تُصنع بـ
        cg.thread_state وحدها: لا GlobalVariable باسم منها في المجمّع، فالتحويل إلى thread_local في موضع واحد.
        """
        from ..codegen import CodeGenerator
        for name in os.listdir(PACKAGE_DIR):
            if not name.endswith(".py"):
                continue
            with open(os.path.join(PACKAGE_DIR, name), encoding="utf-8") as f:
                for number, line in enumerate(f, 1):
                    if "GlobalVariable(" in line:
                        for state in CodeGenerator.THREAD_STATE:
                            self.assertNotIn(f'"{state}"', line, f"{name}:{number} makes {state} without thread_state")

    def test_fixture_program_uses_every_word_of_the_language(self):
        """programs/all_language.me (ملف اختبار المجمّع وتلوين المحرر) يجب أن يستعمل كل ما في وصف اللغة."""
        with open(os.path.join(PACKAGE_DIR, "tests", "programs", "all_language.me"), "r", encoding="utf-8") as f:
            source = f.read()
        used = {str(tok.value) for tok in lexer.tokenize(source)}
        used.update({"true", "false", "nil"} & set(source.replace("(", " ").replace(")", " ").replace(",", " ").split()))
        info = language.describe_language()
        expected = set()
        for kw in info["keywords"]:
            expected.add(kw["word"])
            for alias in kw["aliases"]:
                self.assertIn(alias, source, f"the alias {alias} is not used in the fixture program")
        expected.update(t["word"] for t in info["types"])
        expected.update(c["word"] for c in info["constants"])
        for b in info["builtins"]:
            expected.add(b["name"])
            expected.update(b["aliases"])
        expected.update(op["symbol"] for op in info["operators"])
        self.assertNotIn("..", {op["symbol"] for op in info["operators"]})      # أُلغي في 0.5.0
        # ترويسة الوحدة لا تُكتب إلا في أول ملف وتغيّر قواعده كلها: تُختبر في programs/features/no_default.me
        expected.discard("no_default")
        self.assertEqual(expected - used, set(),
                         "words of the language that programs/all_language.me does not use")

    def test_list_keywords_json_from_command_line(self):
        env = dict(os.environ, PYTHONPATH=PROJECT_ROOT)
        proc = subprocess.run(
            [sys.executable, "-m", "my_compiler.main", "--list-keywords", "--json"],
            capture_output=True, cwd=PROJECT_ROOT, env=env, timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        info = json.loads(proc.stdout.decode("utf-8"))
        self.assertEqual(info, json.loads(json.dumps(language.describe_language(), ensure_ascii=False)))
        self.assertEqual(info["compound_keywords"], [])      # 0.18.0: لا كلمة مركّبة في الصيغة

    def test_builtins_declare_their_type_argument_positions(self):
        """
        (0.17.1، طلب وكيل المحرر) كل مدمجة تعلن type_args: مواضع الوسائط التي تُكتب أنواعاً لا
        قيماً، فلا يعرض المحرر أسماء المتغيرات في موضع نوع. والمعلن يطابق جدول المدمجات نفسه.
        """
        info = language.describe_language()
        for b in info["builtins"]:
            self.assertIn("type_args", b, b["name"])
            self.assertIsInstance(b["type_args"], list, b["name"])
            self.assertEqual(b["type_args"], sorted(set(b["type_args"])), b["name"])
            for position in b["type_args"]:
                self.assertIsInstance(position, int, b["name"])
                self.assertGreaterEqual(position, 0, b["name"])
                if b["max_args"] is not None:
                    self.assertLess(position, b["max_args"], b["name"])
        declared = {b["name"]: b["type_args"] for b in info["builtins"]}
        self.assertEqual(declared["alloc"], [0])           # alloc(i64, 10): الأول نوع
        self.assertEqual(declared["size_of"], [0])
        self.assertEqual(declared["print"], [])            # قيم كلها
        # والمعلن هو ما في جدول المدمجات، لا نسخة منه تتقادم
        for name, positions in declared.items():
            self.assertEqual(positions, list(BUILTINS[name].type_args), name)

    def test_features_name_the_number_exponent(self):
        """(0.17.1) الأُسّ في الحرفيات (1e9، منذ 0.12.0) لم يكن معلَناً في features فأُعلن."""
        info = language.describe_language()
        self.assertIn("number-exponent", info["features"])
        self.assertEqual(len(info["features"]), len(set(info["features"])))

    def test_check_reads_source_from_stdin_without_running_it(self):
        env = dict(os.environ, PYTHONPATH=PROJECT_ROOT)
        source = 'print("this must not be printed")\nprint(not_defined)\n'
        proc = subprocess.run(
            [sys.executable, "-m", "my_compiler.main", "--check", "--json", "--stdin", "file.me"],
            input=source.encode("utf-8"), capture_output=True, cwd=PROJECT_ROOT, env=env, timeout=60,
        )
        self.assertEqual(proc.returncode, 2)
        result = json.loads(proc.stdout.decode("utf-8"))
        self.assertFalse(result["ok"])
        self.assertEqual(result["file"], "file.me")
        self.assertEqual((result["diagnostics"][0]["line"], result["diagnostics"][0]["column"]), (2, 7))
        self.assertNotIn("this must not be printed", proc.stdout.decode("utf-8").replace(source, ""))


class CommentTests(unittest.TestCase):
    """التعليقات (0.18.1): «//» و«/* */» المتداخلة، و«#!»، وما ليس تعليقاً داخل التنصيص."""

    def strip(self, source):
        from my_compiler.lexer import strip_comments
        return strip_comments(source)

    def names(self, source):
        from my_compiler.lexer import tokenize
        from my_compiler.tokens import TOKEN_IDENT, TOKEN_STRING, TOKEN_NUMBER
        kept = (TOKEN_IDENT, TOKEN_STRING, TOKEN_NUMBER)
        return [t.value for t in tokenize(source) if t.type in kept]

    def test_the_stripper_keeps_every_line_and_column_in_place(self):
        source = 'x = 1   // تعليق\ny = 2\n'
        stripped = self.strip(source)
        self.assertEqual(len(stripped), len(source))
        self.assertEqual(stripped.count("\n"), source.count("\n"))
        self.assertEqual(stripped.splitlines()[0].rstrip(), "x = 1")
        self.assertEqual(stripped.splitlines()[1], "y = 2")

    def test_a_block_comment_spans_lines_and_nests(self):
        source = '/* a\n   b /* c */ d */\nx = 1\n'
        self.assertEqual(self.names(source), ["x", 1])
        self.assertEqual(self.strip(source).splitlines()[0].strip(), "")

    def test_a_block_comment_between_two_values_leaves_the_statement_whole(self):
        self.assertEqual(self.names('x = 2 /* بين */ + 3\n'), ["x", 2, 3])

    def test_a_comment_marker_inside_a_string_is_text(self):
        self.assertEqual(self.names('print("a // b")\n'), ["print", "a // b"])
        self.assertEqual(self.names('print("a /* b */ c")\n'), ["print", "a /* b */ c"])
        self.assertEqual(self.names("print('/')\n"), ["print"])

    def test_an_unclosed_block_comment_is_a_lexical_error_at_its_opening(self):
        from my_compiler.diagnostics import CompilerError
        from my_compiler.lexer import tokenize
        with self.assertRaises(CompilerError) as caught:
            tokenize('x = 1\n/* فُتح\nprint(x)\n')
        error = caught.exception
        self.assertEqual((error.line, error.column), (2, 1))
        self.assertEqual(error.id, "E0539")
        self.assertIn("unclosed", error.message)

    def test_the_innermost_close_does_not_end_a_nested_comment(self):
        from my_compiler.diagnostics import CompilerError
        from my_compiler.lexer import tokenize
        with self.assertRaises(CompilerError):
            tokenize('/* أول /* ثان */\nprint(1)\n')

    def test_a_shebang_is_read_on_the_first_line_only(self):
        self.assertEqual(self.names('#!/usr/bin/env meem\nx = 1\n'), ["x", 1])
        from my_compiler.diagnostics import CompilerError
        from my_compiler.lexer import tokenize
        with self.assertRaises(CompilerError):
            tokenize('x = 1\n#!/usr/bin/env meem\n')

    def test_the_hash_comment_was_removed(self):
        from my_compiler.diagnostics import CompilerError
        from my_compiler.lexer import tokenize
        with self.assertRaises(CompilerError) as caught:
            tokenize('x = 1  # تعليق\n')
        self.assertIn("//", caught.exception.hint)

    def test_a_comment_line_does_not_open_or_close_a_block(self):
        source = 'func f() i64:\n    // تعليق\n    return 1\nprint(f())\n'
        self.assertEqual(self.names(source), ["func", "f", "i64", "return", 1, "print", "f"])


if __name__ == "__main__":
    unittest.main()
