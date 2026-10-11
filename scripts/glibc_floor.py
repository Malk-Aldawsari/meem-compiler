#!/usr/bin/env python3
# my_compiler/scripts/glibc_floor.py
"""
أدنى إصدار من glibc تعمل عليه الحزمة: أعلى إصدار رمز GLIBC_x.y يطلبه أي ملف ELF فيها (المنفِّذ، مكتبة بايثون،
LLVM، الرابط mold ...). يُقرأ من جداول الإصدارات في الملفات نفسها، بلا أدوات خارجية.

    python scripts/glibc_floor.py <مجلد الحزمة> [--list]      يطبع الإصدار (مثل 2.34)؛ --list: والملف الذي يطلب كل إصدار
"""
import os
import re
import sys

VERSION = re.compile(rb"GLIBC_(\d+)\.(\d+)(?:\.\d+)?\x00")


def elf_floor(path):
    """أعلى إصدار glibc يطلبه ملف ELF، أو None (ليس ELF، أو ساكن لا يطلب شيئاً)."""
    try:
        with open(path, "rb") as f:
            if f.read(4) != b"\x7fELF":
                return None
            data = f.read()
    except OSError:
        return None
    found = [(int(major), int(minor)) for major, minor in VERSION.findall(data)]
    return max(found) if found else None


def bundle_floor(folder):
    """(أعلى إصدار، {الإصدار: أول ملف يطلبه}) لكل ملفات ELF تحت folder."""
    by_version = {}
    for root, _, files in os.walk(folder):
        for name in sorted(files):
            path = os.path.join(root, name)
            if os.path.islink(path):
                continue
            floor = elf_floor(path)
            if floor:
                by_version.setdefault(floor, os.path.relpath(path, folder))
    return (max(by_version) if by_version else None), by_version


if __name__ == "__main__":
    top, by_version = bundle_floor(sys.argv[1])
    if top is None:
        sys.exit(1)
    print(f"{top[0]}.{top[1]}")
    if "--list" in sys.argv[2:]:
        for version in sorted(by_version, reverse=True):
            print(f"  {version[0]}.{version[1]}  {by_version[version]}", file=sys.stderr)
