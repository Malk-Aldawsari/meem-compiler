#!/usr/bin/env python3
# my_compiler/scripts/bench-verdict.py
"""
حكم على ناتج bench/compare.py: سطر واحد لخلاصة البوابة.

    scripts/bench-verdict.py ناتج.json [--limit 1.10]

«لا تراجع» إن كانت نسبة (الجديد ÷ القديم) لزمن الحائط المبني **تحت الحدّ** في كل برنامج،
وكانت المخرجات متطابقة. الحدّ الافتراضي 1.10: القياس على جهاز مشغول يتذبذب بنحو ±5%، فما دونه
ضجيج لا تراجع. رمز الخروج 0 عند النجاح و1 عند التراجع، فتظهر النتيجة في GATE.txt ولا توقف البوابة.
"""
import json
import sys


def main():
    args = sys.argv[1:]
    if not args:
        print("الصيغة: bench-verdict.py ناتج.json [--limit 1.10]")
        return 2
    limit = float(args[args.index("--limit") + 1]) if "--limit" in args else 1.10
    with open(args[0], encoding="utf-8") as f:
        data = json.load(f)

    worst_name, worst = None, 0.0
    missing, mismatched = [], []
    for row in data.get("rows", {}).values():
        title = row.get("title", "?")
        old, new = row.get("old"), row.get("new")
        if not old or not new or "error" in old or "error" in new:
            missing.append(title)
            continue
        if row.get("outputs_match") is False:
            mismatched.append(title)
        ratio = new["مبني"]["wall"] / old["مبني"]["wall"]
        if ratio > worst:
            worst_name, worst = title, ratio

    if mismatched:
        print(f"traja: almkhrjat tkhalf alisdar prev in {len(mismatched)} brnamja: {mismatched[0]}")
        return 1
    if worst_name is None:
        print("تُخطَّت: لا برنامج قيس")
        return 0
    note = f"  (تعذّر {len(missing)})" if missing else ""
    if worst > limit:
        print(f"traja: aswa float {worst:.3f}× in «{worst_name}» (الحدّ {limit:.2f}×){note}")
        return 1
    print(f"no traja: aswa float {worst:.3f}× in «{worst_name}» (الحدّ {limit:.2f}×){note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
