# my_compiler/tests/test_message_ids.py
"""
سجلّ معرّفات الرسائل (message_ids.py، منذ 0.8.0): المعرّف ثابت لا يتغير ولا يتكرر ولا يُعاد استعماله، وكل رسالة في
مصادر المجمّع والمكتبة القياسية لها معرّف، وكل تشخيص في مخرجات البرامج المرجعية يحمل معرّفه.

إضافة رسالة: سطر في آخر MESSAGES بالمعرّف التالي. تغيير نصها: يُعدَّل النص في سطرها. حذفها: ينتقل سطرها إلى RETIRED.
"""

import os
import re
import unittest

from .. import message_ids
from ..diagnostics import CompilerError, PHASE_SEMANTIC, SEVERITY_WARNING

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PHASES = {"lexical", "syntax", "semantic", "warning", "codegen", "runtime"}
LABEL = re.compile(r"^\[(?:lexical|syntax|semantic|codegen|runtime|internal) (?:error|warning)[^\]\n]*\]", re.M)


def scanner():
    from my_compiler.scripts import gen_handbook
    return gen_handbook


class MessageIdTests(unittest.TestCase):
    def test_ids_are_contiguous_unique_and_in_file_order(self):
        """E0001 ثم E0002 ...: المعرّفات في MESSAGES ثم RETIRED بترتيبها، بلا فجوة ولا تكرار؛ فتغيير معرّف يكسر التسلسل."""
        ids = sorted(ident for ident, _p, _t in message_ids.MESSAGES + message_ids.RETIRED)
        self.assertEqual(ids, [f"E{n:04d}" for n in range(1, len(ids) + 1)])
        self.assertEqual([i for i, _p, _t in message_ids.MESSAGES],
                         sorted(i for i, _p, _t in message_ids.MESSAGES), "MESSAGES بترتيب معرّفاتها")
        for ident, phase, text in message_ids.MESSAGES + message_ids.RETIRED:
            self.assertRegex(ident, r"^E\d{4}$")
            self.assertIn(phase, PHASES, ident)
            self.assertTrue(text.strip(), ident)

    def test_no_message_is_registered_twice(self):
        keys = [(phase, text) for _i, phase, text in message_ids.MESSAGES]
        self.assertEqual(len(keys), len(set(keys)))

    def test_every_message_in_the_sources_has_an_id_and_every_id_a_message(self):
        scanned = {(e["phase"], e["message"]) for e in scanner().scanned_messages()}
        registered = {(phase, text) for _i, phase, text in message_ids.MESSAGES}
        missing, orphaned = sorted(scanned - registered), sorted(registered - scanned)
        self.assertEqual(missing, [], "رسائل بلا معرّف: أضفها في آخر MESSAGES بالمعرّف التالي، أو عدّل نص سطرها إن تغيّر")
        self.assertEqual(orphaned, [], "معرّفات بلا رسالة: عدّل نص سطرها إن تغيّر، أو انقله إلى RETIRED إن حُذفت")

    def test_diagnostics_carry_their_id(self):
        warning = CompilerError("this expression does no work as a statement of its own", 1, 1, "x + 1\n",
                                kind=PHASE_SEMANTIC, severity=SEVERITY_WARNING)
        self.assertTrue(warning.id and warning.to_dict()["id"] == warning.id)
        self.assertIn(f"[semantic warning {warning.id}]", str(warning))
        self.assertIsNone(CompilerError("a text never registered", 1, 1).to_dict()["id"])

    def test_reference_outputs_print_an_id_for_every_diagnostic(self):
        """كل وسم خطأ أو تحذير في مخرجات tests/programs فيه معرّف، إلا خطا_قاتل برسالة يكتبها البرنامج نفسه."""
        without = []
        user_fatal = 0
        for path, out in scanner().reference_outputs():
            for label in LABEL.findall(out):
                if not re.search(r" E\d{4}\]$", label):
                    if label == "[runtime error]":
                        user_fatal += 1
                        continue
                    without.append((path, label))
        self.assertEqual(without, [])
        self.assertLess(user_fatal, 30, "خطأ تشغيل بلا معرّف كثير: رسالة مجمّع فاتها السجل؟")


if __name__ == "__main__":
    unittest.main()
