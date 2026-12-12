# my_compiler/scripts/write_notice.py
"""
يكتب NOTICE ومجلد licenses/ داخل الحزمة المضمَّنة: كل مكوّن مضمَّن باسمه وإصداره ورخصته، ونص الرخصة
منسوخاً من المصدر المثبَّت نفسه (لا نص مكتوب باليد).

    write_notice.py <مجلد الحزمة> <جذر المستودع>

يُشغَّل بمفسّر بيئة البناء (الذي فيه llvmlite و PyInstaller): المكوّنات تُسأل عنها تلك البيئة.
المكتبات المشتركة التي جمعها PyInstaller من النظام تُسرد كلها، ولكلٍّ منها نص رخصة الحزمة التي جاءت منها
(‎/usr/share/doc/<حزمة>/copyright على دبيان وما يشبهها). **مكتبة مضمَّنة بلا نص رخصة تُفشل البناء**: حزمة
ناقصة الرخص لا تُوزَّع. (كان السكربت يكتب «لم يُنسخ آلياً» ويمضي؛ فحين فشل dpkg مرة — انتهت مهلته والجهاز
مزدحم — خرجت حزمة بأربعة ملفات رخص بدل تسعة دون أن ينبّه أحداً.)
ALLOW_MISSING_LICENSES=1 يحوّل الفشل إلى تحذير (لمنصة لا يُعرف فيها مصدر المكتبات بعد).
ورخصة ميم نفسها (Apache-2.0 منذ 2026-12-12: الملفان LICENSE وLICENSE.en في جذر المستودع، ونصّهما واحد)
تُنسخ إلى جذر الحزمة كما هي؛ وغيابها يُفشل البناء دائماً.
"""
import glob
import importlib.metadata as metadata
import os
import shutil
import subprocess
import sys
import sysconfig


def copy_text(source, target):
    shutil.copyfile(source, target)
    os.chmod(target, 0o644)
    return os.path.basename(target)


def python_license(licenses):
    version = "%d.%d" % sys.version_info[:2]
    candidates = [
        os.path.join(sysconfig.get_path("stdlib"), "LICENSE.txt"),
        os.path.join(sys.base_prefix, "LICENSE.txt"),
        os.path.join(sys.base_prefix, "LICENSE"),
        f"/usr/share/doc/python{version}/copyright",
    ]
    for path in candidates:
        if os.path.isfile(path):
            return copy_text(path, os.path.join(licenses, "Python-LICENSE.txt"))
    return None


def distribution_licenses(name, licenses):
    """نصوص رخص حزمة بايثون مثبَّتة (ملفات الرخص المسجَّلة في بياناتها)."""
    copied = []
    dist = metadata.distribution(name)
    for entry in dist.files or []:
        text = str(entry)
        base = os.path.basename(text)
        if ".dist-info" in text and base.upper().startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE")):
            copied.append(copy_text(str(dist.locate_file(entry)), os.path.join(licenses, f"{name}-{base}")))
    return dist.version, copied


# الحزمة التي تأتي منها كل مكتبة معروفة، حين لا يجيب dpkg (غير موجود، أو انتهت مهلته)
KNOWN_PACKAGES = {
    "libexpat.so": "libexpat1", "libffi.so": "libffi8", "libgcc_s.so": "libgcc-s1",
    "libstdc++.so": "libstdc++6", "libz.so": "zlib1g", "libmpdec.so": "libmpdec4",
    "liblzma.so": "liblzma5", "libbz2.so": "libbz2-1.0", "libuuid.so": "libuuid1",
}


def system_package(path):
    """الحزمة التي جاء منها ملف نظام: dpkg (بمحاولتين ومهلة طويلة)، ثم جدول المكتبات المعروفة، أو None."""
    for _attempt in range(2):
        try:
            out = subprocess.run(["dpkg", "-S", os.path.realpath(path)], capture_output=True, text=True, timeout=180)
        except subprocess.TimeoutExpired:
            continue
        except OSError:
            break
        if out.returncode == 0 and ":" in out.stdout:
            return out.stdout.split(":")[0].strip()
        break
    name = os.path.basename(path)
    for prefix, package in KNOWN_PACKAGES.items():
        if name.startswith(prefix) and os.path.isfile(f"/usr/share/doc/{package}/copyright"):
            return package
    return None


