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


def is_word(text):
    """كلمة لغة محتملة: أحرف عربية (أو _) قد تفصلها مسافة، لا رسالة ولا رمز."""
    if not text.strip() or len(text) > 16:
        return False
    return all(ch == "_" or ch == " " or "؀" <= ch <= "ۿ" for ch in text)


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


class LanguageTableTests(unittest.TestCase):
    def test_keyword_tables_match_lexer_and_parser(self):
        recognised = words_compared_in("parser.py") | words_compared_in("lexer.py")

        table = set()
        for kw in language.KEYWORDS:
            table.add(kw.word)
            table.update(kw.aliases)
        for compound in language.COMPOUND_KEYWORDS:
            # "غير ذلك" رمز واحد عند المحلل اللفظي (يطابق جزأيه)، و"غير ذلك اذا" تتابع منه ومن "اذا"
            table.update(compound["words"].split())
        table.add("غير ذلك")
        table.update(c["word"] for c in language.CONSTANTS)

        self.assertEqual(
            recognised - table, set(),
            "كلمات يعرفها المحلل وليست في language.py (أضفها إلى KEYWORDS أو CONSTANTS)",
        )
        self.assertEqual(
            table - recognised, set(),
            "كلمات في language.py لا يعرفها المحلل اللفظي ولا النحوي",
        )

    def test_description_covers_types_builtins_and_operators(self):
        info = language.describe_language()
        self.assertEqual({t["word"] for t in info["types"]}, set(ARABIC_TYPES))
        described = set()
        for b in info["builtins"]:
            described.add(b["name"])
            described.update(b["aliases"])
            self.assertTrue(b["usage"] and b["summary"], f"المدمجة {b['name']} بلا صيغة أو وصف")
        # الدوال الداخلية للمكتبة القياسية (std_intrinsics) لا تظهر في وصف اللغة
        self.assertEqual(described, {name for name, builtin in BUILTINS.items() if not builtin.internal})
        self.assertTrue(any(builtin.internal for builtin in BUILTINS.values()))
        symbols = {op["symbol"] for op in info["operators"]}
        for symbol in lexer.ASSIGN_OPERATORS + lexer.COMPARE_OPERATORS + ("و", "او"):
            self.assertIn(symbol, symbols)
        for op in info["operators"]:
            self.assertTrue(op["description"], f"المعامل {op['symbol']} بلا وصف")

    def test_library_returns_no_sentinels(self):
        """
        فحص تحويل المكتبة (0.11.0، docs/design-0.11.md القسم 14.3): ما يرجع غياباً نوعه اختياري (عدد؟، نص؟) لا قيمة
        حارسة (-1، نص فارغ، لاشيء في نص). وصف المدمجة أو الدالة القياسية الذي يذكر الغياب يلزمه إرجاع اختياري.
        """
        from ..lang_types import is_optional
        from ..modules import describe_module, stdlib_dir
        mentions = ("أو لاشيء", "لاشيء إن", "لاشيء عند", "-1 إن", "نص فارغ إن", "يعطي لاشيء")
        seen = set()
        for builtin in BUILTINS.values():
            if id(builtin) in seen or builtin.internal:
                continue
            seen.add(id(builtin))
            if any(m in builtin.summary for m in mentions):
                self.assertTrue(is_optional(builtin.returns), f"{builtin.names[0]}: يذكر الغياب ويرجع {builtin.returns}")
        for name in ("نظام", "ملفات", "مسارات", "رياضيات", "عشوائي"):
            info = describe_module(name, stdlib_dir())
            for fn in info["functions"]:
                doc = " ".join(fn.get("doc", [])) if isinstance(fn.get("doc"), list) else str(fn.get("doc", ""))
                if any(m in doc for m in mentions):
                    self.assertIn("؟", str(fn.get("returns", "")), f"{name}.{fn['name']}: يذكر الغياب ويرجع {fn.get('returns')}")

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
                            self.assertNotIn(f'"{state}"', line, f"{name}:{number} يصنع {state} بغير thread_state")

    def test_fixture_program_uses_every_word_of_the_language(self):
        """programs/كل_اللغة.م (ملف اختبار المجمّع وتلوين المحرر) يجب أن يستعمل كل ما في وصف اللغة."""
        with open(os.path.join(PACKAGE_DIR, "tests", "programs", "كل_اللغة.م"), "r", encoding="utf-8") as f:
            source = f.read()
        used = {str(tok.value) for tok in lexer.tokenize(source)}
        used.update({"صواب", "خطاء", "لاشيء"} & set(source.replace("(", " ").replace(")", " ").replace(",", " ").split()))
        info = language.describe_language()
        expected = set()
        for kw in info["keywords"]:
            # "إذا" يوحّدها المحلل اللفظي مع "اذا"، فنبحث عنها في النص نفسه
            expected.add(kw["word"])
            for alias in kw["aliases"]:
                self.assertIn(alias, source, f"الصيغة البديلة {alias} غير مستعملة في ملف الاختبار")
        expected.update(t["word"] for t in info["types"])
        expected.update(c["word"] for c in info["constants"])
        for b in info["builtins"]:
            expected.add(b["name"])
            expected.update(b["aliases"])
        expected.update(op["symbol"] for op in info["operators"])
        self.assertNotIn("..", {op["symbol"] for op in info["operators"]})      # أُلغي في 0.5.0
        expected.add("غير ذلك")
        # ترويسة الوحدة لا تُكتب إلا في أول ملف وتغيّر قواعده كلها: تُختبر في programs/ميزات/بلا_افتراضي.م
        expected.discard("بلا_افتراضي")
        self.assertEqual(expected - used, set(), "كلمات من اللغة غير مستعملة في programs/كل_اللغة.م")
        self.assertIn("غير ذلك اذا", source)

    def test_list_keywords_json_from_command_line(self):
        env = dict(os.environ, PYTHONPATH=PROJECT_ROOT)
        proc = subprocess.run(
            [sys.executable, "-m", "my_compiler.main", "--list-keywords", "--json"],
            capture_output=True, cwd=PROJECT_ROOT, env=env, timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        info = json.loads(proc.stdout.decode("utf-8"))
        self.assertEqual(info, json.loads(json.dumps(language.describe_language(), ensure_ascii=False)))
        self.assertIn("غير ذلك اذا", [c["words"] for c in info["compound_keywords"]])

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
        self.assertEqual(declared["احجز"], [0])            # احجز(عدد64, 10): الأول نوع
        self.assertEqual(declared["حجم_النوع"], [0])
        self.assertEqual(declared["اطبع"], [])             # قيم كلها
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
        source = 'اطبع("لا يجب أن يُطبع")\nاطبع(غير_معرف)\n'
        proc = subprocess.run(
            [sys.executable, "-m", "my_compiler.main", "--check", "--json", "--stdin", "ملف.م"],
            input=source.encode("utf-8"), capture_output=True, cwd=PROJECT_ROOT, env=env, timeout=60,
        )
        self.assertEqual(proc.returncode, 2)
        result = json.loads(proc.stdout.decode("utf-8"))
        self.assertFalse(result["ok"])
        self.assertEqual(result["file"], "ملف.م")
        self.assertEqual((result["diagnostics"][0]["line"], result["diagnostics"][0]["column"]), (2, 6))
        self.assertNotIn("لا يجب أن يُطبع", proc.stdout.decode("utf-8").replace(source, ""))


if __name__ == "__main__":
    unittest.main()
