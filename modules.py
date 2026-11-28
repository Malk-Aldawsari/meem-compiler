# my_compiler/modules.py
"""
تحميل البرنامج متعدد الملفات: حلّ جمل «استورد»، ترتيب الوحدات، وحلّ أسماء الدوال والهياكل بينها.

الصيغة (انظر docs/stdlib-design.md، بند الوحدات):
    استورد مكتبه             # وحدة قياسية، أو ملف library.me بجوار الملف الحالي، أو في مكتبات/ أو MEEM_PATH
    استورد "ادوات/نصوص"      # مسار نسبي لمجلد الملف الحالي
    استورد مكتبه باسم م      # الاسم المؤهَّل: م.دالة

ما يفعله هذا الملف قبل التحليل الدلالي:
  * يحمّل كل ملف مرة واحدة ويرتب الوحدات بحيث يسبق المستورَد مستورِده (الاستيراد الدائري خطأ).
  * يعطي كل دالة وهيكل في وحدة مستوردة اسماً داخلياً مؤهَّلاً (وحدة.اسم)؛ أسماء الملف الرئيسي تبقى كما هي.
    النقطة لا تدخل في اسم يكتبه المستخدم، فلا تتصادم الأسماء الداخلية مع أسمائه.
  * يحلّ كل اسم دالة أو هيكل أو نوع في كل ملف بقاعدة ملفه: تعريفاته، ثم ما استورده، ثم المدمجات.
    فلا يغيّر ملف مستورِد سلوك مكتبة من الداخل، والاسم المعرَّف في ملفين مستورَدين خطأ عند استعماله
    غير مؤهَّل فقط.
المتغيرات والثوابت لا تُعاد تسميتها: لكل وحدة نطاقها الأعلى في المحلل الدلالي والمولّد.
"""

import os
import sys

from .ast_nodes import (
    ASTNode, TypeExpr, VarNode, GetFieldNode, FuncCallNode, FuncDefNode, StructDefNode, StructFieldNode,
    AssignNode, ConstAssignNode, ImportNode, SetFieldNode, ExternFuncNode, EnumDefNode, ErrorSetNode, CallExprNode,
    NoDefaultNode, TypeArgNode,
)
from .builtin_funcs import BUILTINS
from .diagnostics import (
    CompilerError, CompilationFailed, PHASE_SEMANTIC, SEVERITY_WARNING, did_you_mean, NAME_DISPLAY,
    related_position,
)
from .lang_types import ARABIC_TYPES, STRUCT_DISPLAY, TYPE_ALIASES, REMOVED_TYPE_NAMES
from .parser import parse_code

EXTENSION = ".me"               # 0.18.1: كان ".meem"، و".م" حتى 0.17 (".m" مأخوذ لـObjective-C وMATLAB)
OLD_EXTENSIONS = (".meem", ".م")   # امتدادات الإصدارات السابقة: رسالتها تذكر الامتداد الجديد
PROJECT_LIB_DIR = "libraries"
PATH_ENV = "MEEM_PATH"
STDLIB_ENV = "MEEM_STDLIB"          # للاختبارات: مجلد يحل محل المكتبة القياسية المرفقة
SEPARATOR = "."


def resource_dir():
    """
    مجلد ملفات المجمّع المرفقة (المكتبة القياسية): دائماً نسبةً لمكان المجمّع نفسه، لا مسار مكتوب.
    في الحزمة المضمَّنة (PyInstaller) هو مجلد الحزمة الداخلي بجوار المنفِّذ؛ وفي غيرها مجلد هذا الملف.
    """
    bundle = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and bundle:
        return os.path.join(bundle, "my_compiler")
    return os.path.dirname(os.path.abspath(__file__))


def stdlib_dir():
    return os.environ.get(STDLIB_ENV) or os.path.join(resource_dir(), "stdlib")


def stdlib_names():
    folder = stdlib_dir()
    if not os.path.isdir(folder):
        return []
    return sorted(name[:-len(EXTENSION)] for name in os.listdir(folder) if name.endswith(EXTENSION))


class Module:
    """ملف مصدر واحد في البرنامج."""

    def __init__(self, key, path, code, is_main=False, is_std=False):
        self.key = key                  # المسار الحقيقي: هوية الوحدة
        self.path = path
        self.code = code
        self.is_main = is_main
        self.is_std = is_std
        self.name = os.path.basename(path)[:-len(EXTENSION)] if path.endswith(EXTENSION) else os.path.basename(path)
        self.uid = self.name            # بادئة الأسماء الداخلية (تُجعل فريدة إن تكرر اسم الملف)
        self.display = os.path.basename(path)   # اسم الملف كما يظهر في الرسائل
        self.nodes = []                 # جمل المستوى الأعلى بلا جمل الاستيراد
        self.imports = []               # [(عقدة الاستيراد، الوحدة، الاسم المؤهَّل)]
        self.functions = {}             # اسم الدالة في المستوى الأعلى -> عقدتها
        self.structs = {}               # اسم الهيكل في المستوى الأعلى -> عقدته
        self.enums = {}                 # اسم التعداد -> عقدته (يُعامل معاملة الهيكل في الأسماء)
        self.constants = {}             # اسم الثابت في المستوى الأعلى -> عقدته
        self.variables = {}             # متغيرات المستوى الأعلى غير الثابتة (خاصة بالوحدة)
        self.private = set()            # ما سُبق بـ «خاص»
        self.local_defs = set()         # كل دالة وهيكل معرَّف في الملف، في أي مستوى

    def internal(self, name):
        """الاسم الداخلي لدالة أو هيكل من هذا الملف."""
        return name if self.is_main else f"{self.uid}{SEPARATOR}{name}"

    def exports(self, name):
        """هل الاسم دالة أو هيكل علني في المستوى الأعلى لهذه الوحدة؟"""
        return (name in self.functions or name in self.structs or name in self.enums) and name not in self.private

    def exports_enum(self, name):
        return name in self.enums and name not in self.private

    def exports_constant(self, name):
        return name in self.constants and name not in self.private

    def public_names(self):
        names = list(self.functions) + list(self.structs) + list(self.enums) + list(self.constants)
        return [n for n in names if n not in self.private]


