# Third-party components

Meem itself (the compiler, its tools and standard library, the language, its
documentation and examples) is licensed under the Apache License 2.0; see
[LICENSE](LICENSE) and [NOTICE](NOTICE). The Meem name and logo are trademarks
and are not covered by that license; see [TRADEMARKS.md](TRADEMARKS.md).

This file lists what ships **inside a Meem release archive**
(`meem-<version>-linux-x86_64.tar.xz`). The authoritative record for a given
archive is the `NOTICE` file and the `licenses/` directory **inside that
archive**: `scripts/write_notice.py` writes them from the packages the archive
was actually built from, and `scripts/test-bundle.py` (check 5b) fails if an
embedded library has no line there. The Arabic inventory with versions and
sources is [docs/third-party.md](docs/third-party.md).

## What runs the compiler

| Component | License | License text in the archive |
|---|---|---|
| Python (interpreter and standard library) | PSF-2.0 | `licenses/Python-LICENSE.txt` |
| llvmlite | BSD-2-Clause | `licenses/llvmlite-LICENSE` |
| LLVM (inside llvmlite's shared library) | Apache-2.0 with LLVM exceptions | `licenses/llvmlite-LICENSE.thirdparty` |
| PyInstaller (bootloader and runtime) | GPL-2.0-or-later with the distribution exception; runtime files Apache-2.0 | `licenses/pyinstaller-COPYING.txt` |

## Shared libraries collected from the build system (Ubuntu 22.04)

| File | Package | License | License text |
|---|---|---|---|
| `libexpat.so.1` | libexpat1 | MIT | `licenses/libexpat1-copyright.txt` |
| `libffi.so.8` | libffi8 | MIT (libffi license) | `licenses/libffi8-copyright.txt` |
| `libz.so.1` | zlib1g | Zlib | `licenses/zlib1g-copyright.txt` |
| `libstdc++.so.6` | libstdc++6 (GCC) | GPL-3.0-or-later with the GCC Runtime Library Exception | `licenses/libstdc++6-copyright.txt` |
| `libgcc_s.so.1` | libgcc-s1 (GCC) | the same | `licenses/libgcc-s1-copyright.txt` |
| `libatomic.so.1` | libatomic1 (GCC) | the same | `licenses/libatomic1-copyright.txt` |

The system C library (glibc) is **not** bundled: the archive uses the one on the
machine that runs it (2.35 or newer).

## The link toolchain for `meem build`

| Component | License | License text |
|---|---|---|
| mold (the linker) | MIT | `licenses/toolchain-mold-LICENSE` |
| mold's own third-party code (mimalloc, rust-demangle, oneTBB, xxhash, zlib, zstd) | MIT, MIT, Apache-2.0, BSD-2-Clause, Zlib, BSD | `licenses/toolchain-mold-LICENSE.third-party` |
| musl (the static C library linked into built programs) | MIT | `licenses/toolchain-musl-COPYRIGHT` |
| libatomic (needed by mold) | GPL-3.0-or-later with the GCC Runtime Library Exception | `licenses/toolchain-libatomic1-copyright.txt` |

## What goes into a program built by `meem build`

A statically linked executable contains, of third-party code, **parts of musl**
only. musl is MIT: keeping its copyright notice with the distributed executable
is enough; the text is `licenses/toolchain-musl-COPYRIGHT`. Nothing from
Python, llvmlite, LLVM or mold ends up in the built program. A dynamic build
(`--dynamic`) links against the system C library instead of musl.

## Not in the archive

- Build-only tools: patchelf, binutils, git and curl in the build container.
- The Cairo font (SIL Open Font License 1.1): it is in the Meem editor and on
  the website, not in the compiler archive.