def shared_libraries(bundle, licenses):
    """
    المكتبات المشتركة المضمَّنة من النظام (غير مكتبة بايثون وامتداداتها ومكتبة llvmlite): لكلٍّ منها
    الحزمة التي جاءت منها ونص رخصتها إن وُجد.
    """
    rows = []
    internal = os.path.join(bundle, "_internal")
    for path in sorted(glob.glob(os.path.join(internal, "*.so*")) + glob.glob(os.path.join(internal, "*.dylib"))
                       + glob.glob(os.path.join(internal, "*.dll"))):
        name = os.path.basename(path)
        if name.startswith(("libpython", "python3")):
            continue
        package = None
        for folder in ("/lib/x86_64-linux-gnu", "/usr/lib/x86_64-linux-gnu", "/lib64", "/usr/lib64", "/usr/lib"):
            original = os.path.join(folder, name)
            if os.path.exists(original):
                package = system_package(original)
                break
        license_file = None
        if package:
            copyright_file = f"/usr/share/doc/{package.split(':')[0]}/copyright"
            if os.path.isfile(copyright_file):
                license_file = copy_text(copyright_file, os.path.join(licenses, f"{package.split(':')[0]}-copyright.txt"))
        rows.append((name, package, license_file))
    return rows


# سلسلة أدوات الربط المضمَّنة (meem build): (العنوان، الرخصة، ملفات رخصتها في toolchain/licenses، ما يدل على وجودها)
TOOLCHAIN_PARTS = (
    ("mold (الرابط)", "MIT", ("mold-LICENSE", "mold-LICENSE.third-party"), "mold/mold"),
    ("musl (مكتبة C الساكنة التي تُربط في الملفات المبنية)", "MIT", ("musl-COPYRIGHT",), "musl/libc.a"),
    ("libatomic (من GCC، يحتاجها mold)", "GPL-3.0-or-later مع استثناء مكتبات التشغيل لـ GCC",
     ("libatomic1-copyright.txt",), "mold/lib/libatomic.so.1"),
)


def toolchain_components(bundle, licenses):
    """مكوّنات سلسلة الربط المضمَّنة ورخصها: [(العنوان، الرخصة، ملفات الرخصة المنسوخة)]؛ فارغة إن لم تُضمَّن."""
    folder = os.path.join(bundle, "_internal", "my_compiler", "toolchain")
    found = []
    if not os.path.isdir(folder):
        return found
    versions = {}
    versions_file = os.path.join(folder, "VERSIONS")
    if os.path.isfile(versions_file):
        with open(versions_file, encoding="utf-8") as f:
            versions = {line.split()[0]: line.strip() for line in f if line.strip()}
    for title, license_name, files, marker in TOOLCHAIN_PARTS:
        if not os.path.exists(os.path.join(folder, marker)):
            continue
        copied = []
        for name in files:
            source = os.path.join(folder, "licenses", name)
            if os.path.isfile(source):
                copied.append(copy_text(source, os.path.join(licenses, f"toolchain-{name}")))
        version = versions.get(title.split()[0], "")
        found.append((title + (f" — {version}" if version else ""), license_name, copied))
    return found


# رخصة ميم (Apache-2.0) وما معها: من جذر المستودع إلى جذر الحزمة (0.19.2: العلامات التجارية
# وجرد الأطراف الأخرى معها). وNOTICE في الحزمة يكتبه هذا السكربت نفسه أدناه، فلا يُنسخ.
OWN_LICENSE_FILES = ("LICENSE", "LICENSE.en", "TRADEMARKS.md", "THIRD_PARTY.md")


