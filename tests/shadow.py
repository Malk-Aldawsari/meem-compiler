# my_compiler/tests/shadow.py
"""
وضع الظل في الاختبارات: كل تشغيل للمجمّع يُعطى ملفاً يكتب فيه مولّد الكود كل تعبير اختلف نوعه
عنده عن النوع الذي علّقه المحلل الدلالي (أو لم يعلّق عليه المحلل نوعاً أصلاً). الملف الخالي من
الاختلافات شرط نجاح الاختبار. هذا يثبت أن أنواع المحلل تكفي المولّد قبل أن يعتمد عليها وحدها.
"""

import json
import os
import tempfile
from contextlib import contextmanager

from ..codegen import SHADOW_REPORT_ENV as ENV

KIND_LABELS = {
    "mismatch": "نوع مختلف",
    "var_mismatch": "نوع متغير مختلف",
    "unannotated": "تعبير بلا نوع من المحلل",
    "no_instance": "دالة بلا نسخة محلَّلة",
}


class Report:
    def __init__(self, path):
        self.path = path

    def lines(self):
        if not os.path.exists(self.path):
            return []
        with open(self.path, "r", encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]

    def findings(self):
        return [d for d in self.lines() if "kind" in d]

    def checked(self):
        return sum(d.get("checked", 0) for d in self.lines())


@contextmanager
def report_file():
    with tempfile.TemporaryDirectory() as tmp:
        yield Report(os.path.join(tmp, "shadow.jsonl"))


def describe(findings):
    lines = ["وضع الظل: المحلل الدلالي ومولّد الكود اختلفا في:"]
    for d in findings[:10]:
        lines.append(f"  [{KIND_LABELS.get(d['kind'], d['kind'])}] سطر {d['line']}:{d['column']} ({d['node']}) {d['detail']}")
    if len(findings) > 10:
        lines.append(f"  ... و{len(findings) - 10} أخرى")
    return "\n".join(lines)
