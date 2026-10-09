#!/usr/bin/env python3
"""
تثبيت المجمّع أمراً باسم meem، بلا أدوات بناء ولا اعتماد على صدفة بعينها (الدعم الرسمي لينكس وحده؛ ماك وويندوز غير مُختبَرَين):

    python install.py                      # ينسخ المجمّع ويضع الأمر في مجلد أوامر المستخدم
    python install.py --prefix مجلد --bin مجلد_الأوامر
    python install.py --uninstall

ما يفعله:
  1. يتحقق أن مفسّر بايثون الذي يشغّله يجد llvmlite (المجمّع يحتاجها).
  2. ينسخ ملفات المجمّع إلى  <prefix>/my_compiler  (ومعها المكتبة القياسية stdlib/).
  3. يكتب مشغّلاً صغيراً باسم meem (وعلى ويندوز meem.cmd) في مجلد الأوامر، يستدعي المفسّر نفسه.
لا روابط رمزية، ولا تعديل لـ PATH: إن لم يكن مجلد الأوامر في PATH يطبع السطر الذي تضيفه.

البديل لمن يفضّل أدوات بايثون:  pip install .   أو   pipx install .   (انظر pyproject.toml).
"""

import os
import shutil
import stat
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PACKAGE = "my_compiler"
SKIP_DIRS = {"__pycache__", ".git", "tests"}
SKIP_FILES = {"install.py"}


def default_prefix():
    if os.name == "nt":
        return os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "meem")
    return os.path.join(os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share")), "meem")


def default_bin():
    if os.name == "nt":
        return os.path.join(default_prefix(), "bin")
    return os.path.expanduser("~/.local/bin")


def option(name, fallback):
    if name in sys.argv:
        index = sys.argv.index(name)
        if index + 1 < len(sys.argv):
            return sys.argv[index + 1]
        sys.exit(f"الخيار {name} يتطلب قيمة")
    return fallback


def launcher_paths(bin_dir):
    script = os.path.join(bin_dir, "meem")
    return [script, script + ".cmd"] if os.name == "nt" else [script]


def main():
    prefix = os.path.abspath(option("--prefix", default_prefix()))
    bin_dir = os.path.abspath(option("--bin", default_bin()))
    target = os.path.join(prefix, PACKAGE)

    if "--uninstall" in sys.argv:
        shutil.rmtree(target, ignore_errors=True)
        for path in launcher_paths(bin_dir):
            if os.path.exists(path):
                os.remove(path)
        print(f"أُزيل meem من {prefix} و {bin_dir}")
        return

    try:
        import llvmlite
    except ImportError:
        sys.exit(
            f"المفسّر {sys.executable} لا يجد llvmlite، والمجمّع يحتاجها.\n"
            f"ثبّتها ثم أعد التشغيل:   {sys.executable} -m pip install llvmlite"
        )

    if os.path.isdir(target):
        shutil.rmtree(target)
    shutil.copytree(
        HERE, target,
        ignore=lambda folder, names: [n for n in names if n in SKIP_DIRS or n in SKIP_FILES or n.endswith(".pyc")],
    )

    os.makedirs(bin_dir, exist_ok=True)
    script = os.path.join(bin_dir, "meem")
    with open(script, "w", encoding="utf-8", newline="\n") as f:
        f.write(
            f"#!{sys.executable}\n"
            "# مشغّل مجمّع ميم (كتبه install.py). المكتبة القياسية بجوار المجمّع المنسوخ.\n"
            "import sys\n"
            f"sys.path.insert(0, {prefix!r})\n"
            "from my_compiler.main import run\n"
            "run()\n"
        )
    os.chmod(script, os.stat(script).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    if os.name == "nt":
        with open(script + ".cmd", "w", encoding="utf-8", newline="\r\n") as f:
            f.write(f'@echo off\n"{sys.executable}" "{script}" %*\n')

    print(f"ثُبّت meem (llvmlite {llvmlite.__version__}، بايثون {sys.version.split()[0]})")
    print(f"  المجمّع:  {target}")
    print(f"  الأمر:    {script}" + (".cmd" if os.name == "nt" else ""))
    on_path = any(os.path.abspath(p) == bin_dir for p in os.environ.get("PATH", "").split(os.pathsep) if p)
    if not on_path:
        if os.name == "nt":
            print(f'  المجلد ليس في PATH. أضفه:   setx PATH "%PATH%;{bin_dir}"')
        else:
            print(f'  المجلد ليس في PATH. أضف إلى ملف إعداد صدفتك:   export PATH="{bin_dir}:$PATH"')
    print("  جرّب:  meem --version")


if __name__ == "__main__":
    main()