class Program:
    """البرنامج كله: وحداته مرتبة بحيث يسبق المستورَد مستورِده، والملف الرئيسي آخرها."""

    def __init__(self, modules, main, warnings):
        self.modules = modules
        self.main = main
        self.warnings = warnings
        self.multi_file = len(modules) > 1
        self.by_key = {m.key: m for m in modules}

    def describe_imports(self):
        """للأدوات (--check --json): ما يستورده الملف الرئيسي مباشرة، وكل ملفات البرنامج."""
        direct = [{
            "target": node.target, "quoted": node.quoted, "alias": alias, "module": imported.name,
            "line": node.line, "column": node.column,
            "file": imported.display, "path": imported.path, "standard": imported.is_std,
        } for node, imported, alias in self.main.imports]
        files = [{"file": m.display, "path": m.path, "standard": m.is_std, "main": m.is_main}
                 for m in self.modules]
        return direct, files

    def all_nodes(self):
        return [node for module in self.modules for node in module.nodes]


def single_file_program(code, nodes, path="<source>"):
    """برنامج من ملف واحد حُلّل نحوياً من قبل (للأدوات والاختبارات التي لا تمر بالتحميل)."""
    module = Module(path, path, code, is_main=True)
    module.nodes = list(nodes)
    _collect_definitions(module)
    return Program([module], module, [])