def main():
    bundle, repo = sys.argv[1], sys.argv[2]
    licenses = os.path.join(bundle, "licenses")
    os.makedirs(licenses, exist_ok=True)

    python_file = python_license(licenses)
    llvmlite_version, llvmlite_files = distribution_licenses("llvmlite", licenses)
    pyinstaller_version, pyinstaller_files = distribution_licenses("pyinstaller", licenses)
    own_missing = [name for name in OWN_LICENSE_FILES if not os.path.isfile(os.path.join(repo, name))]
    if own_missing:
        sys.exit("خطأ: ملفات الرخصة غائبة من جذر المستودع: " + "، ".join(own_missing))
    for name in OWN_LICENSE_FILES:
        copy_text(os.path.join(repo, name), os.path.join(bundle, name))
    libraries = shared_libraries(bundle, licenses)
    toolchain = toolchain_components(bundle, licenses)

    def files(names):
        return "، ".join(f"licenses/{n}" for n in names) if names else "لم يُعثر على نص الرخصة آلياً"

    lines = [
        "meem — مجمّع لغة ميم (حزمة مضمَّنة قائمة بذاتها)",
        "",
        "ميم نفسها (المجمّع وأدواته ومكتبته القياسية) برخصة Apache License 2.0: الملف LICENSE بجوار هذا الملف",
        "(وLICENSE.en نسخته نفسها). حقوق النشر: Copyright 2026 Malk Aldawsari. والاسم والشعار علامتان تجاريتان",
        "لا تشملهما الرخصة (المادة 6 منها، وTRADEMARKS.md في المستودع). التواصل: meemlang@outlook.sa",
        "",
        "هذه الحزمة تضم المكوّنات التالية من أطراف أخرى. نصوص رخصها في مجلد licenses/ بجوار هذا الملف،",
        "منسوخة من المصادر التي بُنيت منها الحزمة.",
        "",
        f"1. Python {sys.version.split()[0]} (المفسّر ومكتبته القياسية)",
        "   الرخصة: Python Software Foundation License Version 2 (PSF-2.0)",
        f"   النص: {files([python_file] if python_file else [])}",
        "   Copyright (c) 2001 Python Software Foundation. All rights reserved.",
        "",
        f"2. llvmlite {llvmlite_version}",
        "   الرخصة: BSD 2-Clause",
        f"   النص: {files([n for n in llvmlite_files if 'thirdparty' not in n.lower()])}",
        "   Copyright (c) 2014-, Anaconda, Inc. All rights reserved.",
        "",
        "3. LLVM (مضمَّن داخل مكتبة llvmlite)",
        "   الرخصة: Apache License 2.0 with LLVM Exceptions",
        f"   النص: {files([n for n in llvmlite_files if 'thirdparty' in n.lower()])}",
        "",
        f"4. PyInstaller {pyinstaller_version} (محمِّل الإقلاع: المنفِّذ meem ومجلد _internal)",
        "   الرخصة: GPL-2.0-or-later مع استثناء يجيز توزيع البرامج المحزومة به بأي رخصة؛",
        "   ملفات وقت التشغيل المضمَّنة منه برخصة Apache-2.0",
        f"   النص: {files(pyinstaller_files)}",
        "",
        "5. مكتبات مشتركة جُمعت من نظام البناء:",
    ]
    if not libraries:
        lines.append("   (لا شيء)")
    for name, package, license_file in libraries:
        origin = f"من الحزمة {package}" if package else "مصدرها لم يُحدَّد آلياً"
        text = f"licenses/{license_file}" if license_file else "نص الرخصة لم يُنسخ آلياً"
        lines.append(f"   - {name}: {origin}؛ {text}")
    if toolchain:
        lines += ["", "6. سلسلة أدوات الربط لـ meem build (في _internal/my_compiler/toolchain):"]
        for title, license_name, copied in toolchain:
            lines.append(f"   - {title}")
            lines.append(f"     الرخصة: {license_name}؛ النص: {files(copied)}")
        lines += [
            "   الملف التنفيذي الساكن الذي يبنيه meem build يحوي أجزاء من musl. رخصتها MIT: يكفي إبقاء",
            "   إشعار حقوقها عند توزيع الملف. نص الإشعار: licenses/toolchain-musl-COPYRIGHT",
        ]
    lines += [
        "",
        "مكتبة C للنظام (glibc وما معها) غير مضمَّنة: تُستعمل نسخة النظام الذي تعمل عليه الحزمة.",
        "",
        "رخصة ميم (Apache-2.0) لا تغيّر رخص هذه المكوّنات.",
        "",
    ]
    with open(os.path.join(bundle, "NOTICE"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    missing = [name for name, _package, license_file in libraries if not license_file]
    missing += [title for title, _license, copied in toolchain if not copied]
    for title, found in (("Python", python_file), ("llvmlite", [n for n in llvmlite_files if "thirdparty" not in n.lower()]),
                         ("LLVM", [n for n in llvmlite_files if "thirdparty" in n.lower()]),
                         ("PyInstaller", pyinstaller_files)):
        if not found:
            missing.append(title)
    if missing:
        message = "مكوّنات مضمَّنة بلا نص رخصة: " + "، ".join(missing)
        if os.environ.get("ALLOW_MISSING_LICENSES") == "1":
            print("تحذير: " + message, file=sys.stderr)
        else:
            sys.exit("خطأ: " + message + "\n(الحزمة لا تُوزَّع ناقصة الرخص؛ ALLOW_MISSING_LICENSES=1 لتجاوزه عمداً)")


if __name__ == "__main__":
    main()
