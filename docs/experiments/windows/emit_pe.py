# docs/experiments/windows/emit_pe.py
"""
التجربة (أ): IR ميم (مخرج `meem build --emit-obj --emit-ir`) يُعاد استهدافه لويندوز ويُولَّد منه ملف كائني بـ llvmlite.
لا يمسّ المجمّع: يقرأ ملف IR، ويبدّل سطر الهدف، ويكتب ملفاً كائنياً لكل هدف، ويطبع ما حدث حرفياً.

    .env/bin/python emit_pe.py hello.ll <مجلد الخرج>
"""
import struct
import sys
import os

import llvmlite
import llvmlite.binding as llvm

TARGETS = ["x86_64-pc-windows-msvc", "x86_64-pc-windows-gnu", "x86_64-unknown-linux-gnu"]


def coff_info(data):
    """(الآلة، عدد الأقسام، أسماء الأقسام) من ترويسة COFF، أو None إن لم يكن COFF."""
    if len(data) < 20:
        return None
    machine, sections = struct.unpack_from("<HH", data, 0)
    if machine != 0x8664:
        return None
    opt = struct.unpack_from("<H", data, 16)[0]
    names = []
    for i in range(sections):
        raw = data[20 + opt + 40 * i: 20 + opt + 40 * i + 8]
        names.append(raw.rstrip(b"\0").decode("latin-1"))
    return machine, sections, names


def main():
    src, out = sys.argv[1], sys.argv[2]
    text = open(src, encoding="utf-8").read()
    llvm.initialize_all_targets()
    llvm.initialize_all_asmprinters()
    print(f"llvmlite {llvmlite.__version__}، LLVM {'.'.join(map(str, llvm.llvm_version_info))}")
    for triple in TARGETS:
        print(f"\n== {triple}")
        retargeted = text.replace('target triple = "x86_64-unknown-linux-gnu"', f'target triple = "{triple}"', 1)
        try:
            target = llvm.Target.from_triple(triple)
            tm = target.create_target_machine(opt=2, reloc="pic" if "linux" in triple else "default", codemodel="small")
            mod = llvm.parse_assembly(retargeted)
            mod.triple = triple
            mod.data_layout = str(tm.target_data)
            mod.verify()
            print(f"  data layout: {mod.data_layout}")
            obj = tm.emit_object(mod)
        except Exception as e:                        # noqa: BLE001
            print(f"  فشل: {type(e).__name__}: {e}")
            continue
        name = os.path.join(out, f"{os.path.splitext(os.path.basename(src))[0]}-{triple}.o")
        open(name, "wb").write(obj)
        info = coff_info(obj)
        kind = "ELF" if obj[:4] == b"\x7fELF" else ("COFF x86-64" if info else "غير معروف")
        print(f"  الملف: {os.path.basename(name)}، {len(obj)} بايت، الصيغة: {kind}")
        if info:
            print(f"  الأقسام ({info[1]}): {' '.join(info[2])}")
        asm = tm.emit_assembly(mod)
        for marker in (".note.GNU-stack", "__chkstk", "___chkstk_ms", ".drectve", "@PLT", "@GOTPCREL", "__imp_"):
            if marker in asm:
                print(f"  في التجميع: {marker}")


if __name__ == "__main__":
    main()