class Loader:
    def __init__(self, main_path, main_code, overlays=None):
        self.main_path = os.path.abspath(main_path)
        self.main_dir = os.path.dirname(self.main_path)
        self.main_code = main_code
        # محتوى ملفات لم تُحفظ بعد (من المحرر): المسار الحقيقي -> النص. يُقرأ منها بدل القرص
        self.overlays = {os.path.realpath(path): text for path, text in (overlays or {}).items()}
        self.modules = {}               # المفتاح -> الوحدة
        self.order = []
        self.errors = []
        self.warnings = []
        self.loading = []               # سلسلة الوحدات الجاري تحميلها (لكشف الاستيراد الدائري)

    # ----------------------------------------------------------------- الأخطاء

    def shown(self, path):
        """المسار كما يظهر في الرسائل: نسبةً إلى مجلد الملف الرئيسي حيث أمكن."""
        try:
            relative = os.path.relpath(path, self.main_dir)
        except ValueError:
            return path
        return path if relative.startswith("..") else relative

    def error(self, message, module, node, hint=None, length=1, notes=None, column=None, related=None):
        return CompilerError(
            message, getattr(node, "line", 0), column or getattr(node, "column", 0), module.code,
            kind=PHASE_SEMANTIC, hint=hint, length=length, notes=notes, file=module.display,
            path=module.path, related=related,
        )

    def warn(self, message, module, node, hint=None, length=1, column=None, related=None):
        self.warnings.append(CompilerError(
            message, getattr(node, "line", 0), column or getattr(node, "column", 0), module.code,
            kind=PHASE_SEMANTIC, hint=hint, length=length, severity=SEVERITY_WARNING, file=module.display,
            path=module.path, related=related,
        ))

    def exists(self, path):
        return os.path.realpath(path) in self.overlays or os.path.isfile(path)

    @staticmethod
    def at(kind, module, node=None):
        """موضع مرتبط في ملف وحدة (لحقل related في التشخيص)."""
        return related_position(kind, getattr(node, "line", 0), getattr(node, "column", 0),
                                file=module.display, path=module.path)

    # ----------------------------------------------------------------- التحميل

    def load(self):
        main = self.load_module(self.main_path, self.main_code, is_main=True)
        modules = self.order
        if not self.errors:
            self.unique_uids(modules)
            self.register_struct_names(modules)
            for module in modules:
                Resolver(self, module).run()
        if len(self.modules) == 1:
            # برنامج من ملف واحد: رسائله بلا اسم ملف، كما كانت
            for item in self.errors + self.warnings:
                item.set_file(None)
        if self.errors:
            raise CompilationFailed(self.errors, self.warnings)
        return Program(modules, main, self.warnings)

    def load_module(self, path, code, is_main=False, is_std=False, imported_by=None):
        key = os.path.realpath(path)
        module = Module(key, path, code, is_main=is_main, is_std=is_std)
        module.display = os.path.basename(path) if is_main else self.shown(path)
        if is_std:
            # وحدة قياسية: تُذكر بعلامة ثابتة لا بمكان تثبيت المجمّع (المسار الكامل في path)
            module.display = f"<stdlib>/{os.path.basename(path)}"
        self.modules[key] = module
        self.loading.append(module)
        try:
            nodes = parse_code(code)
        except CompilationFailed as e:
            for item in e.errors:
                item.file = module.display
                item.path = module.path
            self.errors.extend(e.errors)
            nodes = []
        except CompilerError as e:
            e.attach_source(code)
            e.file = module.display
            e.path = module.path
            self.errors.append(e)
            nodes = []

        seen_statement = False
        aliases = {}
        for node in nodes:
            if not isinstance(node, ImportNode):
                seen_statement = True
                module.nodes.append(node)
                continue
            if seen_statement:
                self.errors.append(self.error(
                    "an 'import' statement after other statements", module, node,
                    hint="write every import statement at the top of the file, before any definition or statement.", length=len("import"),
                ))
                continue
            imported = self.resolve_import(module, node)
            if imported is None:
                continue
            alias = node.alias or imported.name
            if alias in aliases:
                self.errors.append(self.error(
                    f"the name '{alias}' is used for two modules imported in this file", module, node,
                    hint=f"give one of them another name:  import {node.shown_target()} as other_name",
                    length=len("import"),
                ))
                continue
            aliases[alias] = imported
            module.imports.append((node, imported, alias))

        _collect_definitions(module)
        if not is_main:
            self.check_library_statements(module, imported_by)
        self.loading.pop()
        self.order.append(module)
        return module

    def check_library_statements(self, module, imported_by):
        """ملف المكتبة: تعريفات (دوال، هياكل، تعدادات، أخطاء، ثوابت) وتهيئة متغيرات فقط."""
        for node in module.nodes:
            if isinstance(node, (FuncDefNode, StructDefNode, ConstAssignNode, AssignNode, ExternFuncNode, EnumDefNode,
                                 ErrorSetNode, NoDefaultNode)):
                continue
            notes = related = None
            if imported_by is not None:
                importer, import_node = imported_by
                notes = [f"imported from {importer.display}, line {import_node.line}"]
                related = [self.at("imported_from", importer, import_node)]
            self.errors.append(self.error(
                "this file is a program, not a library: it has an executable statement at the top level", module, node,
                hint="a library file holds definitions (functions, structs, constants) and variable initialization only; move this statement into a function, or run the file as a program of its own instead of importing it.",
                notes=notes, related=related,
            ))
            return

    # ------------------------------------------------------------ حلّ الاستيراد

    def resolve_import(self, module, node):
        located = self.locate(module, node)
        if located is None:
            return None
        path, is_std = located
        key = os.path.realpath(path)
        for position, loading in enumerate(self.loading):
            if loading.key == key:
                chain = [m.name for m in self.loading[position:]] + [loading.name]
                self.errors.append(self.error(
                    "a circular import: " + " ← ".join(chain), module, node,
                    hint="two modules do not each import the other; move what they share into a third module that both import.",
                    length=len("import"),
                ))
                return None
        if key in self.modules:
            return self.modules[key]
        try:
            if key in self.overlays:
                code = self.overlays[key]
            else:
                with open(path, "rb") as f:
                    code = f.read().decode("utf-8")
        except UnicodeDecodeError:
            self.errors.append(self.error(
                f"the imported file '{self.shown(path)}' is not UTF-8", module, node, length=len("import"),
            ))
            return None
        return self.load_module(path, code, is_std=is_std, imported_by=(module, node))

    def locate(self, module, node):
        """يرجع (مسار الملف، هل هو من المكتبة القياسية) أو None بعد تسجيل الخطأ."""
        here = os.path.dirname(module.path)
        if node.quoted:
            # الفاصل \ (مسارات ويندوز) يُقبل كالفاصل /
            target = node.target.replace("\\", "/")
            target = target if target.endswith(EXTENSION) else target + EXTENSION
            path = os.path.normpath(os.path.join(here, target))
            if self.exists(path):
                return path, False
            self.errors.append(self.error(
                f"the imported file does not exist: {self.shown(path)}", module, node,
                hint="the path between the quotes is relative to this file's directory.", length=len("import"),
            ))
            return None

        file_name = node.target + EXTENSION
        standard = os.path.join(stdlib_dir(), file_name)
        local = os.path.join(here, file_name)
        project = os.path.join(self.main_dir, PROJECT_LIB_DIR, file_name)
        extra = [os.path.join(folder, file_name)
                 for folder in os.environ.get(PATH_ENV, "").split(os.pathsep) if folder]

        if os.path.isfile(standard):
            # القياسية لها الأولوية دائماً: ملف بالاسم نفسه في مكتبات/ أو MEEM_PATH لا يوصل إليه أبداً
            for clash in [project] + extra:
                if self.exists(clash):
                    self.errors.append(self.error(
                        f"'{node.target}' is a standard module's name, and the project has a file with the same name: {self.shown(clash)}",
                        module, node,
                        hint="rename the file; a standard module's name always wins, so this name will not reach it.",
                        length=len("import"),
                        related=[related_position("conflicting_file", 0, 0, file=self.shown(clash), path=clash)],
                    ))
                    return None
            if self.exists(local) and os.path.realpath(local) != os.path.realpath(standard):
                self.warn(
                    f"'{node.target}' is a standard module's name; the standard one was imported, not the file {self.shown(local)}",
                    module, node,
                    hint=f"to import your file write:  import \"{node.target}\"", length=len("import"),
                    related=[related_position("conflicting_file", 0, 0, file=self.shown(local), path=local)],
                )
            return standard, True

        searched = [local, project] + extra
        for path in searched:
            if self.exists(path):
                return path, False
        available = stdlib_names() + [
            name[:-len(EXTENSION)] for name in os.listdir(here) if name.endswith(EXTENSION)
        ] if os.path.isdir(here) else stdlib_names()
        places = ", ".join(self.shown(p) for p in searched)
        self.errors.append(self.error(
            f"the module '{node.target}' does not exist", module, node,
            hint=did_you_mean(node.target, available, extra="check the file's name and that it sits beside this file."),
            notes=[f"it was looked for in: the standard library, {places}"], length=len("import"),
        ))
        return None

    # ---------------------------------------------------------- الأسماء الداخلية

    @staticmethod
    def unique_uids(modules):
        """ملفان باسم واحد في مجلدين: بادئة الأسماء الداخلية تُميَّز برقم."""
        used = {}
        for module in modules:
            if module.is_main:
                continue
            count = used.get(module.name, 0) + 1
            used[module.name] = count
            module.uid = module.name if count == 1 else f"{module.name}~{count}"

    @staticmethod
    def register_struct_names(modules):
        """اسم الهيكل كما يظهر للمستخدم: الاسم وحده، ومع الوحدة إن عُرّف الاسم في أكثر من ملف."""
        STRUCT_DISPLAY.clear()
        NAME_DISPLAY.clear()
        # الوحدة تُذكر باسم ملفها؛ فإن تكرر الاسم في مجلدين ذُكرت بمسارها (ادوات/شكل)
        stems = {}
        for module in modules:
            stems[module.name] = stems.get(module.name, 0) + 1
        label = {m.key: (m.name if stems[m.name] == 1 else m.display[:-len(EXTENSION)]) for m in modules}
        owners = {}
        for module in modules:
            for name in module.local_defs:
                owners.setdefault(name, []).append(module)
        for name, mods in owners.items():
            for module in mods:
                internal = module.internal(name)
                if internal == name:
                    continue                # تعريف في الملف الرئيسي: اسمه هو هو
                shown = name if len(mods) == 1 else f"{label[module.key]}{SEPARATOR}{name}"
                NAME_DISPLAY[internal] = shown
                if name in module.local_defs_structs:
                    STRUCT_DISPLAY[internal] = shown


