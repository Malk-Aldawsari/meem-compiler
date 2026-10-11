# my_compiler/tests/test_dict_modes.py
"""
القاموس بكل مساراته (docs/hashmap.md): كل برنامج مرجعي فيه قاموس يُشغَّل، فوق تشغيله المعتاد، بمفتاحَي الاختبار، ويجب أن يطابق الناتج المرجعي نفسه (المخرجات، stderr، رمز الخروج):

    MEEM_DICT_SMALL=0         جدول التجزئة دائماً، حتى لأصغر قاموس (الشواهد والرصّ في كل قاموس)
    MEEM_DICT_IMPL=linear     التنفيذ الخطّي المرجعي لكل الأحجام (بحث بالمفاتيح وحذف بالإزاحة، كما قبل المرحلة 5)

الوضع الافتراضي (عتبة 8) هو ما تشغّله test_golden. البذور العشوائية تُشغَّل بهذه المفاتيح من سطر الأوامر:
    MEEM_DICT_SMALL=0 FUZZ_SEEDS=0-500 python -m unittest my_compiler.tests.test_differential
"""

import os
import unittest

from . import test_golden

MODES = (
    ("جدول دائماً", {"MEEM_DICT_SMALL": "0"}),
    ("خطّي مرجعي", {"MEEM_DICT_IMPL": "linear"}),
)
MODE_VARIABLES = ("MEEM_DICT_SMALL", "MEEM_DICT_IMPL")


def uses_dict(path):
    with open(path, encoding="utf-8", errors="replace") as f:      # من البرامج ما هو عمداً ليس UTF-8
        text = f.read()
    return "قاموس" in text or "{" in text


class DictModeTests(unittest.TestCase):
    maxDiff = None


def _make_test(path):
    def test(self):
        with open(os.path.splitext(path)[0] + ".out", encoding="utf-8") as f:
            expected = f.read()
        saved = {name: os.environ.get(name) for name in MODE_VARIABLES}
        try:
            for title, variables in MODES:
                for name in MODE_VARIABLES:
                    os.environ.pop(name, None)
                os.environ.update(variables)
                with self.subTest(mode=title):
                    self.assertEqual(expected, test_golden.run_program(path))
        finally:
            for name, value in saved.items():
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value
    return test


# وضع البناء والمجمّع الخارجي لهما تشغيلهما الخاص؛ ومفاتيح الاختبار تُقرأ عند الترجمة في هذه الشجرة
if not (test_golden.UPDATE or test_golden.BUILD_MODE or test_golden.EXTERNAL_COMMAND):
    for _path in test_golden.discover_programs():
        if uses_dict(_path) and os.path.exists(os.path.splitext(_path)[0] + ".out"):
            _rel = os.path.splitext(os.path.relpath(_path, test_golden.PROGRAMS_DIR))[0]
            setattr(DictModeTests, "test_" + _rel.replace(os.sep, "__"), _make_test(_path))
