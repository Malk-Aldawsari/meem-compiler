# my_compiler/scripts/write_notice.py
"""
يكتب NOTICE ومجلد licenses/ داخل الحزمة المضمَّنة: كل مكوّن مضمَّن باسمه وإصداره ورخصته، ونص الرخصة
منسوخاً من المصدر المثبَّت نفسه (لا نص مكتوب باليد).

    write_notice.py <مجلد الحزمة> <جذر المستودع>

يُشغَّل بمفسّر بيئة البناء (الذي فيه llvmlite و PyInstaller): المكوّنات تُسأل عنها تلك البيئة.
المكتبات المشتركة التي جمعها PyInstaller من النظام تُسرد كلها؛ على دبيان وما يشبهها تُنسخ رخصة الحزمة
التي جاءت منها كل مكتبة (‎/usr/share/doc/<حزمة>/copyright)، وعلى غيرها تُسرد بلا نص ويُذكر ذلك.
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


def system_package(path):
    """الحزمة التي جاء منها ملف نظام (dpkg)، أو None."""
    try:
        out = subprocess.run(["dpkg", "-S", os.path.realpath(path)], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0 or ":" not in out.stdout:
        return None
    return out.stdout.split(":")[0].strip()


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


def main():
    bundle, repo = sys.argv[1], sys.argv[2]
    licenses = os.path.join(bundle, "licenses")
    os.makedirs(licenses, exist_ok=True)

    python_file = python_license(licenses)
    llvmlite_version, llvmlite_files = distribution_licenses("llvmlite", licenses)
    pyinstaller_version, pyinstaller_files = distribution_licenses("pyinstaller", licenses)
    own_license = next((p for p in (os.path.join(repo, "LICENSE"), os.path.join(repo, "LICENSE.txt"))
                        if os.path.isfile(p)), None)
    own_file = copy_text(own_license, os.path.join(licenses, "meem-LICENSE.txt")) if own_license else None
    libraries = shared_libraries(bundle, licenses)

    def files(names):
        return "، ".join(f"licenses/{n}" for n in names) if names else "لم يُعثر على نص الرخصة آلياً"

    lines = [
        "meem — مجمّع لغة ميم (حزمة مضمَّنة قائمة بذاتها)",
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
    lines += [
        "",
        "مكتبة C للنظام (glibc وما معها) غير مضمَّنة: تُستعمل نسخة النظام الذي تعمل عليه الحزمة.",
        "",
        "المجمّع نفسه (ملفات my_compiler والمكتبة القياسية stdlib): "
        + (f"licenses/{own_file}" if own_file else "لم تُحدَّد له رخصة في المستودع بعد."),
        "",
    ]
    with open(os.path.join(bundle, "NOTICE"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


if __name__ == "__main__":
    main()