def _walk_definitions(nodes, functions, structs):
    """كل دالة وهيكل معرَّف في الملف، في أي مستوى (داخل الدوال والكتل)."""
    stack = list(nodes)
    while stack:
        node = stack.pop()
        if isinstance(node, (FuncDefNode, ExternFuncNode)):
            functions.add(node.name)
        elif isinstance(node, StructDefNode):
            structs.add(node.struct_name)
        elif isinstance(node, EnumDefNode):
            structs.add(node.name)
        if isinstance(node, ASTNode):
            for value in vars(node).values():
                if isinstance(value, (ASTNode, list, tuple)):
                    stack.append(value)
        elif isinstance(node, (list, tuple)):
            stack.extend(item for item in node if isinstance(item, (ASTNode, list, tuple)))


def _collect_definitions(module):
    for node in module.nodes:
        private = getattr(node, "private", False)
        name = None
        if isinstance(node, (FuncDefNode, ExternFuncNode)):
            name = node.name
            module.functions[name] = node
        elif isinstance(node, StructDefNode):
            name = node.struct_name
            module.structs[name] = node
        elif isinstance(node, EnumDefNode):
            name = node.name
            module.enums[name] = node
        elif isinstance(node, ConstAssignNode):
            name = node.var_name
            module.constants[name] = node
        elif isinstance(node, AssignNode):
            module.variables.setdefault(node.var_name, node)
        if private and name is not None:
            module.private.add(name)
    functions, structs = set(), set()
    _walk_definitions(module.nodes, functions, structs)
    module.local_defs = functions | structs
    module.local_defs_structs = structs


