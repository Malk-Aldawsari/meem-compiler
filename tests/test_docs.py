# my_compiler/tests/test_docs.py
"""
أمثلة docs/ والكتاب المرجعي docs/handbook/ تُشغَّل: كل كتلة ```ميم تتبعها كتلة ```الناتج تُترجم وتُنفَّذ (بلا خيارات، ثم مع
--strict: لا تحذير غير استشاري في مثال ناجح) ويُقارن ما تطبعه على stdout بالمكتوب برمز خروج 0؛ وكل كتلة ```ميم تتبعها ```خطأ يُقارن رمز
خروجها وstdout وstderr كلها. الموقع ينقل هذه الصفحات حرفياً، فمثال لا يعمل يُفشل الاختبار.

والصفحات المولَّدة من الشيفرة (scripts/gen_handbook.py) يجب أن تطابق ما يولّده الآن، والبيان
docs/handbook/examples/manifest.json يجب أن يطابق ما تطبعه أمثلته فعلاً.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PACKAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(PACKAGE, "docs")
HANDBOOK = os.path.join(DOCS, "handbook")
PAIR = re.compile(r"```ميم\n(.*?)```\s*\n\s*```(الناتج|خطأ)\n(.*?)```", re.S)
# صفحات يقرؤها الموقع حرفياً: يجب أن يكون فيها أمثلة مجرَّبة
EXAMPLE_PAGES = ("strings-and-print.md", "semantics.md", "stdlib.md", "allocators.md", "memory.md")


def doc_pages():
    for root, dirs, files in os.walk(DOCS):
        dirs.sort()
        for name in sorted(files):
            if name.endswith(".md"):
                yield os.path.relpath(os.path.join(root, name), DOCS)


def run_example(source, flags=()):
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "example.meem")
        with open(path, "w", encoding="utf-8") as f:
            f.write(source)
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=PROJECT_ROOT)
        env.pop("MEEM_PATH", None)
        proc = subprocess.run(
            [sys.executable, "-m", "my_compiler.main", path, *flags],
            stdin=subprocess.DEVNULL, capture_output=True, cwd=tmp, env=env, timeout=60)
    return proc.stdout.decode("utf-8"), proc.stderr.decode("utf-8"), proc.returncode


def generator():
    sys.path.insert(0, PROJECT_ROOT)
    from my_compiler.scripts import gen_handbook
    return gen_handbook


class DocumentationExampleTests(unittest.TestCase):
    maxDiff = None

    def test_every_example_runs_and_prints_what_the_page_says(self):
        gen = generator()
        observed = {}
        for name in doc_pages():
            with open(os.path.join(DOCS, name), encoding="utf-8") as f:
                pairs = PAIR.findall(f.read())
            if name in EXAMPLE_PAGES:
                self.assertTrue(pairs, f"{name}: لا أمثلة مجرَّبة فيها")
            for index, (source, kind, expected) in enumerate(pairs, 1):
                with self.subTest(page=name, example=index):
                    out, err, code = run_example(source)
                    observed[f"docs/{name}#{index}"] = (out, err, code)
                    if kind == "الناتج":
                        self.assertEqual((code, out), (0, expected), err)
                        # ومع --strict: مثال ناجح بلا تحذير غير استشاري (كان --deny-deprecated حتى 0.7؛ أُزيل في 0.8.0)
                        strict_out, strict_err, strict_code = run_example(source, ("--strict",))
                        self.assertEqual((strict_code, strict_out), (0, expected), strict_err)
                    else:
                        want_code, want_out, want_err = gen.parse_error_body(expected)
                        self.assertEqual((code, out, err), (want_code, want_out, want_err))
        with open(os.path.join(HANDBOOK, "examples", "manifest.json"), encoding="utf-8") as f:
            manifest = json.load(f)
        listed = set()
        for item in manifest["examples"]:
            with self.subTest(manifest=item["path"]):
                listed.add(item["path"])
                if item["path"].startswith("docs/"):
                    self.assertIn(item["path"], observed, "مثال في البيان لا في الصفحات")
                    got = observed[item["path"]]
                else:
                    with open(os.path.join(PACKAGE, item["path"]), encoding="utf-8") as f:
                        got = run_example(f.read(), item["flags"])
                self.assertEqual((item["stdout"], item["stderr"], item["exit"]), got)
        handbook_examples = {k for k in observed if k.startswith("docs/handbook/")}
        self.assertEqual(handbook_examples - listed, set(), "أمثلة في الكتاب غائبة عن البيان: شغّل gen_handbook")

    def test_generated_handbook_pages_are_current(self):
        """الصفحات المولَّدة من الكود مطابقة لما يولّده scripts/gen_handbook.py الآن (شغّله بعد تغيير المصدر)."""
        for rel, text in generator().generated().items():
            with self.subTest(page=rel):
                with open(os.path.join(HANDBOOK, rel), encoding="utf-8") as f:
                    self.assertEqual(f.read(), text, f"{rel} قديمة: شغّل .env/bin/python -m my_compiler.scripts.gen_handbook")


def validate(value, schema, where="$"):
    """تحقق مصغَّر من JSON Schema بما يستعمله check-json.schema.json وحده: type وenum وrequired وproperties وitems."""
    kinds = schema.get("type")
    if kinds is not None:
        kinds = [kinds] if isinstance(kinds, str) else kinds
        python = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}
        ok = any((k == "integer" and isinstance(value, int) and not isinstance(value, bool))
                 or (k != "integer" and isinstance(value, python[k])) for k in kinds)
        if not ok:
            return [f"{where}: النوع {type(value).__name__} لا {kinds}"]
    problems = []
    if "enum" in schema and value not in schema["enum"]:
        problems.append(f"{where}: {value!r} ليست من {schema['enum']}")
    if isinstance(value, dict):
        problems += [f"{where}: الحقل '{k}' ناقص" for k in schema.get("required", []) if k not in value]
        for key, sub in schema.get("properties", {}).items():
            if key in value:
                problems += validate(value[key], sub, f"{where}.{key}")
    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value):
            problems += validate(item, schema["items"], f"{where}[{i}]")
    return problems


class CheckJsonSchemaTests(unittest.TestCase):
    def test_check_json_output_matches_the_published_schema(self):
        with open(os.path.join(HANDBOOK, "tools", "check-json.schema.json"), encoding="utf-8") as f:
            schema = json.load(f)
        programs = {
            "sound.meem": 'import math\nprint(math.sqrt(4.0))\n',
            "errors.m": 'x = 1\nx = "ا"\nfunc f(a i64) i64:\n    if a > 0:\n        return 1\nm = alloc_raw(i64, 1)\n',
            "syntax.meem": 'if true\n',
            "repeated.meem": 'func f() void:\n    print(1)\nfunc f() void:\n    print(2)\n',
        }
        for name, source in programs.items():
            with self.subTest(program=name):
                with tempfile.TemporaryDirectory() as tmp:
                    path = os.path.join(tmp, name)
                    with open(path, "w", encoding="utf-8") as f:
                        f.write(source)
                    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=PROJECT_ROOT)
                    proc = subprocess.run([sys.executable, "-m", "my_compiler.main", "--check", "--json", path],
                                          capture_output=True, cwd=tmp, env=env, timeout=60)
                report = json.loads(proc.stdout.decode("utf-8"))
                self.assertEqual(validate(report, schema), [])
                self.assertEqual(proc.returncode, 0 if report["ok"] else 2)


# ------------------------------------------------------- صدق الكتاب (0.17.2)
# الكتاب «المصدر الوحيد الموثوق»، فما يتقادم فيه عيب: اسم أُزيل من اللغة، أو إصدار لا يطابق المجمّع،
# أو عدّ لا يطابق warning_policy. هذه الفحوص تمنع عودتها (قرار المالك 2026-11-14).

FENCE = re.compile(r"^```(\S*)")
INLINE = re.compile(r"`([^`\n]+)`")
TOKEN = re.compile(r"\w+")
# توقيعات مدمجات اسم وسيطها «عدد» (نصها في builtin_funcs.BUILTINS، والصفحة مولَّدة منه): اسم وسيط لا اسم نوع
USAGE_SIGNATURES = ("alloc(kind, count", "alloc_raw(kind, count", "try_alloc(kind, count", "alloc(n, count",
                    "وسّع(م, عدد", "احجز_محاذى(ن, عدد", "انسخ_ذاكرة(الى, من, عدد", "صفّر(م, عدد")
NUMBER_WORDS = {9: "تسعة", 10: "عشرة", 11: "أحد عشر", 12: "اثنا عشر", 13: "ثلاثة عشر",
                14: "أربعة عشر", 15: "خمسة عشر"}


def handbook_pages():
    """(اسم للعرض، المسار) لكل صفحة يجب أن تكون صادقة: الكتاب كله، وصفحات الموقع المنقولة حرفياً."""
    for root, dirs, files in os.walk(HANDBOOK):
        dirs.sort()
        for name in sorted(files):
            if name.endswith(".md"):
                rel = os.path.relpath(os.path.join(root, name), HANDBOOK)
                yield rel, os.path.join(HANDBOOK, rel)
    for name in EXAMPLE_PAGES:
        yield name, os.path.join(DOCS, name)


def meem_code(text):
    """(رقم السطر، شيفرة ميم) لكل كتلة ```ميم ولكل مقطع سطري `...` خارج الكتل."""
    out, lang = [], None
    for number, line in enumerate(text.split("\n"), 1):
        fence = FENCE.match(line)
        if fence:
            lang = None if lang is not None else fence.group(1)
            continue
        if lang == "ميم":
            out.append((number, line))
        elif lang is None:
            out += [(number, span) for span in INLINE.findall(line)]
    return out


class HandbookTruthTests(unittest.TestCase):
    def test_removed_type_names_are_not_written_in_handbook_code(self):
        """لا اسم أُزيل من اللغة (`عدد`، `كسر`، `حجم`) في شيفرة الكتاب: الأسماء من lang_types لا قائمة هنا."""
        sys.path.insert(0, PROJECT_ROOT)
        from my_compiler.lang_types import REMOVED_TYPE_NAMES
        found = []
        for rel, path in handbook_pages():
            # أدلة الترحيل تصف إصدارات أقدم: ذكر الاسم القديم فيها هو عملها
            if rel.startswith("migration" + os.sep) or rel.startswith("migration/"):
                continue
            with open(path, encoding="utf-8") as f:
                text = f.read()
            lines = text.split("\n")
            for number, code in meem_code(text):
                if any(sig in code for sig in USAGE_SIGNATURES):
                    continue
                # جملة تقول إن الاسم أُزيل («أُزيلا»، «الأسماء المزالة»): صِدق لا تقادم
                if any(mark in lines[number - 1] for mark in ("أُزيل", "مزال")):
                    continue
                for token in TOKEN.findall(code):
                    if token in REMOVED_TYPE_NAMES:
                        found.append(f"{rel}:{number}: '{token}' azyl — write "
                                     f"'{REMOVED_TYPE_NAMES[token]}' ({code.strip()[:60]})")
        self.assertEqual(found, [], 'asmaa removed in alktab:\n' + "\n".join(found))

    def test_removed_type_names_are_not_written_in_current_docs(self):
        """وثائق docs/ الحالية بلا اسم مزال؛ وسجلّات التصميم مستثناة بسطر في رأسها يقول ذلك."""
        sys.path.insert(0, PROJECT_ROOT)
        from my_compiler.lang_types import REMOVED_TYPE_NAMES
        found = []
        for rel in doc_pages():
            if rel.startswith("handbook" + os.sep) or os.path.basename(rel).startswith("release-"):
                continue        # الكتاب له فحصه، ووثائق الإصدارات سجلّ ما كان في إصداره
            path = os.path.join(DOCS, rel)
            with open(path, encoding="utf-8") as f:
                text = f.read()
            if "سجل تصميم تاريخي" in text:
                continue        # سجلّ تصميم: السطر في رأسه يقول إن أسماءه قد تكون قديمة
            lines = text.split("\n")
            for number, code in meem_code(text):
                if any(sig in code for sig in USAGE_SIGNATURES) or "<" in code:
                    continue        # اسم وسيط «عدد»، أو قالب خرج فيه <عدد الكتل> نصاً
                if any(mark in lines[number - 1] for mark in ("أُزيل", "مزال")):
                    continue
                for token in TOKEN.findall(code):
                    if token in REMOVED_TYPE_NAMES:
                        found.append(f"{rel}:{number}: '{token}' azyl — write "
                                     f"'{REMOVED_TYPE_NAMES[token]}' ({code.strip()[:60]})")
        self.assertEqual(found, [], 'asmaa removed in wthayq halya:\n' + "\n".join(found))

    def test_handbook_says_the_version_it_describes(self):
        """ترويسة الكتاب تذكر إصدار المجمّع نفسه: «يصف 0.17.2» لا إصداراً سابقاً."""
        sys.path.insert(0, PROJECT_ROOT)
        from my_compiler import __version__
        with open(os.path.join(HANDBOOK, "README.md"), encoding="utf-8") as f:
            head = f.read()
        self.assertIn(f"يصف **{__version__}**", head)
        self.assertIn(f"`v{__version__}`", head)

    def test_warning_policy_counts_and_ids_match_the_policy_module(self):
        """عدّ التحذيرات ومعرّفاتها في CHANGELOG ودليل الترحيل من warning_policy، فلا يتقادم العدّ."""
        sys.path.insert(0, PROJECT_ROOT)
        from my_compiler import warning_policy
        places = [   # (الملف، الجملة، مجموعة السياسة، ما ينتهي عنده القسم)
            (os.path.join(PACKAGE, "CHANGELOG.md"), "تحذيراً صارت أخطاء ترجمة", warning_policy.AS_ERROR, "\n- "),
            (os.path.join(PACKAGE, "CHANGELOG.md"), "thdhyra khrjt from mode default",
             warning_policy.AS_UNPROVEN, "\n- "),
            (os.path.join(HANDBOOK, "migration", "0.16-to-0.17.md"), "تحذيراً صارت أخطاء ترجمة",
             warning_policy.AS_ERROR, "\n### "),
            (os.path.join(HANDBOOK, "migration", "0.16-to-0.17.md"), "thdhyra khrjt from mode default",
             warning_policy.AS_UNPROVEN, "\n### "),
        ]
        for path, phrase, policy, end in places:
            with self.subTest(page=os.path.basename(path), phrase=phrase):
                with open(path, encoding="utf-8") as f:
                    text = f.read()
                where = text.find(phrase)
                self.assertNotEqual(where, -1, f"sentence ghayba: {phrase}")
                line_start = text.rfind("\n", 0, where) + 1
                self.assertIn(NUMBER_WORDS[len(policy)], text[line_start:where],
                              f"العدّ لا يطابق warning_policy ({len(policy)}): {text[line_start:where]!r}")
                # المعرّفات المذكورة في القسم (حتى الجملة التالية من نوعها أو آخر القسم)
                rest = text[where:]
                cut = rest.find(end, len(phrase))
                if cut != -1:
                    rest = rest[:cut]
                self.assertEqual(sorted(set(re.findall(r"E0\d{3}", rest))), sorted(policy),
                                 "المعرّفات المذكورة لا تطابق warning_policy")

    def test_catalog_gives_exit_code_2_to_warnings_that_became_errors(self):
        """فهرس الرسائل: كل تحذير صار خطأ ترجمة رمز خروجه 2 لا 0."""
        sys.path.insert(0, PROJECT_ROOT)
        from my_compiler import warning_policy
        with open(os.path.join(HANDBOOK, "errors", "catalog.md"), encoding="utf-8") as f:
            rows = [line for line in f if line.startswith("| `E0")]
        exits = {}
        for row in rows:
            cells = [cell.strip() for cell in row.strip().strip("|").split("|")]
            exits[cells[0].strip("`")] = cells[2]
        for ident in warning_policy.AS_ERROR:
            with self.subTest(message=ident):
                self.assertEqual(exits.get(ident), "2", f"{ident} صار خطأ ترجمة فرمز خروجه 2")


if __name__ == "__main__":
    unittest.main()