class Resolver:
    """يحلّ أسماء الدوال والهياكل والأنواع والأسماء المؤهَّلة في ملف واحد ويكتب مكانها الأسماء الداخلية."""

    def __init__(self, loader, module):
        self.loader = loader
        self.module = module
        self.aliases = {alias: imported for _node, imported, alias in module.imports}

    def error(self, message, node, **kwargs):
        self.loader.errors.append(self.loader.error(message, self.module, node, **kwargs))

    @staticmethod
    def definition(module, name):
        """عقدة تعريف اسم في المستوى الأعلى لوحدة (لموضعه في related)، أو None."""
        return (module.functions.get(name) or module.structs.get(name) or module.enums.get(name)
                or module.constants.get(name))

    def run(self):
        module = self.module
        self.warn_shadowed_imports()
        module.nodes = [self.visit(node) for node in module.nodes]

    def warn_shadowed_imports(self):
        """تعريف في الملف الحالي يحجب اسماً مستورداً (كما تُحجب المدمجات): تحذير، والمؤهَّل يبقى يصل إليه."""
        module = self.module
        own = dict(module.functions)
        own.update(module.structs)
        own.update(module.constants)
        own.update(module.variables)
        for name, node in own.items():
            providers = [m for m, _a in self.distinct_imports() if m.exports(name) or m.exports_constant(name)]
            if name in module.variables and name not in module.functions and name not in module.structs \
                    and not any(m.exports_constant(name) for m in providers):
                # متغير باسم دالة مستوردة (جذر = 5 مع استورد رياضيات): لا يتعارضان، فالمتغير لا يُستدعى والمؤهَّل
                # رياضيات.جذر(...) يصل إلى الدالة (6.9 في docs/design-0.11.md)
                continue
            if providers:
                what = "the function" if name in module.functions else "the struct" if name in module.structs else "the name"
                source = providers[0]
                alias = next(a for _n, m, a in module.imports if m is source)
                self.loader.warn(
                    f"defining {what} '{name}' here shadows '{name}' imported from '{source.name}'", module, node,
                    hint=f"inside this file '{name}' is your definition; the imported one stays available under the qualified name {alias}.{name}",
                    related=[self.loader.at("shadowed", source, self.definition(source, name))],
                )

    # -------------------------------------------------------------- حلّ الأسماء

    def distinct_imports(self):
        """الوحدات المستوردة في هذا الملف، كل وحدة مرة (ولو استُوردت باسمين) مع أول اسم مؤهَّل لها."""
        seen = {}
        for _node, imported, alias in self.module.imports:
            seen.setdefault(imported.key, (imported, alias))
        return list(seen.values())

    def providers(self, name):
        return [(imported, alias) for imported, alias in self.distinct_imports() if imported.exports(name)]

    def callable_name(self, name, node, length=None):
        """الاسم الداخلي لدالة أو هيكل يُذكر غير مؤهَّل، أو الاسم نفسه إن لم يُعرَّف في ملف (مدمجة أو خطأ)."""
        builtin = BUILTINS.get(name)
        if builtin is not None and builtin.keyword:
            return name
        if name in self.module.local_defs:
            return self.module.internal(name)
        found = self.providers(name)
        if len(found) == 1:
            return found[0][0].internal(name)
        if len(found) > 1:
            qualified = " or ".join(f"{alias}.{name}" for _m, alias in found)
            files = " and ".join(f"'{m.display}'" for m, _a in found)
            self.error(
                f"the name '{name}' is defined in more than one imported file: {files}", node,
                hint=f"write the name qualified to say which you mean: {qualified}", length=length or len(name),
                related=[self.loader.at("candidate", m, self.definition(m, name)) for m, _a in found],
            )
        return name

    def ufcs_candidates(self, name):
        """
        الاستدعاء الموحَّد س.ف(...) = ف(س, ...) (0.12.0، design-numerics القسم 8.1): مرشحو ف بالترتيب. دالة الملف نفسه أو
        مدمجة تغلبان؛ وإلا دوال الوحدات المستوردة بالاسم القصير ([(الاسم المؤهَّل كما يُكتب، الاسم الداخلي)])، والمحلل
        يختار ما يقبل معامله الأول نوع س، والتعدد خطأ ترجمة (قرار المالك س7).
        """
        if name in self.module.local_defs:
            return [(name, self.module.internal(name))]
        if BUILTINS.get(name) is not None:
            return [(name, name)]
        found, seen = [], set()
        for alias, imported in self.aliases.items():
            if imported.exports(name) and imported.internal(name) not in seen:
                seen.add(imported.internal(name))
                found.append((f"{alias}.{name}", imported.internal(name)))
        return found

    def qualified(self, alias, member, node, want):
        """عضو وحدة مستوردة بالاسم المؤهَّل. want: "callable" أو "constant". يرجع الوحدة أو None بعد الخطأ."""
        imported = self.aliases[alias]
        ok = imported.exports(member) if want == "callable" else imported.exports_constant(member)
        if ok:
            return imported
        if member in imported.private:
            self.error(
                f"'{member}' is private to the module '{imported.name}' (defined there with 'private')", node, length=len(member),
            )
        elif member in imported.variables:
            self.error(
                f"'{member}' is a variable private to the module '{imported.name}'", node,
                hint="a module's non-constant variables are not imported; a module exposes its state through functions, or define it as 'const'.",
                length=len(member),
            )
        elif want == "constant" and imported.exports(member):
            self.error(
                f"'{alias}.{member}' is a function or a struct, not a constant", node,
                hint=f"to call it write {alias}.{member}(...) with the brackets.", length=len(member),
            )
        elif want == "callable" and imported.exports_constant(member):
            self.error(f"'{alias}.{member}' is a constant, not a function", node, length=len(member))
        else:
            self.error(
                f"the module '{imported.name}' does not hold '{member}'", node,
                hint=did_you_mean(member, imported.public_names(),
                                  extra="what it holds: " + ", ".join(imported.public_names())),
                length=len(member),
            )
        return None

    def type_expr(self, texpr, node):
        if texpr is None or not isinstance(texpr, TypeExpr):
            return texpr
        qualifier = getattr(texpr, "qualifier", None)
        base = texpr.base
        if qualifier is not None:
            if qualifier not in self.aliases:
                self.error(
                    f"'{qualifier}' is not a module imported in this file", node,
                    hint=did_you_mean(qualifier, list(self.aliases)), length=len(qualifier), column=texpr.column,
                )
                return texpr
            imported = self.aliases[qualifier]
            if (base in imported.structs or base in imported.enums) and base not in imported.private:
                base = imported.internal(base)
            elif base in imported.private:
                self.error(
                    f"'{base}' is private to the module '{imported.name}' (defined there with 'private')", node,
                    length=len(base), column=texpr.column,
                )
                return texpr
            else:
                self.error(
                    f"the module '{imported.name}' holds no struct named '{base}'", node,
                    hint=did_you_mean(base, [n for n in imported.structs if n not in imported.private]),
                    length=len(base), column=texpr.column,
                )
                return texpr
        elif (base not in ARABIC_TYPES and base not in TYPE_ALIASES
              and base not in REMOVED_TYPE_NAMES and base not in ("!", "?")):
            # الاسم المركّب الذي ليس حاوية مدمجة هو نوع معمَّم من هذا الملف أو من مستورد
            # (كومة[ن]، 0.17.0): يُؤهَّل كالاسم المفرد. وقبلها كانت الأقواس تعني حاوية دائماً.
            base = self.type_name(base, node, texpr.column)
        args = [a if isinstance(a, int) else self.type_expr(a, node) for a in texpr.args]
        return TypeExpr(base, args, line=texpr.line, column=texpr.column, function=getattr(texpr, "function", False),
                        fallible=getattr(texpr, "fallible", False), optional=getattr(texpr, "optional", False),
                        error_set=getattr(texpr, "error_set", None), fields=getattr(texpr, "fields", None))

    def enum_name(self, name, node):
        """اسم تعداد يُذكر غير مؤهَّل (لون.احمر، لكل ل في لون): اسمه الداخلي، وغيره يبقى كما هو."""
        if name in self.module.enums:
            return self.module.internal(name)
        if name in self.module.local_defs:
            return name
        found = [(m, a) for m, a in self.distinct_imports() if m.exports_enum(name)]
        if len(found) == 1:
            return found[0][0].internal(name)
        if len(found) > 1:
            qualified = " or ".join(f"{alias}.{name}" for _m, alias in found)
            files = " and ".join(f"'{m.display}'" for m, _a in found)
            self.error(
                f"the enum '{name}' is defined in more than one imported file: {files}", node,
                hint=f"write the name qualified: {qualified}", length=len(name),
                related=[self.loader.at("candidate", m, self.definition(m, name)) for m, _a in found],
            )
        return name

    def type_name(self, name, node, column):
        """اسم هيكل في موضع نوع: بقاعدة الدوال نفسها، مقصوراً على الهياكل."""
        if name in self.module.local_defs:
            return self.module.internal(name)
        found = [(m, a) for m, a in self.distinct_imports()
                 if (name in m.structs or name in m.enums) and name not in m.private]
        if len(found) == 1:
            return found[0][0].internal(name)
        if len(found) > 1:
            qualified = " or ".join(f"{alias}.{name}" for _m, alias in found)
            files = " and ".join(f"'{m.display}'" for m, _a in found)
            self.error(
                f"the struct '{name}' is defined in more than one imported file: {files}", node,
                hint=f"write the type qualified: {qualified}", length=len(name), column=column,
                related=[self.loader.at("candidate", m, self.definition(m, name)) for m, _a in found],
            )
        return name

    # ---------------------------------------------------------------- المرور

    def visit(self, node):
        if isinstance(node, list):
            return [self.visit(item) for item in node]
        if isinstance(node, tuple):
            return tuple(self.visit(item) for item in node)
        if isinstance(node, TypeExpr) or not isinstance(node, ASTNode):
            return node

        if isinstance(node, GetFieldNode) and isinstance(node.obj_expr, VarNode) \
                and node.obj_expr.name in self.aliases and self.aliases[node.obj_expr.name].exports_enum(node.field_name):
            # وحدة.تعداد (في وحدة.تعداد.عضو، ووحدة.تعداد(ع) استدعاء): اسم التعداد الداخلي
            enum = VarNode(self.aliases[node.obj_expr.name].internal(node.field_name), line=node.line,
                           column=node.column + 1)
            return enum

        if isinstance(node, VarNode):
            node.name = self.enum_name(node.name, node)
            return node

        if isinstance(node, GetFieldNode) and isinstance(node.obj_expr, VarNode) \
                and node.obj_expr.name in self.aliases:
            # وحدة.ثابت
            imported = self.qualified(node.obj_expr.name, node.field_name, node, "constant")
            if imported is None:
                return node
            constant = VarNode(node.field_name, line=node.line, column=node.column + 1)
            constant.module_key = imported.key
            return constant

        if isinstance(node, SetFieldNode) and isinstance(node.obj_expr, VarNode) \
                and node.obj_expr.name in self.aliases:
            imported = self.aliases[node.obj_expr.name]
            self.error(
                f"cannot assign to '{node.obj_expr.name}.{node.field_name}': what the module '{imported.name}' exports are constants, functions and structs, and they are not changed from outside it", node,
                hint="if you need to change state in the module, have it expose a function that does so.",
                length=len(node.obj_expr.name),
            )

        if isinstance(node, CallExprNode) and isinstance(node.callee, GetFieldNode) \
                and not hasattr(node, "ufcs_candidates"):
            # تعبير.ف(...) (س.قص().حروف_كبيرة()): الاستدعاء الموحَّد إن لم يكن ف حقلاً من نوع داله (المحلل يحسم)
            node.ufcs_candidates = self.ufcs_candidates(node.callee.field_name)
        if isinstance(node, FuncCallNode):
            qualifier = getattr(node, "qualifier", None)
            builtin = BUILTINS.get(node.name) if qualifier is None else None
            for position in getattr(builtin, "type_args", ()):
                # وسيط نوع لمدمجة (احجز(نقطة, 3)، حجم_النوع(نقطة)): اسم هيكل يُحَل كما في مواضع الأنواع
                arg = node.args[position] if position < len(node.args) else None
                if isinstance(arg, VarNode):
                    arg.name = self.type_name(arg.name, arg, arg.column)
            if qualifier is not None:
                if qualifier not in self.aliases:
                    # ليست وحدة: استدعاء حقل من نوع داله(...) (ع.ف(س))؛ والمحلل الدلالي يرفضه إن لم يكن ع متغيراً
                    owner = VarNode(qualifier, line=node.line, column=node.qualifier_column)
                    field = GetFieldNode(owner, node.name, line=node.line, column=node.column - 1)
                    call = CallExprNode(field, node.args, line=node.line, column=node.column + len(node.name))
                    call.not_module_hint = did_you_mean(
                        qualifier, list(self.aliases),
                        extra="a call after a dot (name.function(...)) is for an imported module's functions, or for a field of a func(...) type.",
                    )
                    call.ufcs_candidates = self.ufcs_candidates(node.name)
                    return self.visit(call)
                else:
                    imported = self.qualified(qualifier, node.name, node, "callable")
                    if imported is not None:
                        if imported.is_std and imported.name in STD_DISPATCH and node.name in STD_DISPATCH[imported.name]:
                            # دالة واحدة لنوعين (ملفات.اغلق للقارئ والكاتب، 0.14.0): المحلل يختار بنوع الوسيط
                            node.std_dispatch = (node.name, imported.internal)
                        node.name = imported.internal(node.name)
                node.qualifier = None
            else:
                node.name = self.callable_name(node.name, node)
        elif isinstance(node, ExternFuncNode):
            node.name = self.module.internal(node.name)
            # أنواع توقيعه أنواع C؛ والهياكل فيها (مؤشر[هيكل_سي]) تُحَل كما في الدوال
            node.params = [(pname, self.type_expr(ptype, node)) for pname, ptype in node.params]
            node.return_type = self.type_expr(node.return_type, node)
        elif isinstance(node, FuncDefNode):
            node.name = self.module.internal(node.name)
            node.params = [(pname, self.type_expr(ptype, node)) for pname, ptype in node.params]
            node.return_type = self.type_expr(node.return_type, node)
        elif isinstance(node, StructDefNode):
            node.struct_name = self.module.internal(node.struct_name)
        elif isinstance(node, EnumDefNode):
            node.name = self.module.internal(node.name)
        elif isinstance(node, StructFieldNode):
            node.type_expr = self.type_expr(node.type_expr, node)
        elif isinstance(node, (AssignNode, ConstAssignNode)):
            node.expected_type = self.type_expr(node.expected_type, node)
        elif isinstance(node, TypeArgNode):
            node.texpr = self.type_expr(node.texpr, node)

        for key, value in list(vars(node).items()):
            if isinstance(value, (ASTNode, list, tuple)) and not isinstance(value, TypeExpr):
                setattr(node, key, self.visit(value))
        return node


# دوال وحدات قياسية تختار المحلل تنفيذها بنوع الوسيط (لا تحميل للدوال في اللغة): الوحدة -> الاسم -> {نوع: الدالة}
# و"*join": وسائطها بعد الأول تُدمج نصاً واحداً بـ دمج_نصوص (ملفات.اكتب(ك, "س=", 3)، design-0.11 القسم 3.3)
STD_DISPATCH = {
    "fs": {"close": {"Writer": "_close_writer"}, "write": "*join", "write_line": "*join"},
}


def load_program(main_path, main_code, overlays=None, check_extension=False):
    """
    يحمّل الملف الرئيسي وكل ما يستورده. يرفع CompilationFailed عند أي خطأ تحميل أو نحو أو أسماء.
    overlays: {مسار ملف: نصه} لملفات مستوردة لم تُحفظ بعد؛ تُقرأ منه بدل القرص.
    check_extension: الملف الرئيسي ملف على القرص سمّاه المستخدم (لا --stdin): امتداده .me وحده (0.11.0، و.me منذ 0.18.1).
    """
    if check_extension and not main_path.endswith(EXTENSION):
        name = os.path.basename(main_path)
        stem = os.path.splitext(name)[0]
        old = next((ext for ext in OLD_EXTENSIONS if name.endswith(ext)), None)
        hint = f"rename the file to {stem or name}{EXTENSION}"
        if old:
            hint += f" ('{old}' was the extension before 0.18.1; the tool scripts/ar2en.py renames it for you)"
        raise CompilationFailed([CompilerError(
            f"'{name}' does not end in .me: the main file must be a Meem source file", 1, 1, main_code,
            kind=PHASE_SEMANTIC, hint=hint, length=1,
            file=name, path=main_path,
        )], [])
    return Loader(main_path, main_code, overlays).load()


def list_modules(base_dir, main_dir=None):
    """
    الوحدات التي يجدها «استورد اسم» من ملف في base_dir (للمحرر: --list-modules)، بترتيب البحث:
    القياسية، ثم مجلد الملف، ثم مكتبات/ في جذر المشروع (main_dir)، ثم مجلدات MEEM_PATH.
    الاسم الذي يظهر في مستوى أسبق يحجب ما بعده (shadowed).
    """
    main_dir = main_dir or base_dir
    places = [("standard", stdlib_dir()), ("local", base_dir), ("project", os.path.join(main_dir, PROJECT_LIB_DIR))]
    places += [("path", folder) for folder in os.environ.get(PATH_ENV, "").split(os.pathsep) if folder]
    found, seen = [], set()
    for origin, folder in places:
        if not os.path.isdir(folder):
            continue
        for file_name in sorted(os.listdir(folder)):
            if not file_name.endswith(EXTENSION):
                continue
            name = file_name[:-len(EXTENSION)]
            found.append({
                "name": name, "origin": origin, "path": os.path.join(folder, file_name),
                "shadowed": name in seen,
            })
            seen.add(name)
    return found


DOC_COMMENT = "///"             # 0.18.1: تعليق التوثيق فوق تعريف (كان «##»)


def doc_comment(code_lines, line):
    """تعليق التوثيق فوق تعريف: الأسطر المتتالية البادئة بـ /// قبله مباشرة."""
    doc = []
    index = line - 2
    while index >= 0 and code_lines[index].strip().startswith(DOC_COMMENT):
        doc.insert(0, code_lines[index].strip()[len(DOC_COMMENT):].strip())
        index -= 1
    return doc


def describe_module(target, base_dir):
    """
    وصف وحدة للمحرر (--list-module): دوالها وهياكلها وثوابتها العلنية بتواقيعها وتوثيقها.
    target: اسم وحدة (يُبحث عنه كما يبحث «استورد اسم» من ملف في base_dir) أو مسار ملف.
    """
    from .semantic_analyzer import SemanticAnalyzer
    probe_path = os.path.join(base_dir, "description" + EXTENSION)
    is_path = target.endswith(EXTENSION) or os.sep in target or "/" in target
    probe = Loader(probe_path, "")
    probe_module = Module(probe_path, probe_path, "", is_main=True)
    located = probe.locate(probe_module, ImportNode(target[:-len(EXTENSION)] if target.endswith(EXTENSION) else target,
                                                    quoted=is_path, line=0, column=0))
    if located is None:
        raise CompilationFailed(probe.errors, probe.warnings)
    path, is_std = located
    with open(path, "rb") as f:
        code = f.read().decode("utf-8")
    program = load_program(path, code)
    module = program.main
    lines = code.splitlines()

    constant_types = {}
    try:
        analyzer = SemanticAnalyzer(code)
        analyzer.analyze_program(program)
        from .lang_types import type_to_source
        for name in module.constants:
            entry = analyzer.contexts[module.key]["scope"].symbols.get(name)
            if entry is not None:
                constant_types[name] = type_to_source(entry["type"])
    except (CompilerError, CompilationFailed):
        pass

    def summary(doc):
        return doc[0] if doc else ""

    functions = []
    for name, node in module.functions.items():
        if name in module.private:
            continue
        doc = doc_comment(lines, node.line)
        params = [{"name": pname, "type": str(ptype)} for pname, ptype in node.params]
        functions.append({
            "name": name,
            "usage": f"{name}({', '.join(p['name'] + ' ' + p['type'] for p in params)})",
            "params": params, "returns": str(node.return_type), "summary": summary(doc), "doc": doc,
            "line": node.line,
        })
    structs = []
    for name, node in module.structs.items():
        if name in module.private:
            continue
        doc = doc_comment(lines, node.line)
        structs.append({
            "name": name, "summary": summary(doc), "doc": doc, "line": node.line,
            "fields": [{"name": f.name, "type": str(f.type_expr) if f.type_expr is not None else None,
                        "has_default": f.default is not None} for f in node.fields],
        })
    constants = []
    for name, node in module.constants.items():
        if name in module.private:
            continue
        doc = doc_comment(lines, node.line)
        declared = str(node.expected_type) if node.expected_type else constant_types.get(name)
        constants.append({"name": name, "type": declared, "summary": summary(doc), "doc": doc, "line": node.line})
    return {
        "version": 1, "module": module.name, "file": path, "standard": is_std,
        "functions": functions, "structs": structs, "constants": constants,
    }
