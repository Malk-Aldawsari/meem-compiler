# my_compiler/codegen.py
"""
مولّد كود LLVM IR والمنفّذ (JIT).

ملاحظات التصميم:
  * "عدد" = i64، "كسر" = double، "bool" = i1، "char" = i32 (نقطة ترميز Unicode)،
    "str" = i8*.
  * المصفوفة والهيكل قيم "بالعنوان": تُمثَّل أثناء التوليد بمؤشر إلى
    الكتلة المركّبة، وتُنسخ عند الإسناد.
  * القائمة والقاموس قيم "مرجعية": الرأس على الكومة والمتغير يحمل مؤشراً إليه؛
    لذلك الإسناد والتمرير للدوال يشاركان نفس البيانات كما في بايثون، و نسخ() تعطي
    نسخة مستقلة.
  * كل الـ alloca تُجمع في كتلة ابتدائية خاصة بكل دالة، فلا ينمو المكدس داخل الحلقات.
  * أخطاء وقت التشغيل (قسمة على صفر، فهرس خارج الحدود، مفتاح غير موجود) تُطبع
    برسالة عربية مع رقم السطر ثم ينتهي البرنامج بالرمز 1.
  * أي استثناء غير متوقع أثناء التوليد يُحوَّل إلى CompilerError يحمل موضع الجملة.
"""

import ctypes
import os
import sys
import threading
from llvmlite import ir, binding
from .ast_nodes import (
    ASTNode, NumberNode, FloatNode, StringNode, CharNode, BoolNode, NoneNode,
    VarNode, IndexNode, BinaryOpNode, UnaryOpNode, ArrayNode,
    ListNode, DictNode, AssignNode, ConstAssignNode, IndexAssignNode, AugAssignNode, DerefAssignNode,
    GlobalDeclNode, BreakNode, ContinueNode, ForInNode, WhileNode, IfNode,
    CaseNode, SwitchNode, StructDefNode, StructInitNode, GetFieldNode, SetFieldNode,
    FuncDefNode, ReturnNode, FuncCallNode, ExternFuncNode, ImportNode, StructFieldNode, DeferNode,
    ErrorSetNode, ErrorValueNode, TryNode, CatchNode, EnumDefNode, CallExprNode, ErrorContextNode,
    ErrorPartNode, ValuePartNode,
    DefaultAllocatorNode, UnsafeBlockNode, UncheckedNode, NoDefaultNode, TupleNode, DestructureNode,
    TaggedUnionPatternNode,
)
from .diagnostics import (
    CompilerError, PHASE_CODEGEN, PHASE_INTERNAL, MAX_SNIPPET_WIDTH, did_you_mean, display_names,
)
from .values import get_llvm_type, StringPool, create_utf8_encode_func, dict_header_type, STRUCT_LLVM_TYPES, STR_TYPE
from .symbol_table import SymbolTable
from . import target_os
from . import lowlevel              # noqa: F401  (يسجّل مدمجات الطبقة المنخفضة)
from . import dict_impl
from . import std_intrinsics       # noqa: F401  (يسجّل الدوال الداخلية للمكتبة القياسية)
from . import allocators
from .message_ids import runtime_id
from .lang_types import is_dict_key, type_to_arabic, is_pointer, struct_display, is_sized, value_type, widens, is_slice
from .lang_types import is_fallible
from . import lang_types
from . import memory_policy
from .builtin_funcs import resolve_builtin, is_range_call, BUILTINS
from .runtime_lib import (
    RUNTIME_BUILDERS, FLOAT_TEXT_SIZE, PARSE_INVALID, PARSE_OVERFLOW, build_copy_fn, emit_new_list,
    FnBuilder, compile_fast, build_box_free, box_free_key,
    needs_deep_copy, make_str, fresh_str, STR_BUF_HEAD, _rc_internal_error, box_allocator,
)

# أقصى عمق تداخل يتبعه نسخ() قبل خطأ «بنية دائرية» (عمق العودية نفسه يحرسه حارس المكدس)
MAX_CALL_DEPTH = 100000
# حجم مكدس الخيط الذي يُنفَّذ فيه البرنامج (target_os)
PROGRAM_STACK_BYTES = target_os.PROGRAM_STACK_BYTES
INT64_MIN = -(2 ** 63)
# فوق هذا العدد من الكتل الأساسية في البرنامج يُترجم بمستوى التحسين 0 (انظر compile_and_run): التشغيل المباشر ينتظر
# صاحبه الترجمة قبل أن يبدأ. ولـ meem build عتبة أعلى (0.10.0): برنامج حقيقي من 3000 سطر نحو 11 ألف كتلة (O2 في 16 ث)،
# ومن 6300 سطر 21 ألفاً (O2 في 32 ث، وO0 في 12 ث)؛ وملف 50 ألف سطر بـ O2 لم ينته في 900 ث (docs/performance.md)
FAST_COMPILE_BLOCK_THRESHOLD = 5000
BUILD_BLOCK_THRESHOLD = 25000


# الشجرة المنوَّعة: المحلل الدلالي يعلّق على الشجرة كل نوع يُقرَّر (sem_type للتعبير، sem_var_type
# للمتغير بعد الإسناد، sem_item_type لمتغير الحلقة، sem_instance لنسخة الدالة المستدعاة،
# sem_ret_type عند 'return')، والمولّد يقرؤها ولا يقرر نوعاً بنفسه. ما يرجعه المولّد مع كل قيمة
# هو نوع المعاملات الذي اختار به التعليمة.
# وضع الظل: إن ضُبط هذا المتغير بمسار ملف، يقارن المولّد نوع كل قيمة ولّدها بتعليق المحلل على
# عقدتها ويكتب الاختلافات في الملف، دون أي تغيير في الكود المولَّد. تضبطه الاختبارات.
SHADOW_REPORT_ENV = "MY_COMPILER_SHADOW"
_MISSING = object()


# أسماء مكتبة C ومكتبة الرياضيات: محمّلتان مع العملية على كل المنصات، فلا يُعدّ تعذّر تحميلهما بالاسم خطأ
C_RUNTIME_NAMES = ("c", "m")


SYSTEM_LIBRARY_DIRS = ("/lib/x86_64-linux-gnu", "/usr/lib/x86_64-linux-gnu", "/lib64", "/usr/lib64", "/lib", "/usr/lib",
                       "/usr/local/lib")


def system_library_path(soname, ldconfig=("/sbin/ldconfig", "/usr/sbin/ldconfig", "/usr/bin/ldconfig")):
    """
    مسار مكتبة النظام المطلق لاسمها (libz.so.1): من فهرس ldconfig (ldconfig -p)، وإلا من مجلدات المكتبات المعتادة؛ أو
    None. لا يُنظر في LD_LIBRARY_PATH: هو ما تضبطه الحزمة لمجلدها.
    """
    import subprocess
    for tool in ldconfig:
        if not os.path.exists(tool):
            continue
        try:
            listing = subprocess.run([tool, "-p"], capture_output=True, text=True, timeout=10).stdout
        except (OSError, subprocess.SubprocessError):
            break
        for line in listing.splitlines():
            parts = line.strip().split(" => ")
            if len(parts) == 2 and parts[0].split(" ")[0] == soname and "x86-64" in parts[0]:
                return parts[1].strip()
        break
    for folder in SYSTEM_LIBRARY_DIRS:
        path = os.path.join(folder, soname)
        if os.path.exists(path):
            return path
    return None


def c_library_candidates(name, platform, find_library):
    """
    ما يُجرَّب تحميله لاسم مكتبة في تصريح «خارجي»، بالترتيب. الاسم يُكتب بلا بادئة ولا امتداد ("m"، "sqlite3")
    فيصلح على كل المنصات؛ أو مساراً أو اسم ملف كاملاً فيُستعمل كما هو.
      * ما يجده النظام بهذا الاسم (ctypes.util.find_library) أولاً.
      * ثم أسماء الملفات المعتادة على المنصة: lib<اسم>.so (لينكس)، lib<اسم>.dylib (ماك)، <اسم>.dll (ويندوز).
      * "m" و "c": على ويندوز لا مكتبة رياضيات مستقلة (الدوال في ucrtbase.dll ثم msvcrt.dll)، وعلى ماك
        كلتاهما في libSystem.
    """
    if "/" in name or "\\" in name or name.endswith((".so", ".dll", ".dylib")) or ".so." in name:
        return [name]
    candidates = []
    found = find_library(name)
    if found and platform.startswith("linux") and "/" not in found:
        # الحزمة (PyInstaller) تضع مجلدها _internal في LD_LIBRARY_PATH، فاسم المكتبة وحده يحمّل نسختها هي (libz 1.2.11)
        # لا نسخة النظام؛ والملف المبني يأخذ نسخة النظام. المسار المطلق من النظام أولاً يجعل التشغيلين سواء (0.10.0)
        system = system_library_path(found)
        if system:
            candidates.append(system)
    if found:
        candidates.append(found)
    if platform.startswith("win"):
        if name in C_RUNTIME_NAMES:
            candidates += ["ucrtbase.dll", "msvcrt.dll"]
        candidates += [f"{name}.dll", f"lib{name}.dll"]
    elif platform == "darwin":
        if name in C_RUNTIME_NAMES:
            candidates.append("/usr/lib/libSystem.B.dylib")
        candidates.append(f"lib{name}.dylib")
    else:
        candidates.append(f"lib{name}.so")
    return list(dict.fromkeys(candidates))


def global_declared_names(node, found=None):
    """أسماء المتغيرات العامة التي تصرّح دالةٌ ما بأنها تسند إليها (عام س): كل ما عداها لا يتغير أثناء استدعاء."""
    found = set() if found is None else found
    if isinstance(node, GlobalDeclNode):
        found.update(name for name, _column in node.names)
    elif isinstance(node, (list, tuple)):
        for item in node:
            global_declared_names(item, found)
    elif isinstance(node, ASTNode):
        for value in vars(node).values():
            if isinstance(value, (ASTNode, list, tuple)):
                global_declared_names(value, found)
    return found


def place_root(node):
    """اسم المتغير الذي يبدأ منه موضع (س، س.حقل، س[ف]...)، أو None."""
    while True:
        if isinstance(node, VarNode):
            return node.name
        if isinstance(node, str):
            return node
        if isinstance(node, GetFieldNode):
            node = node.obj_expr
        elif isinstance(node, IndexNode):
            node = node.var_name
        else:
            return None


def assigned_names(node, found=None):
    """
    أسماء المتغيرات التي تسند إليها جمل دالة أو تعدّل موضعاً يبدأ منها (س = ..، س.حقل = ..، س[ف] = ..،
    س += ..، لكل س في ..). الدوال المعرَّفة داخلها لها نطاقها ولا تُحسب.
    """
    found = set() if found is None else found
    if isinstance(node, (list, tuple)):
        for item in node:
            assigned_names(item, found)
        return found
    if not isinstance(node, ASTNode) or isinstance(node, FuncDefNode):
        return found
    if isinstance(node, (AssignNode, ConstAssignNode)):
        found.add(node.var_name)
    elif isinstance(node, IndexAssignNode):
        found.add(place_root(node.var_name))
    elif isinstance(node, SetFieldNode):
        found.add(place_root(node.obj_expr))
    elif isinstance(node, AugAssignNode):
        found.add(place_root(node.target))
    elif isinstance(node, ForInNode):
        found.add(node.item_name)
    for value in vars(node).values():
        if isinstance(value, (ASTNode, list, tuple)):
            assigned_names(value, found)
    return found


def contains_call(node):
    """هل في التعبير استدعاء (قد يغيّر حاويات، مثل دالة تضيف إلى قائمة عامة)؟"""
    if isinstance(node, (FuncCallNode, CallExprNode)):
        return True
    if isinstance(node, (list, tuple)):
        return any(contains_call(item) for item in node)
    if isinstance(node, ASTNode):
        return any(contains_call(value) for key, value in vars(node).items()
                   if isinstance(value, (ASTNode, list, tuple)))
    return False


class CastFunction(ir.FormattedConstant):
    """دالة C محوَّلة إلى توقيع آخر (bitcast ثابت) تُستدعى بـ builder.call كما تُستدعى الدالة نفسها."""

    @property
    def function_type(self):
        return self.type.pointee


class Frame:
    """حالة دالة واحدة قيد التوليد (أو البرنامج الرئيسي): كتلة خروجها وموضع قيمتها المرجَعة وخاتمات حلقاتها."""

    def __init__(self):
        self.defer_depths = {}      # كتلة الخروج من الحلقة -> عدد إطارات خاتمه عند دخول جسمها
        self.exit_bb = None
        self.ret_slot = None
        self.name = None            # اسم الدالة كما يراه المستخدم (لمنشأ الخطأ ومساره)؛ None للبرنامج الرئيسي


# رمز خروج البرنامج عند خطأ تشغيل (قسمة على صفر، فهرس خارج الحدود، ...)؛ يطابق main.EXIT_RUNTIME_ERROR
RUNTIME_ERROR_EXIT_CODE = 3

I1 = ir.IntType(1)
I8 = ir.IntType(8)
I32 = ir.IntType(32)
I64 = ir.IntType(64)
I8P = I8.as_pointer()
DOUBLE = ir.DoubleType()
VOID = ir.VoidType()


def line_buffer_c_stdout():
    """يجعل stdout الخاص بمكتبة C يُفرَّغ عند كل سطر حين لا يكون طرفية.

    مخرجات البرنامج تُطبع بـ printf من الكود المولَّد؛ وعند التوجيه إلى أنبوب (محرر، برنامج آخر)
    تحجزها مكتبة C حتى يمتلئ المخزن أو ينتهي البرنامج، فلا يرى المستخدم شيئاً أثناء التشغيل.
    يرجع False إن تعذّر الوصول إلى stdout (منصة لا تصدّره كرمز)؛ عندها يبقى السلوك الافتراضي.
    """
    try:
        libc = ctypes.CDLL(None)
        c_stdout = ctypes.c_void_p.in_dll(libc, "stdout")
        libc.setvbuf.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_size_t]
        _IOLBF = 1
        return libc.setvbuf(c_stdout, None, _IOLBF, 0) == 0
    except (OSError, ValueError, AttributeError):
        return False


def run_with_big_stack(cfunc):
    """
    ينفّذ البرنامج في خيط بمكدس كبير (عودية عميقة؛ وامتلاؤه يلتقطه حارس المكدس) قبل أن
    يمتلئ المكدس. إن رفض النظام هذا الحجم يُنفَّذ في الخيط الحالي كما كان.
    """
    try:
        threading.stack_size(PROGRAM_STACK_BYTES)
    except (ValueError, RuntimeError):
        return cfunc()
    result = []
    thread = threading.Thread(target=lambda: result.append(cfunc()), daemon=True)
    try:
        thread.start()
    except RuntimeError:            # تعذّر حجز المكدس
        threading.stack_size(0)
        return cfunc()
    try:
        while thread.is_alive():
            thread.join(0.2)
    except KeyboardInterrupt:
        os._exit(130)
    finally:
        threading.stack_size(0)
    return result[0] if result else 1


class CodeGenerator:
    def __init__(self, source_code: str = "", check_overflow: bool = True, debug_mem: bool = False,
                 entry_name: str = "main", mem_report: bool = False, mem_fail: bool = False):
        # entry_name: اسم دالة البرنامج في الوحدة المولَّدة. التشغيل المباشر يستدعيها هي (main)؛ والبناء إلى ملف
        # تنفيذي يسمّيها باسم آخر ويولّد main حولها (emit_startup).
        # --debug-mem: كل خانة جديد() تحمل رأساً مخفياً (حالتها وموضع إنشائها وتحريرها) ولا تُعاد ذاكرتها
        # عند حرر، فيُكشف التحرير المزدوج والاستعمال بعد التحرير بأي اسم، ويُطبع تقرير التسريب في النهاية
        self.debug_mem = debug_mem
        # التقرير عند النهاية (ما لم يُحرَّر) مع --debug-mem وحده؛ والكاشف بلا تقرير افتراضي في التشغيل المباشر (0.10.0)
        self.mem_report = mem_report and debug_mem
        self.mem_fail = mem_fail and self.mem_report       # --debug-mem=fail (memory_policy.DEBUG_MEM_FAIL_EXIT)
        self._mem_sites = {}            # (سطر جديد، نوع المؤشر) -> عدّاد الخانات الحية من هذا الموضع
        self._mem_total = None
        self._allocators = None         # allocators.AllocatorRuntime عند أول استعمال لمخصص
        self._rc_debug = None
        # + و - و * والسالب تُفحص وتُنهي البرنامج بخطأ تشغيل عند تجاوز 64 بت؛
        # --fast يطفئ الفحص فتلتف القيمة كما في حساب المتمم الثنائي (0.12.0؛ كان --wrap-overflow)
        self.check_overflow = check_overflow
        # --fast (0.12.0) يطفئ الاثنين معاً: التجاوز يلتف، وفحص حدود الفهرسة يُحذف
        self.check_bounds = check_overflow
        self.source_code = source_code
        self.source_lines = source_code.splitlines() if source_code else []

        # سياق خاص بكل ترجمة: أنواع الهياكل المسمّاة تُسجَّل فيه باسمها
        self.module = ir.Module(name="meem_module", context=ir.Context())
        self.structs = {}               # اسم الهيكل -> (أسماء الحقول، أنواعها)
        STRUCT_LLVM_TYPES.clear()
        STRUCT_LLVM_TYPES.context = self.module.context
        from .values import _TAGGED_UNION_LLVM_TYPES
        _TAGGED_UNION_LLVM_TYPES.clear()
        self.module.triple = binding.get_default_triple()
        self.string_pool = StringPool(self.module)

        # الجذر يحمل سجلات الدوال والهياكل فقط (للمتغيرات نطاقات منفصلة لكل دالة)
        self.root_table = SymbolTable()
        self.symbol_table = SymbolTable(parent=self.root_table)
        self.main_table = self.symbol_table     # النطاق العام للملف الجاري: تراه دوال ذلك الملف
        # برنامج متعدد الملفات (modules.Program): لكل وحدة نطاقها الأعلى ونصها واسم ملفها
        self.program = None
        self.module_key = None
        self._null_compare = False      # داخل مقارنة بلاشيء: لا فحص «بعد التحرير» (check_freed_container)
        self.temp_frames = []           # أطر المؤقتات التي تُعاد بعد مستهلكها (with_temps)
        self._tbaa_marks = {}           # هوية مؤشر -> (المؤشر، اسم نوع TBAA)؛ انظر tbaa_apply
        self.module_tables = {}
        self.file_label = None
        # الرموز الخارجية المستدعاة: (اسم C، المكتبة) -> (عقدة التصريح، نص ملفها، اسم ملفها). تُفحص قبل التنفيذ
        self.extern_uses = {}
        self._thread_state = {}          # thread_state: الاسم ← المتغير
        # سياق الحجز (runtime_lib.alloc_ctx): وسيطه في دوال وقت التشغيل، والمدمجات بمخصص صريح الجارية في دالة المستخدم
        self.alloc_ctx_params, self.alloc_ctx_defaults, self.runtime_fns_without_ctx = {}, set(), set()
        self.alloc_ctx_stack = []
        self.frame = Frame()            # ملكية القيم المُدارة في البرنامج الرئيسي
        self.global_slots = {}          # id(موضع) -> [موضع، نوع]: المتغيرات العامة (تُحرَّر عند النهاية في وضع الكشف)
        self._rc_fns = {}
        self._managed = {}
        self.global_decl_names = set()  # عامّات تسند إليها دالةٌ ما (عام س)
        self.needs_inliner = False      # في الكود نداءات معلَّمة للتضمين (hot_call)
        self._user_site_fn = None
        self._user_site_records = {}
        self._str_literals = {}

        self.str_counter = 0
        self.loop_stack = []
        # خاتمه: لكل كتلة جارية في الدالة قيد التوليد (أو المستوى الأعلى) قائمة جملها المؤجَّلة
        self.defer_frames = []
        self.yield_targets = []         # كتل «والا خ:» الجارية التي يُنتظر منها قيمة: (الموضع، النوع، العمق، كتلة الدمج)
        self.current_ret_type = None
        self.current_node = None
        self._statement_line = 0        # الكاشف: سطر الجملة الجارية كما كتبته execute_statement (0: لم تكتب)
        self.dict_helpers = {}
        self._unchecked = False         # داخل بلا_فحص: فهرسة الشريحة بلا فحص حدود
        self._program_args = None       # (عدد الوسائط، مصفوفتها) إن استعملها البرنامج
        self._read_line_fn = None
        self._externs = {}
        self._runtime_fns = {}
        self._copy_fns = {}
        self._runtime_fail_fn = None
        self._struct_print_fns = {}
        self._tagged_union_print_fns = {}
        self._cyclic_types = {}
        self._print_stack = None        # رأس مكدس الحاويات الجاري طباعتها (لكشف البنية الدائرية)
        self._print_seen_fn = None
        self._copy_globals = None
        self.max_copy_depth = MAX_CALL_DEPTH
        # آخر عبور إلى مخزن قائمة/قاموس في مسار الموضع الذي حسبته eval_slot: (رأس الحاوية، نوعها)،
        # أو None إن كان الموضع في متغير أو قيمة مؤقتة (انظر الإسناد المركّب)
        self._crossing = None
        self.shadow_path = os.environ.get(SHADOW_REPORT_ENV)
        self.shadow_findings = {}       # (السطر، العمود، نوع العقدة، الصنف) -> وصف
        self.shadow_checked = 0

        # ---- دوال C الخارجية
        self.printf = ir.Function(self.module, ir.FunctionType(I32, [I8P], var_arg=True), name="printf")
        self.snprintf = ir.Function(self.module, ir.FunctionType(I32, [I8P, I64, I8P], var_arg=True), name="snprintf")
        # ما يعتمد على نظام التشغيل (الكتابة على مجرى الأخطاء، التفريغ، الخروج، دالة البدء) في طبقة المنصة
        self.target = target_os.for_platform()
        self.target.declare(self)
        self.strcmp = ir.Function(self.module, ir.FunctionType(I32, [I8P, I8P]), name="strcmp")
        self.malloc_fn = ir.Function(self.module, ir.FunctionType(I8P, [I64]), name="malloc")
        self.realloc_fn = ir.Function(self.module, ir.FunctionType(I8P, [I8P, I64]), name="realloc")

        self.utf8_encode_fn = create_utf8_encode_func(self.module)

        main_ty = ir.FunctionType(I32, [])
        self.main_func = ir.Function(self.module, main_ty, name=entry_name)
        self.main_alloca_bb = self.main_func.append_basic_block(name="allocas")
        self.main_body_bb = self.main_func.append_basic_block(name="entry")
        self.alloca_builder = ir.IRBuilder(self.main_alloca_bb)
        self.builder = ir.IRBuilder(self.main_body_bb)
        self.current_func = self.main_func

    # ===================================================================
    #  أدوات الأخطاء
    # ===================================================================

    def error(self, message, node=None, hint=None, kind=PHASE_CODEGEN, length=1):
        node = node if node is not None else self.current_node
        return CompilerError(
            message,
            getattr(node, "line", 0), getattr(node, "column", 0),
            self.source_code, kind=kind, hint=hint, length=length,
        )

    def wrap_internal_error(self, exc, node):
        """يحوّل استثناء بايثون غير متوقع إلى خطأ مفهوم يحمل موضع الجملة."""
        detail = str(exc).strip() or type(exc).__name__
        if isinstance(exc, SyntaxError):
            return self.error(detail, node)
        return self.error(
            f"could not generate code for this statement ({type(exc).__name__}): {detail}",
            node,
            hint="if the code is correct then the problem is a feature that is not supported yet, or the compiler itself; run the command with --debug to see the full details.",
            kind=PHASE_INTERNAL,
        )

    def in_std_module(self):
        """هل الشيفرة الجارية من وحدة قياسية؟"""
        if self.program is None or self.module_key is None:
            return False
        return any(m.key == self.module_key and m.is_std for m in self.program.modules)

    def emit_runtime_error_if(self, cond, node, message, args=(), ident=None):
        """
        يولّد فحصاً وقت التشغيل: إذا تحقق الشرط تُطبع رسالة خطأ عربية
        (مع رقم السطر ونص السطر) على stderr وينتهي البرنامج بالرمز 3.
        args قد تكون دالة ترجع القائمة: تُستدعى داخل فرع الفشل فقط، كي لا تُدفع كلفة
        تجهيز وسائط الرسالة في المسار السليم.
        """
        node = node if node is not None else self.current_node
        line = getattr(node, "line", 0)
        col = getattr(node, "column", 0)
        ident = ident or runtime_id(message)    # معرّف الرسالة الثابت (message_ids.py) من قالبها
        message = display_names(message)        # دالة وحدة مستوردة تُذكر باسمها كما كتبه المستخدم

        fail_bb = self.current_func.append_basic_block("rt_fail")
        ok_bb = self.current_func.append_basic_block("rt_ok")
        self.builder.cbranch(cond, fail_bb, ok_bb)

        self.builder.position_at_end(fail_bb)
        pool = self.string_pool
        source_line = None
        if 1 <= line <= len(self.source_lines):
            source_line = self.source_lines[line - 1]
            if len(source_line) > MAX_SNIPPET_WIDTH:
                source_line = source_line[:MAX_SNIPPET_WIDTH] + "…"
        if callable(args):
            args = args()
        if args:
            # الرسالة نفسها صيغة printf لوسائطها (قيمة الفهرس، المفتاح...)
            self.target.flush_output(self, self.builder)
            where = f"{self.file_label.replace('%', '%%')}:{line}:{col}" if self.file_label else f"line {line}:{col}"
            text = f"[runtime error{' ' + ident if ident else ''}] {where} - {message}\n"
            if source_line is not None:
                text += "  " + source_line.replace("%", "%%") + "\n"
            self.target.error_printf(self, self.builder, [pool.get_global_string_ptr(self.builder, text)] + list(args))
        else:
            # رسالة بلا وسائط (أغلب الفحوص، ومنها كشف التجاوز عند كل عملية حسابية): صيغة واحدة
            # مشتركة، ونص الرسالة وسطر الكود ثوابت مشتركة بين كل المواضع التي تستعملها، فلا
            # يتضخم الكود المولَّد بنص كامل لكل موضع
            source_ptr = (pool.get_global_string_ptr(self.builder, source_line)
                          if source_line is not None else ir.Constant(I8P, None))
            self.builder.call(self.get_runtime_fail_fn(), [
                I32(line), I32(col), pool.get_global_string_ptr(self.builder, message), source_ptr,
                self.file_ptr(), I1(1 if self.in_imported_code() else 0), self.ident_ptr(ident),
            ])
            self.builder.unreachable()
            self.builder.position_at_end(ok_bb)
            return
        if self.in_imported_code():
            self.builder.call(self.get_user_site_fn(), [])
        self.target.exit_process(self, self.builder, I32(RUNTIME_ERROR_EXIT_CODE))
        self.builder.unreachable()

        self.builder.position_at_end(ok_bb)

    def get_runtime_fail_fn(self):
        """
        دالة مشتركة تطبع خطأ التشغيل (الموضع - الرسالة، ثم سطر الكود) وتنهي البرنامج بالرمز 3.
        كل فحص يستدعيها باستدعاء واحد، فلا يتكرر كود الطباعة والخروج عند كل عملية مفحوصة.
        الموضع «سطر س:ع»، ومع اسم الملف «ملف:س:ع» في برنامج متعدد الملفات (وسيط الملف غير فارغ).
        """
        if self._runtime_fail_fn is not None:
            return self._runtime_fail_fn
        fn = ir.Function(self.module, ir.FunctionType(VOID, [I32, I32, I8P, I8P, I8P, I1, I8P]), name="_rt_fail")
        fn.linkage = "internal"
        fn.attributes.add("noreturn")
        fn.attributes.add("noinline")
        b = ir.IRBuilder(fn.append_basic_block("entry"))
        line, col, message, source, file_name, in_imported, ident = fn.args
        text = lambda t: self.string_pool.get_global_string_ptr(b, t)
        null = ir.Constant(I8P, None)
        self.target.flush_output(self, b)
        with_file, without_file, after_head = (fn.append_basic_block(n) for n in ("with_file", "no_file", "head_done"))
        b.cbranch(b.icmp_unsigned("!=", file_name, null), with_file, without_file)
        b.position_at_end(with_file)
        self.target.error_printf(self, b, [text("[runtime error%s] %s:%d:%d - %s\n"), ident, file_name, line, col, message])
        b.branch(after_head)
        b.position_at_end(without_file)
        self.target.error_printf(self, b, [text("[runtime error%s] line %d:%d - %s\n"), ident, line, col, message])
        b.branch(after_head)
        b.position_at_end(after_head)
        with_source, done = fn.append_basic_block("with_source"), fn.append_basic_block("done")
        b.cbranch(b.icmp_unsigned("!=", source, null), with_source, done)
        b.position_at_end(with_source)
        self.target.error_printf(self, b, [text("  %s\n"), source])
        b.branch(done)
        b.position_at_end(done)
        if self.program is not None and self.program.multi_file:
            note_bb, exit_bb = fn.append_basic_block("user_site"), fn.append_basic_block("exit")
            b.cbranch(in_imported, note_bb, exit_bb)
            b.position_at_end(note_bb)
            b.call(self.get_user_site_fn(), [])
            b.branch(exit_bb)
            b.position_at_end(exit_bb)
        self.target.exit_process(self, b, I32(RUNTIME_ERROR_EXIT_CODE))
        b.unreachable()
        self._runtime_fail_fn = fn
        return fn

    # ---- موضع استدعاء المستخدم لخطأ تشغيل يقع داخل ملف مستورَد
    # كل استدعاء من الملف الرئيسي لدالة في ملف آخر يسجّل موضعه في متغيرات عامة (أربع كتابات). الملفات
    # المستوردة لا تستدعي الملف الرئيسي، فآخر موضع مسجَّل هو الاستدعاء الجاري حين يقع الخطأ داخلها.

    def in_imported_code(self):
        return (self.program is not None and self.program.multi_file
                and self.module_key != self.program.main.key)

    USER_SITE = ir.LiteralStructType([I32, I32, I8P, I8P])      # { السطر، العمود، الملف، نص السطر }
    CALL_SITE = ir.LiteralStructType([I32, I8P])                # { السطر، الملف }: موضع نداء دالة مستخدم (الكاشف)

    def mem_call_site_global(self):
        """الكاشف (0.13.0): سجل موضع نداء دالة المستخدم الجاري؛ تحفظه الكتلة عند حجزها فيذكره التقرير."""
        return self.thread_state("_mem_call_site", I8P)

    def call_site_record(self, node):
        line = getattr(node, "line", 0)
        key = ("call", line, self.module_key if self.file_label is not None else None)
        record = self._user_site_records.get(key)
        if record is None:
            record = ir.GlobalVariable(self.module, self.CALL_SITE, name=self.module.get_unique_name("_call"))
            record.linkage = "internal"
            record.global_constant = True
            record.initializer = ir.Constant(self.CALL_SITE, [I32(line), self.file_ptr()])
            self._user_site_records[key] = record
        return self.builder.bitcast(record, I8P)

    def user_site_global(self):
        """مؤشر إلى سجل موضع آخر استدعاء من الملف الرئيسي لدالة في ملف آخر (فارغ قبل أول استدعاء)."""
        return self.thread_state("_user_site", self.USER_SITE.as_pointer())

    def record_user_site(self, node, callee_module):
        """
        قبل استدعاء من الملف الرئيسي لدالة في ملف آخر: يسجّل موضع الاستدعاء. السجل ثابت لكل موضع في
        المصدر، فالتسجيل كتابة مؤشر واحد.
        """
        if (self.program is None or not self.program.multi_file or node is None
                or self.module_key != self.program.main.key or callee_module in (None, self.module_key)):
            return
        line, column = getattr(node, "line", 0), getattr(node, "column", 0)
        record = self._user_site_records.get((line, column))
        if record is None:
            source = self.source_lines[line - 1] if 1 <= line <= len(self.source_lines) else None
            if source is not None and len(source) > MAX_SNIPPET_WIDTH:
                source = source[:MAX_SNIPPET_WIDTH] + "…"
            pool = self.string_pool
            record = ir.GlobalVariable(self.module, self.USER_SITE, name=self.module.get_unique_name("_site"))
            record.linkage = "internal"
            record.global_constant = True
            record.initializer = ir.Constant(self.USER_SITE, [
                I32(line), I32(column), self.file_ptr(),
                pool.get_global_string_ptr(self.builder, source) if source is not None else ir.Constant(I8P, None),
            ])
            self._user_site_records[(line, column)] = record
        self.builder.store(record, self.user_site_global())

    def get_user_site_fn(self):
        """يطبع «موضع الاستدعاء في برنامجك» بعد رسالة خطأ وقع داخل ملف مستورَد (إن سُجّل موضع)."""
        if self._user_site_fn is not None:
            return self._user_site_fn
        site_global = self.user_site_global()
        fn = ir.Function(self.module, ir.FunctionType(VOID, []), name="_rt_user_site")
        fn.linkage = "internal"
        fn.attributes.add("noinline")
        b = ir.IRBuilder(fn.append_basic_block("entry"))
        text = lambda t: self.string_pool.get_global_string_ptr(b, t)
        show, source_bb, done = (fn.append_basic_block(n) for n in ("show", "source", "done"))
        site = b.load(site_global)
        b.cbranch(b.icmp_unsigned("!=", site, ir.Constant(site.type, None)), show, done)
        b.position_at_end(show)
        field = lambda index: b.load(b.gep(site, [I32(0), I32(index)]))
        self.target.error_printf(self, b, [text("  the call's place in your program: %s:%d:%d\n"),
                                 field(2), field(0), field(1)])
        source = field(3)
        b.cbranch(b.icmp_unsigned("!=", source, ir.Constant(I8P, None)), source_bb, done)
        b.position_at_end(source_bb)
        self.target.error_printf(self, b, [text("  %s\n"), source])
        b.branch(done)
        b.position_at_end(done)
        b.ret_void()
        self._user_site_fn = fn
        return fn

    def site(self, node, builder=None):
        """
        (سطر، ملف) لموضع حجز أو تحرير يسجّله الكاشف. في المكتبة القياسية مع الكاشف: جملة المستخدم الجارية، فالتقرير
        ورسالة «بعد التحرير» يذكران سطر البرنامج الذي استدعى الدالة القياسية لا سطرها في المكتبة (6.6).
        """
        b = builder or self.builder
        if self.debug_mem and self.in_std_module():
            g = self.rc_debug_globals()
            return b.load(g["line"]), b.load(g["file"])
        return I32(getattr(node, "line", 0)), self.file_ptr(b)

    def file_ptr(self, builder=None):
        """اسم الملف الجاري لرسائل التشغيل (فارغ في برنامج من ملف واحد)."""
        if self.file_label is None:
            return ir.Constant(I8P, None)
        return self.string_pool.get_global_string_ptr(builder or self.builder, self.file_label)

    def enter_module(self, key):
        """ينتقل إلى سياق وحدة (نصها ونطاقها الأعلى واسم ملفها) ويرجع مفتاح السياق السابق."""
        previous = self.module_key
        if key is None or key == previous or key not in self.module_tables:
            return previous
        module = self.program.by_key[key]
        self.module_key = key
        self.main_table = self.module_tables[key]
        self.source_code = module.code
        self.source_lines = module.code.splitlines()
        self.file_label = module.display if self.program.multi_file else None
        return previous

    @staticmethod
    def runtime_text(text):
        """(نص رسالة تشغيل، معرّفها): لرسالة تُطبع بغير emit_runtime_error_if (يلتقطها فهرس الرسائل بهذا الاسم)."""
        return text, runtime_id(text)

    def ident_ptr(self, ident, b=None):
        """« E0000» نصاً لـ _rt_fail (بعد «خطأ تشغيل» في الوسم)، أو نص فارغ لرسالة بلا معرّف."""
        return self.string_pool.get_global_string_ptr(b or self.builder, f" {ident}" if ident else "")

    def emit_runtime_error(self, node, message, args=(), ident=None):
        """خطأ تشغيل غير مشروط (ما بعده في الكتلة لا يُنفَّذ)."""
        self.emit_runtime_error_if(I1(1), node, message, args, ident=ident)

    def require_str(self, val, node):
        """
        النص لاشيء لا يصلح لدوال النصوص والمقارنة: خطأ تشغيل بدل الانهيار. يرجع (البايتات، طولها): دوال وقت التشغيل
        تعمل بالطول لا بالصفر المنهي (0.10)، فالعرض (جزء، قص_الفراغات...) لا يُنسخ.
        """
        data = self.builder.extract_value(val, 0)
        is_null = self.builder.icmp_unsigned("==", data, ir.Constant(I8P, None))
        self.emit_runtime_error_if(
            is_null, node, "a str whose value is nil cannot be used here (was it freed with free?)",
        )
        self.check_str_live(val, node)
        return self.builder.extract_value(val, 0), self.builder.extract_value(val, 1)

    # ---------------------------------------------------------------- قيمة النص (0.7.0)
    STR_NULL = ir.Constant(STR_TYPE, None)          # النص لاشيء: { لاشيء، 0، لاشيء }

    def str_cstr(self, val, b=None):
        """نص C مؤقت لقيمة نص (لاشيء يبقى مؤشراً فارغاً): البايتات نفسها أو نسخة يحررها المستدعي بـ free_cstr."""
        b = b or self.builder
        return b.call(self.runtime("str_cstr"), [b.extract_value(val, 0), b.extract_value(val, 1)])

    def free_cstr(self, cstr, val, b=None):
        """يعيد نسخة str_cstr إن كانت نسخة (تختلف عن بايتات النص)."""
        b = b or self.builder
        with b.if_then(b.icmp_unsigned("!=", cstr, b.extract_value(val, 0))):
            b.call(self.extern("free", ir.FunctionType(VOID, [I8P])), [cstr])

    def fresh_str(self, text, b=None):
        """قيمة النص لبايتات مخزن جديد رجعت من _str_alloc (أو دالة تبني عليها)؛ المؤشر الفارغ يصير لاشيء."""
        b = b or self.builder
        null = ir.Constant(I8P, None)
        # الفرع الفارغ لا يُقرأ رأسه: نص لاشيء من مؤشر فارغ، وإلا القيمة من رأس المخزن
        start_bb = b.block
        fn = start_bb.function
        known_bb, done_bb = fn.append_basic_block("str_fresh"), fn.append_basic_block("str_fresh_done")
        b.cbranch(b.icmp_unsigned("==", text, null), done_bb, known_bb)
        b.position_at_end(known_bb)
        value = fresh_str(b, text)
        after_bb = b.block
        b.branch(done_bb)
        b.position_at_end(done_bb)
        phi = b.phi(STR_TYPE, name="text")
        phi.add_incoming(self.STR_NULL, start_bb)
        phi.add_incoming(value, after_bb)
        return phi

    def alloc_call(self, b, fn, args):
        """نداء دالة وقت تشغيل تأخذ سياق الحجز وسيطاً أخيراً (runtime_lib.alloc_ctx)."""
        from .runtime_lib import alloc_call
        return alloc_call(self, b, fn, args)

    def allocator_arg(self, node):
        """وسيط المخصص الأخير لمدمجة نصوص إن وُجد (المحلل علّمه)، أو None (الافتراضي)."""
        if getattr(node, "sem_allocator_last", False):
            arg = node.args[-1]
            return None if allocators.is_default_allocator(arg) else arg
        return None

    def value_args(self, node):
        """وسائط المدمجة بلا وسيط المخصص الأخير."""
        return node.args[:-1] if getattr(node, "sem_allocator_last", False) else node.args

    def with_string_allocator(self, node, emit):
        """
        يولّد emit() (نداء يبني نصاً) والنصوص الجديدة من مخصص المدمجة الصريح إن مُرّر. الوسائط تُقيَّم قبلها،
        فما تبنيه هي يبقى من الافتراضي.
        """
        arg = self.allocator_arg(node)
        if arg is None:
            return emit()
        from .runtime_lib import ALLOC_CTX
        allocator, _ = self.eval_expr(arg)
        self.allocators().require_live(allocator, node, "a str allocation")
        # سياق الحجز على مكدس هذه الدالة (لا حالة عامة: docs/design-concurrency.md القسم 9.5، العمل 2)، ويُرى في
        # الدالة نفسها وحدها حتى ينتهي emit؛ والمدمج بمخصص داخل وسيط مدمج آخر بمخصص يغطيه ثم يعود ما قبله
        ctx = self.alloca(ALLOC_CTX, name="alloc_ctx")
        line, file_name = self.site(node)
        for index, value in enumerate((allocator, line, file_name)):
            self.builder.store(value, self.builder.gep(ctx, [I32(0), I32(index)]))
        self.alloc_ctx_stack.append((self.builder.block.function, self.builder.bitcast(ctx, I8P)))
        try:
            return emit()
        finally:
            self.alloc_ctx_stack.pop()

    # التحرير الآلي للمؤقت (التخفيف ب منذ 0.8.0، ومعمَّماً منذ 0.13.0: design-memory-visibility القسم 5.2): حجز جديد بلا
    # اسم، وسيطاً مباشراً لمستهلك لا يحتفظ بقيمته (يقرؤها أو ينسخها)، يُعاد إلى الافتراضي حين ينتهي المستهلك.
    # المستهلكون: هذه المدمجات (لا نص: نص(نص) يرجع وسيطه؛ ولا جزء ولا قص_الفراغات: عرض؛ ولا نسخ: تشارك النصوص؛ ولا اضف
    # ولا ادرج: تخزّن)، والمقارنات، وأجزاء سلسلة '+'، ومفتاح القاموس، وما يُكرَّر عليه بـ لكل.
    TEMP_CONSUMERS = frozenset({"print", "len", "contains", "find", "starts_with", "ends_with", "parse", "has", "remove", "substr",
                                "replace", "upper", "lower", "split", "join", "concat"})
    # مدمجات تبني نصاً جديداً من الافتراضي (نص: لغير النص)، وحاويات جديدة: تقسيم أجزاؤها نسخ (تُعاد معها)، والبقية سطحية
    TEMP_STR_BUILDERS = frozenset({"str", "substr", "replace", "upper", "lower", "join", "concat"})
    TEMP_LIST_BUILDERS = {"split": "deep_str", "values": "shallow", "copy": "shallow"}

    def temp_kind(self, node):
        """
        هل العقدة حجز جديد من الافتراضي بلا اسم؟ "str" (مخزن نص)، "shallow" (حاوية وحدها)، "deep_str" (قائمة وأجزاؤها
        النصية)، أو None. ما كُتب فيه مخصص لا يُعاد هنا (حجزه من غير الافتراضي).
        """
        if isinstance(node, BinaryOpNode):
            parts = self.concat_parts(node)
            if parts is None or all(isinstance(p, StringNode) for p in parts):
                return None
            return "str"
        if isinstance(node, (ListNode, DictNode)):
            t = getattr(node, "sem_type", None)
            return "shallow" if isinstance(t, tuple) and t[0] in ("list", "dict") else None
        if isinstance(node, FuncCallNode) and getattr(node, "sem_returns_fresh", False):
            # دالة ترجع حجزاً جديداً دائماً (ملخصها، memory_check): النص بمخزنه، والحاوية وحدها
            t = getattr(node, "sem_type", None)
            if t == "str":
                return "str"
            return "shallow" if isinstance(t, tuple) and t[0] in ("list", "dict") else None
        if not isinstance(node, FuncCallNode) or node.qualifier is not None or not node.args:
            return None
        builtin = resolve_builtin(node.name, self.symbol_table)
        if builtin is None or BUILTINS.get(node.name) is not builtin or self.allocator_arg(node) is not None:
            return None
        name = builtin.names[0]
        if name in self.TEMP_STR_BUILDERS:
            if name == "str" and getattr(node.args[0], "sem_type", None) == "str":
                return None
            return "str"
        if name == "keys":
            # المفاتيح النصية نسخ (مقيس: design-memory-visibility القسم 2) فتُعاد مع القائمة
            t = getattr(node.args[0], "sem_type", None)
            if not (isinstance(t, tuple) and t[0] == "dict"):
                return None
            return "deep_str" if t[1] == "str" else "shallow"
        if name in self.TEMP_LIST_BUILDERS:
            t = getattr(node, "sem_type", None)
            if name == "copy" and t == "str":
                return "str"
            if name == "copy" and not (isinstance(t, tuple) and t[0] in ("list", "dict")):
                return None
            return self.TEMP_LIST_BUILDERS[name]
        return None

    def with_temps(self, children, consumer, emit, shallow=False):
        """
        يولّد المستهلك (emit) ثم يعيد كل حجز جديد بلا اسم كان وسيطاً مباشراً له (انظر TEMP_CONSUMERS). shallow: الحاوية
        وحدها (مستهلك قد يخزّن عناصرها: دالة مستخدم).
        """
        marked = [c for c in children if c is not None and self.temp_kind(c) is not None]
        if not marked:
            return emit()
        for child in marked:
            kind = self.temp_kind(child)
            child.free_after_use = "shallow" if shallow and kind == "deep_str" else kind
        self.temp_frames.append([])
        try:
            result = emit()
        finally:
            frame = self.temp_frames.pop()
        for value, vtype, kind, origin in frame:
            if self.builder.block.is_terminated:
                break
            self.free_temp(value, vtype, kind, origin)
        return result

    def free_temp(self, value, vtype, kind, origin):
        """يعيد مؤقتاً إلى الافتراضي بحسب نوعه (with_temps، ولكل على مؤقت، ومفتاح القاموس)."""
        b = self.builder
        if kind == "str":
            if self.debug_mem:
                runtime = self.allocators()
                runtime.free(runtime.default_value(), b.extract_value(value, 2), origin)
            else:
                self.str_free_buffer(b, value)
            return
        if kind == "deep_str" and isinstance(vtype, tuple) and vtype[0] == "list" and vtype[1] == "str":
            fn = self.current_func
            count = b.load(b.gep(value, [I32(0), I32(1)]))
            data = b.load(b.gep(value, [I32(0), I32(0)]))
            idx = self.alloca(I32, name="temp_free_idx")
            b.store(I32(0), idx)
            cond_bb, body_bb, done_bb = (fn.append_basic_block(n) for n in ("tmpfree_cond", "tmpfree_body", "tmpfree_done"))
            b.branch(cond_bb)
            b.position_at_end(cond_bb)
            i = b.load(idx)
            b.cbranch(b.icmp_unsigned("<", i, count), body_bb, done_bb)
            b.position_at_end(body_bb)
            self.free_temp(b.load(b.gep(data, [i])), "str", "str", origin)
            b = self.builder
            b.store(b.add(b.load(idx), I32(1)), idx)
            b.branch(cond_bb)
            b.position_at_end(done_bb)
        b = self.builder
        b.call(self.box_free_fn(vtype), [b.bitcast(value, I8P)])
        if self.debug_mem:
            header = self.mem_header(b.gep(b.bitcast(value, I8P), [I64(-8)]))
            line, file_name = self.site(origin)
            b.store(line, b.gep(header, [I32(0), I32(3)]))
            b.store(file_name, b.gep(header, [I32(0), I32(5)]))

    def loop_reads_only(self, body, name):
        """هل متغير الحلقة لا يُستعمل إلا قراءةً (وسيط مستهلك، أو مقارنة، أو جزء دمج)؟ وإلا فقد يُخزَّن عنصر المؤقت."""
        ok = [True]

        def walk(node, parent):
            if isinstance(node, VarNode) and node.name == name:
                reader = ((isinstance(parent, FuncCallNode) and parent.name in self.TEMP_CONSUMERS)
                          or (isinstance(parent, BinaryOpNode) and parent.op in ("+", "==", "!=", "<", ">", "<=", ">=")))
                if not reader:
                    ok[0] = False
                return
            for value in vars(node).values() if isinstance(node, ASTNode) else ():
                for item in (value if isinstance(value, (list, tuple)) else [value]):
                    if isinstance(item, ASTNode):
                        walk(item, node)
        for statement in body:
            walk(statement, None)
        return ok[0]

    def str_free_buffer(self, b, val, allocator=None):
        """
        يعيد مخزن نص إلى مخصصه إن كان له مخزن: allocator (مخصص القاموس لنسخ مفاتيحه)، أو الافتراضي (حرر(نص)).
        """
        owner = b.extract_value(val, 2)
        fn = b.block.function
        free_bb, done_bb = fn.append_basic_block("str_free"), fn.append_basic_block("str_free_done")
        b.cbranch(b.icmp_unsigned("==", owner, ir.Constant(I8P, None)), done_bb, free_bb)
        b.position_at_end(free_bb)
        if allocator is not None:
            b.call(self.runtime("mem_free"), [allocator, owner])
            b.branch(done_bb)
        elif self.debug_mem:
            # مخزن داخلي (نسخة مفتاح القاموس) يُحرَّر مرتين: خطأ في المجمّع نفسه، يكشفه وضع الكشف
            runtime = self.allocators()
            status = b.call(runtime.function("free"), [runtime.default_value(), owner, I32(0), ir.Constant(I8P, None)])
            bad_bb = fn.append_basic_block("str_free_bad")
            b.cbranch(b.icmp_unsigned("!=", status, I32(0)), bad_bb, done_bb)
            b.position_at_end(bad_bb)
            _rc_internal_error(self, b, "an internal str buffer freed twice, or with another allocator")
        else:
            b.call(self.extern("free", ir.FunctionType(VOID, [I8P])), [owner])
            b.branch(done_bb)
        b.position_at_end(done_bb)

    # ===================================================================
    #  أدوات الأنواع والتخزين
    # ===================================================================

    @staticmethod
    def is_aggregate(t):
        if isinstance(t, tuple) and t[0] == "enum" and lang_types.is_tagged_union(t[1]):
            return True
        return isinstance(t, tuple) and t[0] in ("array", "struct", "slice")

    # ---------------------------------------------------------------- الطبقة المنخفضة: عناصر الذاكرة الخام
    def load_element(self, slot, storage_t):
        """قيمة عنصر من موضعه في كتلة أو شريحة: (القيمة، نوعها). الأعداد بأحجامها أنواع قيم منذ 0.12.0."""
        return self.value_from_slot(slot, storage_t), storage_t

    def store_element(self, val, vtype, slot, storage_t, node, unchecked=False):
        """
        يكتب قيمة في عنصر كتلة أو شريحة (لا قيم مُدارة في الذاكرة الخام: كتابة بلا عدّ). داخل بلا_فحص يلتف التضييق
        (تُقطع البتات) بدل فحص المدى.
        """
        if unchecked and vtype in lang_types.NUMERIC_INFO and storage_t in lang_types.NUMERIC_INFO:
            val = self.numeric_cast(val, vtype, storage_t, node, checked=False)
            vtype = storage_t
        self.store_typed(self.coerce(val, vtype, storage_t, node), storage_t, slot)

    def execute_slice_loop(self, node, slice_ptr, slice_type):
        """لكل ع في شريحة: يمرّ على عناصرها بترتيبها. الطول يُقرأ مرة عند البدء (الشريحة قيمة لا تتغير)."""
        b = self.builder
        fixed = self.materialize(slice_ptr, slice_type)
        if self.debug_mem:
            self.check_slice_owner(fixed, node)
            b = self.builder
        data = b.load(b.gep(fixed, [I32(0), I32(0)]))
        length = b.load(b.gep(fixed, [I32(0), I32(1)]))
        elem_type = self.sem(node, "sem_item_type")
        idx_var = self.alloca(I64, name="slice_idx")
        b.store(I64(0), idx_var)
        item_alloc = self.new_var_slot(get_llvm_type(elem_type), node.item_name)
        self.symbol_table.set(node.item_name, item_alloc, elem_type)
        cond_bb = self.current_func.append_basic_block("slice_cond")
        body_bb = self.current_func.append_basic_block("slice_body")
        step_bb = self.current_func.append_basic_block("slice_step")
        after_bb = self.current_func.append_basic_block("slice_after")
        b.branch(cond_bb)
        b.position_at_end(cond_bb)
        b.cbranch(b.icmp_signed("<", b.load(idx_var), length), body_bb, after_bb)
        b.position_at_end(body_bb)
        value, value_t = self.load_element(b.gep(data, [b.load(idx_var)]), slice_type[1])
        self.assign(self.coerce(value, value_t, elem_type, node), elem_type, item_alloc)
        self.push_loop(step_bb, after_bb)
        for stmt in node.body:
            r = self.execute_statement(stmt)
            if r in ("RETURN", "BREAK", "CONTINUE"):
                break
        self.loop_stack.pop()
        if not self.builder.block.is_terminated:
            self.builder.branch(step_bb)
        b = self.builder
        b.position_at_end(step_bb)
        b.store(b.add(b.load(idx_var), I64(1)), idx_var)
        b.branch(cond_bb)
        b.position_at_end(after_bb)
        return None

    def block_bytes(self, ptr):
        """وضع الكشف: حجم الكتلة (بايتات) المسجَّل في رأسها."""
        b = self.builder
        return b.load(b.gep(self.mem_header(ptr), [I32(0), I32(6)]))

    def low_level_slot(self, container_val, container_type, idx_val, node):
        """موضع العنصر رقم idx في كتلة (مؤشر) أو شريحة، ونوع تخزينه."""
        b = self.builder
        unchecked = self._unchecked
        elem_t = container_type[1]
        elem_ty = get_llvm_type(elem_t)
        self._crossing = None
        if container_type[0] == "ptr":
            self.require_pointer(container_val, node)
            b = self.builder
            if self.debug_mem:
                # الكتلة مسجَّل حجمها: الفهرس خارجها خطأ تشغيل في وضع الكشف (ولا فحص في الوضع العادي)
                count = b.sdiv(self.block_bytes(container_val), self.sizeof(b, elem_ty))
                bad = b.or_(b.icmp_signed("<", idx_val, I64(0)), b.icmp_signed(">=", idx_val, count))
                # ذاكرة بلا رأس كشف (من C، أو من مخزن_ثابت): لا حجم مسجَّل يُفحص به
                bad = b.and_(bad, self.mem_tracked(self.mem_header(container_val)))
                self.emit_runtime_error_if(bad, node, "the index %lld is outside the block (it holds %lld items)", [idx_val, count])
                b = self.builder
            return b.gep(container_val, [idx_val]), elem_t
        data = b.load(b.gep(container_val, [I32(0), I32(0)]))
        length = b.load(b.gep(container_val, [I32(0), I32(1)]))
        if self.debug_mem:
            self.check_slice_owner(container_val, node)
            b = self.builder
        if not unchecked:
            bad = b.or_(b.icmp_signed("<", idx_val, I64(0)), b.icmp_signed(">=", idx_val, length))
            self.emit_runtime_error_if(bad, node, "the index %lld is outside the slice's bounds (its length is %lld)", [idx_val, length])
            b = self.builder
        return b.gep(data, [idx_val]), elem_t

    def check_slice_owner(self, slice_ptr, node):
        """وضع الكشف: شريحة أُخذت من كتلة حُرّرت (أو ساحة أُعيدت) لا تُستعمل."""
        b = self.builder
        owner = b.load(b.gep(slice_ptr, [I32(0), I32(2)]))
        check_bb = self.current_func.append_basic_block("slice_owner")
        after_bb = self.current_func.append_basic_block("slice_ok")
        b.cbranch(b.icmp_unsigned("!=", owner, ir.Constant(I8P, None)), check_bb, after_bb)
        b.position_at_end(check_bb)
        header = self.mem_header(owner)
        self.emit_runtime_error_if(
            self.mem_is_freed(header), node,
            "using a slice after its block was freed: " + self.mem_history_text().replace("the slot", "the block"),
            lambda: self.mem_lines(header),
        )
        self.builder.branch(after_bb)
        self.builder.position_at_end(after_bb)

    # ---------------------------------------------------------------- ن؟ (0.11.0، القسم 14.2)

    def opt_present(self, val, t):
        """i1: هل القيمة الاختيارية موجودة (ليست لاشيء)؟"""
        b, inner = self.builder, t[1]
        if inner == "error":        # error? (0.19.0): الصفر لاشيء
            return b.icmp_unsigned("!=", val, ir.Constant(val.type, 0))
        if inner == "str":
            return b.icmp_unsigned("!=", b.extract_value(val, 0), ir.Constant(I8P, None))
        if lang_types.is_pointer_like(inner):
            return b.icmp_unsigned("!=", val, ir.Constant(val.type, None))
        return b.extract_value(val, 0)

    def opt_value(self, val, t):
        """القيمة الداخلية (بعد الفحص). الهيكل والصف (0.14.0) يُعادان في موضع مؤقت: القيمة المركّبة مؤشر إلى موضعها."""
        if t[1] == "error":         # error? (0.19.0): القيمة هي الرقم نفسه
            return val
        if lang_types.is_pointer_like(t[1]):
            return val
        inner = self.builder.extract_value(val, 1)
        if self.is_aggregate(t[1]):
            slot = self.alloca(get_llvm_type(t[1]), name="opt_inner")
            self.builder.store(inner, slot)
            return slot
        return inner

    def opt_none(self, t):
        return self.STR_NULL if t[1] == "str" else ir.Constant(get_llvm_type(t), None)

    def opt_wrap(self, val, t):
        if t[1] == "error":         # error? (0.19.0): بلا غلاف
            return val
        if lang_types.is_pointer_like(t[1]):
            return val
        b = self.builder
        if self.is_aggregate(t[1]) and isinstance(val.type, ir.PointerType):
            val = b.load(val)                   # الهيكل والصف: قيمته من موضعه (0.14.0)
        return b.insert_value(b.insert_value(ir.Constant(get_llvm_type(t), None), I1(1), 0), val, 1)

    def numeric_cast(self, val, from_t, to_t, node, checked=True):
        """
        قيمة عددية من نوع إلى آخر (design-numerics القسمان 3أ و4): التوسيع لا يفشل؛ والتضييق بين الصحيحة يُفحص مداه
        (خطأ تشغيل) إلا checked=False فتُقطع البتات (الالتفاف)؛ والكسر إلى صحيح بتراً نحو الصفر بفحص المدى وNaN.
        """
        if from_t == to_t:
            return val
        b = self.builder
        fb, fs, ff = lang_types.NUMERIC_INFO[from_t]
        tb, ts, tf = lang_types.NUMERIC_INFO[to_t]
        target_ty = get_llvm_type(to_t)
        if ff and tf:
            if tb > fb:
                return b.fpext(val, target_ty)
            narrow = b.fptrunc(val, target_ty)
            if checked:
                inf = b.fcmp_unordered("==", b.call(self.extern("llvm.fabs.f32", ir.FunctionType(
                    ir.FloatType(), [ir.FloatType()])), [narrow]), ir.Constant(ir.FloatType(), float("inf")))
                finite = b.fcmp_ordered("!=", b.call(self.extern("llvm.fabs.f64", ir.FunctionType(
                    DOUBLE, [DOUBLE])), [val]), ir.Constant(DOUBLE, float("inf")))
                self.emit_runtime_error_if(b.and_(inf, finite), node,
                                           f"the value is larger than the range of '{type_to_arabic(to_t)}'")
            return narrow
        if tf:
            return (b.sitofp if fs else b.uitofp)(val, target_ty)
        if ff:
            low, high = lang_types.int_bounds(to_t)
            wide = b.fpext(val, DOUBLE) if fb == 32 else val
            if checked:
                # داخل المدى (وليس NaN): [low, high+1) بكسر64؛ وحدّاه قابلان للتمثيل بقوى اثنين
                inside = b.and_(b.fcmp_ordered(">=", wide, ir.Constant(DOUBLE, float(low))),
                                b.fcmp_ordered("<", wide, ir.Constant(DOUBLE, float(high) + 1.0)))
                self.emit_runtime_error_if(b.not_(inside), node,
                                           "cannot convert the fraction %s to an integer: outside the integer range, or not a number",
                                           lambda: [self.float_text(wide)])
                b = self.builder
            return (b.fptosi if ts else b.fptoui)(wide, target_ty)
        # صحيح إلى صحيح
        if widens(from_t, to_t):
            return (b.sext if fs else b.zext)(val, target_ty) if tb > fb else val
        if checked:
            low, high = lang_types.int_bounds(to_t)
            wide_ty = ir.IntType(max(fb, 64))
            wide = (b.sext if fs else b.zext)(val, wide_ty) if fb < 64 else val
            if fs:
                outside = b.or_(b.icmp_signed("<", wide, ir.Constant(wide_ty, max(low, -(1 << 63)))),
                                b.icmp_signed(">", wide, ir.Constant(wide_ty, min(high, (1 << 63) - 1))))
                message = f"the value %lld is outside the range of '{type_to_arabic(to_t)}' ({low} to {high})"
            else:
                outside = b.icmp_unsigned(">", wide, ir.Constant(wide_ty, high)) if high < (1 << 64) - 1 \
                    else ir.Constant(ir.IntType(1), 0)
                message = f"the value %llu is outside the range of '{type_to_arabic(to_t)}' ({low} to {high})"
            self.emit_runtime_error_if(outside, node, message, [wide])
            b = self.builder
        if tb < fb:
            return b.trunc(val, target_ty)
        if tb > fb:
            return (b.sext if fs else b.zext)(val, target_ty)
        return val

    def coerce(self, val, from_t, to_t, node=None):
        if from_t == to_t:
            return val
        if from_t in lang_types.NUMERIC_INFO and to_t in lang_types.NUMERIC_INFO:
            # التوسيع، أو (في الترحيل المؤقت) تضييق ضمني أجازه المحلل: بفحص المدى
            return self.numeric_cast(val, from_t, to_t, node)
        if lang_types.is_optional(to_t):
            if from_t == "none":
                return self.opt_none(to_t)
            if lang_types.is_optional(from_t):
                # عدد؟ إلى كسر؟: القيمة الموجودة تُحوَّل، ولاشيء يبقى لاشيء
                b = self.builder
                present = self.opt_present(val, from_t)
                converted = self.opt_wrap(self.coerce(self.opt_value(val, from_t), from_t[1], to_t[1], node), to_t)
                return b.select(present, converted, self.opt_none(to_t))
            return self.opt_wrap(self.coerce(val, from_t, to_t[1], node), to_t)
        if from_t == "int" and to_t == "float":
            return self.builder.sitofp(val, DOUBLE)
        if from_t == "none" and to_t == "str":
            return self.STR_NULL
        if from_t == "none" and to_t == "rawptr":
            return val
        if from_t == "none" and is_pointer(to_t):
            return ir.Constant(get_llvm_type(to_t), None)      # لاشيء: المؤشر الفارغ بنوع المؤشر
        if from_t == "str" and to_t == "none":
            return self.builder.extract_value(val, 0)
        if (isinstance(from_t, tuple) and isinstance(to_t, tuple) and from_t[0] == to_t[0] == "array"
                and is_sized(to_t[1]) and from_t[2] == to_t[2]):
            # مصفوفة أعداد إلى مصفوفة بحجم ثابت: عنصراً عنصراً، والكتابة تفحص المدى
            b = self.builder
            out = self.alloca(get_llvm_type(to_t), name="sized_array")
            for i in range(to_t[2]):
                item = self.value_from_slot(b.gep(val, [I32(0), I32(i)]), from_t[1])
                self.store_element(item, from_t[1], self.builder.gep(out, [I32(0), I32(i)]), to_t[1], node,
                                   unchecked=self._unchecked)
                b = self.builder
            return out
        raise self.error(
            f"cannot convert the type '{type_to_arabic(from_t)}' to '{type_to_arabic(to_t)}'", node,
        )

    def alloca(self, ty, name=""):
        return self.alloca_builder.alloca(ty, name=name)

    def sizeof(self, b, ty):
        ptr = b.gep(ir.Constant(ty.as_pointer(), None), [I32(1)])
        return b.ptrtoint(ptr, I64)

    def store_typed(self, val, vtype, ptr):
        """كتابة خام بلا مساس بالعدّادات: لهيكل أو مصفوفة مؤقتة (view) لا تملك ما فيها."""
        if self.is_aggregate(vtype):
            val = self.builder.load(val)
        self.builder.store(val, ptr)

    def load_typed(self, ptr, vtype):
        """قراءة خام مقابلة لـ store_typed: الهياكل والمصفوفات قيمتها موضعها، وغيرها يُحمَّل."""
        if self.is_aggregate(vtype):
            return ptr
        return self.builder.load(ptr)

    # ---------------------------------------------------------------- ملكية القيم المُدارة
    # دوال وقت التشغيل التي تخص العدّ المرجعي وحده (runtime_lib)؛ لا يطلبها شيء منذ الخطوة 4 من ترحيل 0.7.0
    RC_RUNTIME = frozenset({"rc_alloc", "rc_report_sites", "str_retain", "str_release", "str_free", "box_retain",
                            "str_assign", "str_drop", "str_grow", "str_move", "box_dead", "box_release", "str_check"})

    def forbid_rc(self, what):
        """
        MEEM_FORBID_RC=1: كل مدخل إلى آلية العدّ خطأ داخلي. الإثبات الآلي قبل حذفها (docs/migration-log.md): المجموعة
        كلها تُشغَّل به، فبرنامج أو دالة تعتمد على العدّ تُفشلها.
        """
        if os.environ.get("MEEM_FORBID_RC") == "1":
            raise CompilerError(f"the reference-counting machinery was used ({what}) and MEEM_FORBID_RC forbids it",
                                kind=PHASE_INTERNAL)

    def box_free_fn(self, t):
        """دالة إعادة قائمة أو قاموس من هذا النوع (انظر runtime_lib.build_box_free)."""
        key = ("free", box_free_key(self, t))
        if key not in self._rc_fns:
            build_box_free(self, key[1], f"_free_{len(self._rc_fns)}")
        return self._rc_fns[key]

    def assign(self, val, vtype, ptr):
        """دالة التخزين الواحدة في موضع قائم (متغير، حقل، عنصر، خانة): نسخ القيمة (لا عدّ منذ 0.7.0)."""
        return self.store_typed(val, vtype, ptr)

    def hot_call(self, fn, args):
        """
        نداء دالة تشغيل مشتركة صغيرة. داخل حلقة يُضمَّن جسمها في موضع النداء (LLVM، بسمة على النداء نفسه):
        الحلقات حيث يُصرف الزمن؛ وخارجها يبقى نداءً فيبقى الكود المولَّد صغيراً وزمن ترجمته قصيراً.
        """
        if self.loop_stack:
            self.needs_inliner = True
            return self.builder.call(fn, args, attrs=("alwaysinline",))
        return self.builder.call(fn, args)

    def init_slot(self, val, vtype, ptr):
        """التخزين في موضع جديد لا قيمة سابقة فيه (عنصر أُلحق بقائمة، خانة جديد())."""
        self.store_typed(val, vtype, ptr)

    def has_dangerous_call(self, node):
        """
        هل في التعبير استدعاء قد يزيل قيمة من موضعها أثناء الجملة (دالة مستخدم أو خارجية، أو مدمجة
        تحذف أو تحرر)؟ عندها تُمسك القيم المقروءة من مواضع غير محلية حتى نهاية الجملة.
        """
        if isinstance(node, (list, tuple)):
            return any(self.has_dangerous_call(item) for item in node)
        if not isinstance(node, ASTNode):
            return False
        # الجواب يُحفظ على العقدة: الاسم يُحل في نطاق موضعها، وهو ثابت لها
        known = node.__dict__.get("rc_dangerous")
        if known is not None:
            return known
        dangerous = False
        if isinstance(node, FuncCallNode):
            builtin = resolve_builtin(node.name, self.symbol_table)
            if builtin is None:
                dangerous = not self.symbol_table.contains_struct(node.name)
            else:
                dangerous = builtin.releases
        if not dangerous:
            dangerous = any(self.has_dangerous_call(value) for key, value in node.__dict__.items()
                            if key != "read_for" and isinstance(value, (ASTNode, list, tuple)))
        node.rc_dangerous = dangerous
        return dangerous

    def is_user_function(self, name):
        """دالة معرَّفة بلغة ميم (لا مدمجة، ولا منشئ هيكل، ولا دالة C خارجية)."""
        if resolve_builtin(name, self.symbol_table) is not None or not self.symbol_table.contains_function(name):
            return False
        return not self.symbol_table.get_function(name).get("extern")

    def value_from_slot(self, ptr, vtype, name=""):
        if self.is_aggregate(vtype):
            return ptr
        if name:
            return self.builder.load(ptr, name=name)
        return self.builder.load(ptr)

    def load_for_call(self, val, vtype):
        """قيمة جاهزة للتمرير بالقيمة إلى دالة مساعدة."""
        if self.is_aggregate(vtype):
            return self.builder.load(val)
        return val

    @property
    def in_function(self):
        return self.current_func is not self.main_func

    def new_var_slot(self, llvm_ty, name):
        """موضع تخزين لمتغير مسمّى: متغير LLVM عام في البرنامج الرئيسي (كي تراه الدوال)،
        و alloca محلية داخل الدوال."""
        if self.in_function:
            slot = self.alloca(llvm_ty, name=name)
            # تهيئة صفرية عند دخول الدالة: متغير لم يُسند له بعد لا يكشف محتوى المكدس
            self.alloca_builder.store(ir.Constant(llvm_ty, None), slot)
            return slot
        gvar = ir.GlobalVariable(self.module, llvm_ty, name=self.module.get_unique_name(f"g_{name}"))
        gvar.linkage = "internal"
        gvar.initializer = ir.Constant(llvm_ty, None)
        return gvar

    def has_assign_target(self, name):
        """هل الإسناد إلى هذا الاسم يعدّل متغيراً موجوداً؟ (داخل الدوال: المحلي أو المصرّح بـ 'global' فقط)"""
        if self.in_function:
            return self.symbol_table.contains_locally(name)
        return self.symbol_table.contains(name)

    def register_struct(self, node):
        """
        يسجّل هيكلاً من تعليق المحلل على تعريفه (أسماء الحقول وأنواعها) ويعلن نوع LLVM المسمّى له.
        تعريف بلا تعليق: هيكل بحقول بلا أنواع لم يُنشأ قط، فلا قيمة منه في البرنامج.
        """
        # مع الهيكل تُسجَّل كل هياكل البرنامج المعروفة: حقل قد يذكر هيكلاً معرَّفاً بعد هذا
        for name, layout in getattr(node, "sem_struct_table", {}).items():
            if name not in self.structs:
                self.structs[name] = layout
        packed = getattr(node, "sem_c_structs", {})
        for name in list(self.structs):
            llvm_ty = STRUCT_LLVM_TYPES[name]
            if llvm_ty.is_opaque:
                # هيكل_سي: حقول LLVM بترتيبها ومحاذاة المنصة هي تخطيط C نفسه؛ والمعبّأ بلا حشو
                llvm_ty.packed = packed.get(name, False)
                llvm_ty.set_body(*[get_llvm_type(t) for t in self.structs[name][1]])

    def build_struct(self, node, name, b):
        """
        يبني قيمة هيكل من وسائط الإنشاء. name اسم التعريف الذي منه أسماء الحقول وقيمها الافتراضية
        (وللهيكل المعمَّم هو القالب)، وأنواع الحقول من نوع النسخة الذي علّقه المحلل على موضع الإنشاء.
        """
        struct_fields, defining_table = self.symbol_table.get_struct(name)
        evaluated_args = self.eval_all(node.args)
        if len(evaluated_args) > len(struct_fields):
            raise self.error(
                f"the struct '{name}' has only {len(struct_fields)} fields, got {len(evaluated_args)}",
                node, length=len(name),
            )
        struct_type_info = self.sem(node)
        field_types = self.struct_layout(struct_type_info)[1]
        struct_ptr = self.alloca(get_llvm_type(struct_type_info), name=f"struct_{name}")
        # لكل حقل: الوسيط الذي يملؤه (بالترتيب أو بالاسم، كما ربطها المحلل) أو قيمته الافتراضية
        field_args = node.sem_field_args
        for idx, field in enumerate(struct_fields):
            if field_args[idx] is not None:
                f_val, f_type = evaluated_args[field_args[idx]]
            elif field.default is not None:
                # (هيكل معرّف داخل دالة: نطاق تعريفه هو نطاق نسخة الدالة الجارية)
                here = self.symbol_table
                if defining_table.parent is self.root_table:
                    self.symbol_table = defining_table
                try:
                    f_val, f_type = self.eval_expr(field.default)
                finally:
                    self.symbol_table = here
            elif lang_types.is_optional(field_types[idx]):
                f_val, f_type = self.opt_none(field_types[idx]), field_types[idx]    # ن؟ يبدأ لاشيء
            else:
                # الحقل بلا قيمة ولا افتراضي يرفضه المحلل الدلالي (منذ 0.8.0 لا ملء بالصفر)
                raise self.error(f"the field '{field.name}' has no value", node, kind=PHASE_INTERNAL)
            if is_sized(field_types[idx]):
                self.store_element(f_val, f_type, b.gep(struct_ptr, [I32(0), I32(idx)]), field_types[idx], node)
                b = self.builder
                continue
            f_val = self.coerce(f_val, f_type, field_types[idx], node)
            self.store_typed(f_val, field_types[idx], b.gep(struct_ptr, [I32(0), I32(idx)]))
        return struct_ptr, struct_type_info

    def register_tuples(self):
        """الصفوف (0.14.0) هياكل بلا تعريف في البرنامج: تُسجَّل من سجل المحلل (lang_types.TUPLES) قبل التوليد."""
        for name, layout in lang_types.TUPLES.items():
            self.structs.setdefault(name, layout)
            llvm_ty = STRUCT_LLVM_TYPES[name]
            if llvm_ty.is_opaque:
                llvm_ty.set_body(*[get_llvm_type(t) for t in layout[1]])

    def eval_tuple(self, node):
        """قيمة صف (ا, ب): موضع بنوع الصف، وكل عنصر في حقله بنوعه (كإنشاء الهيكل بالترتيب)."""
        tuple_type = self.sem(node)
        field_types = self.struct_layout(tuple_type)[1]
        slot = self.alloca(get_llvm_type(tuple_type), name="tuple")
        for idx, ((value, vtype), ftype) in enumerate(zip(self.eval_all(node.elements), field_types)):
            b = self.builder
            if is_sized(ftype):
                self.store_element(value, vtype, b.gep(slot, [I32(0), I32(idx)]), ftype, node)
                continue
            value = self.coerce(value, vtype, ftype, node)
            self.store_typed(value, ftype, self.builder.gep(slot, [I32(0), I32(idx)]))
        return slot, tuple_type

    def struct_layout(self, struct_type):
        """(أسماء الحقول، أنواعها) لنوع هيكل، من سجل الهياكل."""
        return self.structs[struct_type[1]]

    def sem(self, node, attr="sem_type"):
        """نوع علّقه المحلل الدلالي على العقدة."""
        t = getattr(node, attr, _MISSING)
        if t is _MISSING:
            raise self.error(
                f"the node '{type(node).__name__}' has no type from the semantic analyzer ({attr})", node, kind=PHASE_INTERNAL,
            )
        return t

    def materialize(self, val, vtype):
        """ينسخ قيمة مركّبة (هيكل/مصفوفة) إلى موضع مؤقت مستقل عن الحاوية التي أُخذت منها."""
        if not self.is_aggregate(vtype):
            return val
        tmp = self.alloca(get_llvm_type(vtype), name="arg_copy")
        self.builder.store(self.builder.load(val), tmp)
        return tmp

    def eval_all(self, nodes):
        """
        يقيّم عدة تعابير بالترتيب (وسائط، عناصر قائمة...). القيمة المركّبة تُمثَّل بمؤشر إلى موضعها،
        وقد يكون داخل مخزن قائمة أو قاموس؛ فإن كان في التعابير التالية استدعاء (قد يكبّر الحاوية
        فيتحرك مخزنها) ننسخها الآن، كي لا نقرأ لاحقاً من ذاكرة محرَّرة.
        """
        results = []
        for i, node in enumerate(nodes):
            val, vtype = self.eval_expr(node)
            if self.is_aggregate(vtype) and contains_call(nodes[i + 1:]):
                val = self.materialize(val, vtype)
            results.append((val, vtype))
        return results

    # ===================================================================
    #  القوائم والقواميس والمصفوفات الحرفية: نوعها (ومنه نوع عناصرها) هو ما علّقه المحلل الدلالي
    #  ([] و {} بلا عناصر، أعداد حيث يُنتظر كسر، قائمة حرفية حيث تُنتظر مصفوفة)
    # ===================================================================

    def build_literal(self, node):
        literal_type = self.sem(node)
        if literal_type[0] == "array":
            return self.build_array(node, literal_type)
        if literal_type[0] == "list":
            return self.build_list(node, literal_type)
        return self.build_dict(node, literal_type)

    def build_array(self, node, array_type):
        base_type = array_type[1]
        elements = self.eval_all(node.elements)
        arr_llvm_ty = ir.ArrayType(get_llvm_type(base_type), len(elements))
        arr_ptr = self.alloca(arr_llvm_ty, name="static_arr")
        for idx, (e_val, e_type) in enumerate(elements):
            e_val = self.coerce(e_val, e_type, base_type, node)
            e_ptr = self.builder.gep(arr_ptr, [I32(0), I32(idx)])
            self.store_typed(e_val, base_type, e_ptr)
        return arr_ptr, array_type

    def build_list(self, node, list_type):
        base_type = list_type[1]
        elements = self.eval_all(node.elements)
        count = len(elements)
        elem_llvm_ty = get_llvm_type(base_type)
        b = self.builder

        # الرأس على الكومة: القائمة قيمة مرجعية تبقى صالحة بعد انتهاء الدالة التي أنشأتها
        list_ptr, typed_mem = emit_new_list(self, b, elem_llvm_ty, I32(max(4, count)))
        for idx, (e_val, e_type) in enumerate(elements):
            e_val = self.coerce(e_val, e_type, base_type, node)
            e_ptr = self.builder.gep(typed_mem, [I32(idx)])
            self.init_slot(e_val, base_type, e_ptr)
        self.builder.store(I32(count), self.builder.gep(list_ptr, [I32(0), I32(1)]))
        return list_ptr, list_type

    def build_dict(self, node, dict_type):
        flat_nodes = [e for pair in zip(node.keys, node.values) for e in pair]
        flat = self.eval_all(flat_nodes)
        rt = self.dict_runtime(dict_type[1], dict_type[2], node)
        hdr = self.alloc_call(self.builder, rt["new"], [])
        for (k_val, k_type), (v_val, v_type) in zip(flat[0::2], flat[1::2]):
            self.dict_set(hdr, dict_type, k_val, k_type, v_val, v_type, node)
        return hdr, dict_type

    def declare_var(self, name, val, vtype, is_const=False):
        slot = self.new_var_slot(get_llvm_type(vtype), name)
        self.assign(val, vtype, slot)       # الجملة قد تتكرر (حلقة): في الموضع قيمة الدورة السابقة
        self.symbol_table.set(name, slot, vtype, is_const=is_const)
        return slot

    def lookup_var(self, name, node):
        home = getattr(node, "sem_module", None)
        if home is not None:            # ثابت من وحدة مستوردة: يعيش في نطاقها الأعلى (علّقه المحلل)
            return self.module_tables[home].get(name)
        if not self.symbol_table.contains(name):
            names = []
            scope = self.symbol_table
            while scope is not None:
                names.extend(scope.symbols.keys())
                scope = scope.parent
            raise self.error(
                f"the variable '{name}' is not defined", node,
                hint=did_you_mean(name, names), length=len(name),
            )
        return self.symbol_table.get(name)

    def param_llvm_type(self, t):
        if self.is_aggregate(t):
            return get_llvm_type(t).as_pointer()
        return get_llvm_type(t)

    # ===================================================================
    #  نصوص مساعدة (منطقي / رمز / طول)
    # ===================================================================

    def get_bool_str_ptr(self, bool_val):
        t_ptr = self.string_pool.get_global_string_ptr(self.builder, "true")
        f_ptr = self.string_pool.get_global_string_ptr(self.builder, "false")
        return self.builder.select(bool_val, t_ptr, f_ptr)

    def str_literal(self, text):
        """
        قيمة نص حرفيّة: في الصورة برأس نص خالد { الطول، عدّاد لا يبلغ الصفر } قبل البايتات.
        (string_pool لنصوص C الداخلية: صيغ الطباعة والرسائل؛ ليست قيماً في اللغة.)
        """
        literal = self._str_literals.get(text)
        if literal is None:
            # بايتات ثابتة منتهية بصفر، والقيمة { البايتات، طولها، لاشيء }: النص الحرفيّ لا يُلحق به ولا يُحرَّر
            encoded = text.encode("utf-8")
            body_ty = ir.ArrayType(I8, len(encoded) + 1)
            body = ir.GlobalVariable(self.module, body_ty, name=f"str_lit_{len(self._str_literals)}")
            body.linkage = "internal"
            body.global_constant = True
            body.initializer = ir.Constant(body_ty, bytearray(encoded + b"\0"))
            literal = self._str_literals[text] = ir.Constant(STR_TYPE, [
                body.gep([I32(0), I32(0)]), I64(len(encoded)), ir.Constant(I8P, None)])
        return literal

    def rc_debug_globals(self):
        """
        وضع الكشف (--debug-mem): سطر الجملة الجارية وملفها، يُسجَّلان عند كل جملة، وبهما تُنسب الكتل التي تُحجز
        أثناءها في تقرير الكاشف.
        """
        if self._rc_debug is None:
            self._rc_debug = {"line": self.thread_state("_rc_line", I32), "file": self.thread_state("_rc_file", I8P)}
        return self._rc_debug

    def get_char_str_ptr(self, char_code_point):
        self.str_counter += 1
        buf_type = ir.ArrayType(I8, 8)
        buf_var = self.alloca(buf_type, name=f"char_buf_{self.str_counter}")
        buf_ptr = self.builder.gep(buf_var, [I32(0), I32(0)])
        self.builder.call(self.utf8_encode_fn, [char_code_point, buf_ptr])
        return buf_ptr

    def get_utf8_len_fn(self):
        """طول النص بعدد الأحرف (وليس البايتات) — مهم للنصوص العربية."""
        return self.runtime("utf8_len")

    def float_text(self, val, t="float"):
        """نص الكسر بأقصر تمثيل يعود للقيمة نفسها بنوعه (انظر runtime_lib._fmt_double)."""
        buf = self.alloca(ir.ArrayType(I8, FLOAT_TEXT_SIZE), name="float_text")
        ptr = self.builder.gep(buf, [I32(0), I32(0)])
        if t == "f32":
            self.builder.call(self.runtime("fmt_float32"), [self.builder.fpext(val, DOUBLE), ptr])
        else:
            self.builder.call(self.runtime("fmt_double"), [val, ptr])
        return ptr

    def wide_int(self, val, t):
        """(قيمة i64، طبيعي؟) لطباعة صحيح بأي عرض: بإشارة يُمدَّد بإشارته، والطبيعي بأصفار ويُطبع %llu."""
        bits, signed, _ = lang_types.NUMERIC_INFO[t]
        if bits < 64:
            val = (self.builder.sext if signed else self.builder.zext)(val, I64)
        return val, not signed

    def printable_str(self, val):
        """
        (بايتات النص، طولها) للطباعة والدمج: النص لاشيء يُعرض «لاشيء» (بدل ما تطبعه مكتبة C لمؤشر فارغ).
        """
        self.check_str_live(val, None)
        b = self.builder
        none_text = self.string_pool.get_global_string_ptr(b, "nil")
        data = b.extract_value(val, 0)
        missing = b.icmp_unsigned("==", data, ir.Constant(I8P, None))
        return (b.select(missing, none_text, data),
                b.select(missing, I64(len("nil".encode("utf-8"))), b.extract_value(val, 1)))

    def text_pieces(self, parts, node):
        """
        قطع نص مدموج من قيم مفردة: قائمة (مؤشر البايتات، طولها i64) بترتيبها، ومجموع الأطوال. القطع تُنسخ
        بـ memcpy (لا snprintf: آلة printf تكلّف أضعاف النسخ، وهي في musl أبطأ بمراتب؛ docs/performance.md).
        النص طوله من رأسه، والعدد الصحيح يُكتب في مخزن على المكدس، والباقي نصوص قصيرة تُقاس بـ strlen.
        """
        b = self.builder
        strlen = self.extern("strlen", ir.FunctionType(I64, [I8P]))
        pieces = []
        for val, vtype in parts:
            if vtype == "str":
                pieces.append(self.printable_str(val))
            elif lang_types.is_integer(vtype) and lang_types.NUMERIC_INFO[vtype][1]:
                buf = b.bitcast(self.alloca(ir.ArrayType(I8, 24), name="int_text"), I8P)
                pieces.append((buf, b.call(self.runtime("int_text"), [self.wide_int(val, vtype)[0], buf])))
            elif lang_types.is_integer(vtype):
                buf = b.bitcast(self.alloca(ir.ArrayType(I8, 24), name="uint_text"), I8P)
                n = b.call(self.snprintf, [buf, I64(24), self.string_pool.get_global_string_ptr(b, "%llu"),
                                           self.wide_int(val, vtype)[0]])
                pieces.append((buf, b.sext(n, I64)))
            elif vtype in ("float", "f32", "bool", "char", "none"):
                text = (self.float_text(val, vtype) if vtype in ("float", "f32") else self.get_bool_str_ptr(val) if vtype == "bool"
                        else self.get_char_str_ptr(val) if vtype == "char"
                        else self.string_pool.get_global_string_ptr(b, "nil"))
                pieces.append((text, b.call(strlen, [text])))
            elif vtype == "error":
                from . import error_context
                pieces.append(error_context.runtime(self).format(val))       # نص(خ) كما تطبعه اطبع (0.11.0)
            elif lang_types.is_enum(vtype):
                text = b.call(self.enum_name_fn(vtype[1]), [val])
                pieces.append((text, b.call(strlen, [text])))
            else:
                raise self.error(f"the type '{type_to_arabic(vtype)}' cannot be joined with strings", node)
        total = I64(0)
        for _text, length in pieces:
            total = b.add(total, length)
        return pieces, total

    def write_pieces(self, target, pieces):
        """ينسخ القطع متتابعة ابتداءً من target ويكتب الصفر المنهي بعدها."""
        b = self.builder
        memcpy = self.extern("memcpy", ir.FunctionType(I8P, [I8P, I8P, I64]))
        at = target
        for text, length in pieces:
            b.call(memcpy, [at, text, length])
            at = b.gep(at, [length])
        b.store(I8(0), at)

    def emit_to_string(self, parts, node):
        """يدمج قيماً مفردة (قيمة، نوع) في نص جديد على الكومة."""
        pieces, total = self.text_pieces(parts, node)
        buf_ptr = self.alloc_call(self.builder, self.runtime("str_alloc"), [total])
        self.write_pieces(buf_ptr, pieces)
        return make_str(self.builder, buf_ptr, total, self.builder.gep(buf_ptr, [I64(-STR_BUF_HEAD)]))

    # ===================================================================
    #  الإدخال وتحويل النصوص إلى أعداد
    # ===================================================================

    # حالة وقت التشغيل التي تكون «لكل خيط» حين يأتي التزامن (docs/design-concurrency.md القسمان 6.1 و9.5، العمل 3):
    # تُصنع كلها بـ thread_state وحدها. وهي في 1.0 متغيرات عامة كما كانت (لا تغيير في السلوك ولا الكلفة)؛ والتحويل
    # إلى thread_local في الملف المبني و pthread_getspecific في التشغيل المباشر (6.2) في هذه الدالة وحدها.
    THREAD_STATE = ("_user_site", "_rc_line", "_rc_file", "_copy_depth", "_copy_line", "_copy_col", "_copy_src",
                    "_copy_file", "_print_stack", "_meem_error_ring", "_meem_error_next", "_meem_random_state",
                    "_meem_random_seeded", "_meem_stack_low", "_mem_call_site")

    def thread_state(self, name, ty, initializer=None):
        """متغير من حالة وقت التشغيل (THREAD_STATE) يُصنع عند أول طلب، بقيمة أولى صفرية إن لم تُعطَ."""
        if name not in self.THREAD_STATE:
            raise ValueError(f"a runtime state not registered in THREAD_STATE: {name}")
        existing = self._thread_state.get(name)
        if existing is None:
            existing = self._thread_state[name] = ir.GlobalVariable(self.module, ty, name=name)
            existing.linkage = "internal"
            existing.initializer = ir.Constant(ty, None) if initializer is None else initializer
        return existing

    def extern(self, name, fn_type):
        """
        يصرّح عن دالة C خارجية عند أول حاجة إليها. وإن صُرّح بالرمز قبلُ بتوقيع آخر (تصريح المستخدم بـ«خارجي» يسبق
        حاجة المجمّع، كـ pthread_create في دالة بدء الملف المبني): يرجع الدالة نفسها محوَّلة إلى التوقيع المطلوب، كما يفعل
        call_extern في الاتجاه الآخر.
        """
        declared = self._externs.get(name) or next((f for f in self.module.functions if f.name == name), None)
        if declared is None:
            declared = self._externs[name] = ir.Function(self.module, fn_type, name=name)
        if declared.function_type != fn_type:
            return CastFunction(fn_type.as_pointer(), declared.bitcast(fn_type.as_pointer()).constant)
        return declared

    def extern_global(self, name, ty):
        """متغير عام من مكتبة C (stdout، stdin) يُصرَّح به عند أول حاجة."""
        key = ("global", name)
        if key not in self._externs:
            self._externs[key] = ir.GlobalVariable(self.module, ty, name=name)
        return self._externs[key]

    def uses_program_args(self):
        return self._program_args is not None

    def program_args_globals(self):
        """
        (عدد وسائط البرنامج i32، مصفوفتها i8**) لـ نظام.وسائط(). الملف المبني يملؤهما في دالة البدء من argv؛
        والتشغيل المباشر يكتبهما المجمّع قبل التنفيذ (compile_and_run). يُنشآن عند أول طلب.
        """
        if self._program_args is None:
            argc = ir.GlobalVariable(self.module, I32, name="_meem_argc")
            argc.initializer = I32(0)
            argv = ir.GlobalVariable(self.module, I8P.as_pointer(), name="_meem_argv")
            argv.initializer = ir.Constant(I8P.as_pointer(), None)
            self._program_args = (argc, argv)
        return self._program_args

    def allocators(self):
        """وقت تشغيل المخصصات (allocators.py): حالات النظام والافتراضي ودوال الحجز والتحرير، عند أول حاجة."""
        if self._allocators is None:
            self._allocators = allocators.AllocatorRuntime(self)
        return self._allocators

    def runtime(self, name):
        """دالة مساعدة من runtime_lib تُولَّد عند أول طلب."""
        if name in self.RC_RUNTIME:
            self.forbid_rc(name)
        if name not in self._runtime_fns:
            self._runtime_fns[name] = RUNTIME_BUILDERS[name](self)
        return self._runtime_fns[name]

    def copy_fn(self, t):
        """دالة النسخ العميق لنوع (انظر runtime_lib.build_copy_fn)."""
        if t not in self._copy_fns:
            build_copy_fn(self, t, f"_copy_{len(self._copy_fns)}")
        return self._copy_fns[t]

    def copy_depth_var(self):
        """عدّاد عمق النسخ الجاري، ومعه موضع استدعاء نسخ() لرسالة الخطأ."""
        if self._copy_globals is None:
            gvar = self.thread_state
            self._copy_globals = {
                "depth": gvar("_copy_depth", I64), "line": gvar("_copy_line", I32),
                "col": gvar("_copy_col", I32), "src": gvar("_copy_src", I8P), "file": gvar("_copy_file", I8P),
            }
        return self._copy_globals["depth"]

    def emit_copy_cycle_error(self, b):
        g = self._copy_globals
        text, ident = self.runtime_text(f"a cyclic structure is not copied (a container holding itself, or nesting deeper than {self.max_copy_depth} levels)")
        message = self.string_pool.get_global_string_ptr(b, text)
        b.call(self.get_runtime_fail_fn(),
               [b.load(g["line"]), b.load(g["col"]), message, b.load(g["src"]), b.load(g["file"]), I1(0),
                self.ident_ptr(ident, b)])
        b.unreachable()

    def emit_deep_copy(self, val, t, node):
        """نسخ(قيمة): نسخة عميقة مستقلة. يسجّل موضع الاستدعاء لرسالة البنية الدائرية."""
        b = self.builder
        self.copy_depth_var()
        g = self._copy_globals
        line = getattr(node, "line", 0)
        b.store(I32(line), g["line"])
        b.store(self.file_ptr(b), g["file"])
        b.store(I32(getattr(node, "column", 0)), g["col"])
        source = None
        if 1 <= line <= len(self.source_lines):
            source = self.source_lines[line - 1]
            if len(source) > MAX_SNIPPET_WIDTH:
                source = source[:MAX_SNIPPET_WIDTH] + "…"
        b.store(self.string_pool.get_global_string_ptr(b, source) if source is not None
                else ir.Constant(I8P, None), g["src"])
        b.store(I64(0), g["depth"])
        if self.is_aggregate(t):
            tmp = self.alloca(get_llvm_type(t), name="copy_tmp")
            if needs_deep_copy(self, t):
                self.alloc_call(b, self.copy_fn(t), [val, tmp])
            else:
                b.store(b.load(val), tmp)
            return tmp
        return self.alloc_call(b, self.copy_fn(t), [val])

    def concat_part(self, part):
        """
        قيمة جزء في دمج نصوص: نص(قيمة مفردة) يُكتب في الدمج مباشرة (عدد، كسر، منطقي، رمز، لاشيء)، بلا مخزن
        مؤقت لا يُحرَّر (منذ 0.7.0 لا عدّ يعيده).
        """
        if (isinstance(part, FuncCallNode) and len(part.args) == 1 and part.qualifier is None
                and resolve_builtin(part.name, self.symbol_table) is BUILTINS.get("str")
                and getattr(part.args[0], "sem_type", None) in ("int", "float", "bool", "char", "none")):
            return self.eval_expr(part.args[0])
        return self.eval_expr(part)

    def concat_parts(self, node):
        """
        أجزاء تعبير دمج نصوص بترتيب تقييمها، أو None إن لم يكن التعبير دمجاً: '+' على نصين (BinaryOpNode علّق
        المحلل نوعه نصاً). سلسلة ا + ب + ج تُبسط إلى أجزائها الثلاثة، فتُبنى في نص واحد.
        """
        if isinstance(node, BinaryOpNode) and node.op == "+" and getattr(node, "sem_type", None) == "str":
            parts = []
            for side in (node.left, node.right):
                inner = self.concat_parts(side) if isinstance(side, BinaryOpNode) else None
                parts.extend(inner if inner is not None else [side])
            return parts
        return None

    def append_in_place(self, node):
        """
        ن = ن + ذيل  لمتغير نصي قائم: الذيل يُكتب في نهاية نص المتغير نفسه إن لم يحمله غيره (انظر
        runtime_lib._build_str_grow)، فحلقة تبني نصاً بالإلحاق خطّية لا تربيعية. الناتج هو نفسه في كل حال.
        لا يُطبَّق إن ذُكر المتغير في الذيل، أو إن كان في الذيل استدعاء قد يسند إلى المتغير (فالقيمة التي
        يُلحق بها هي قيمته قبل تقييم الذيل). يرجع صواب إن وُلّدت الجملة.
        """
        parts = self.concat_parts(node.value_expr)
        if parts is None or len(parts) < 2:
            return False
        first, rest = parts[0], parts[1:]
        name = node.var_name
        if not (isinstance(first, VarNode) and first.name == name and self.sem(node, "sem_var_type") == "str"):
            return False
        return self.emit_append(first, rest, node)

    def emit_append(self, first, rest, node):
        """
        يلحق الأجزاء rest بنص المتغير first في مكانه (للإسناد ن = ن + ذيل وللمركّب ن += ذيل). يرجع خطاء دون
        توليد شيء إن لم تتحقق شروط append_in_place، وعلى المستدعي عندها المسار العام.
        """
        name = first.name
        if getattr(first, "sem_module", None) is not None or not self.has_assign_target(name):
            return False
        info = self.symbol_table.get(name)
        if info["type"] != "str" or info.get("is_const", False):
            return False

        def mentions(tree):
            if isinstance(tree, VarNode):
                return tree.name == name
            if isinstance(tree, (list, tuple)):
                return any(mentions(item) for item in tree)
            if isinstance(tree, ASTNode):
                return any(mentions(value) for value in vars(tree).values()
                           if isinstance(value, (ASTNode, list, tuple)))
            return False

        if mentions(rest) or (self.has_dangerous_call(rest) and not self.is_private_local(first)):
            return False
        self.with_temps(rest, node, lambda: self._append_parts(rest, info, node))
        return True

    def _append_parts(self, rest, info, node):
        parts = [self.concat_part(part) for part in rest]
        pieces, tail = self.text_pieces(parts, node)
        b = self.builder
        current = b.load(info["ptr"])
        current = b.select(b.icmp_unsigned("==", b.extract_value(current, 0), ir.Constant(I8P, None)),
                           self.str_literal(""), current)      # لاشيء يُلحق به كنص فارغ (كما في +)
        start = b.extract_value(current, 1)
        longer = self.alloc_call(b, self.runtime("str_append"), [current, tail])
        data = b.extract_value(longer, 0)
        self.write_pieces(b.gep(data, [start]), pieces)
        b.store(longer, info["ptr"])

    def non_null_str(self, val):
        """نص آمن للتمرير لدوال C: المؤشر الفارغ (لاشيء) يُعامل كنص فارغ."""
        b = self.builder
        empty = self.string_pool.get_global_string_ptr(b, "")
        return b.select(b.icmp_unsigned("==", val, ir.Constant(I8P, None)), empty, val)

    def get_read_line_fn(self):
        """يقرأ سطراً من الإدخال القياسي (دون محرف نهاية السطر) في نص جديد على الكومة؛ ولاشيء عند نهاية الدخل."""
        if self._read_line_fn is not None:
            return self._read_line_fn
        getchar = self.extern("getchar", ir.FunctionType(I32, []))
        fn = ir.Function(self.module, ir.FunctionType(I8P, [I8P]), name="_read_line")
        self.alloc_ctx_params[fn] = fn.args[0]          # النص من سياق حجز المستدعي (اقرأ(م))
        b = ir.IRBuilder(fn.append_basic_block("entry"))
        buf_slot = b.alloca(I8P)
        cap_slot = b.alloca(I64)
        len_slot = b.alloca(I64)
        b.store(b.call(self.malloc_fn, [I64(64)]), buf_slot)
        b.store(I64(64), cap_slot)
        b.store(I64(0), len_slot)
        loop_bb = fn.append_basic_block("loop")
        keep_bb = fn.append_basic_block("keep")
        grow_bb = fn.append_basic_block("grow")
        put_bb = fn.append_basic_block("put")
        done_bb = fn.append_basic_block("done")
        b.branch(loop_bb)

        eof_bb = fn.append_basic_block("eof")
        nothing_bb = fn.append_basic_block("nothing")
        b.position_at_end(loop_bb)
        ch = b.call(getchar, [])
        newline_bb = fn.append_basic_block("not_eof")
        b.cbranch(b.icmp_signed("==", ch, I32(-1)), eof_bb, newline_bb)
        b.position_at_end(newline_bb)
        b.cbranch(b.icmp_signed("==", ch, I32(10)), done_bb, keep_bb)

        # نهاية الدخل ولم يُقرأ شيء: لاشيء (منذ 0.11.0؛ كان نصاً فارغاً لا يُفرَّق من سطر فارغ)
        b.position_at_end(eof_bb)
        b.cbranch(b.icmp_signed("==", b.load(len_slot), I64(0)), nothing_bb, done_bb)
        b.position_at_end(nothing_bb)
        b.call(self.extern("free", ir.FunctionType(VOID, [I8P])), [b.load(buf_slot)])
        b.ret(ir.Constant(I8P, None))

        # نتجاهل \r كي تعمل ملفات الإدخال بنهايات أسطر ويندوز
        b.position_at_end(keep_bb)
        length = b.load(len_slot)
        need_grow = b.icmp_signed(">=", b.add(length, I64(1)), b.load(cap_slot))
        after_cr_bb = fn.append_basic_block("not_cr")
        b.cbranch(b.icmp_signed("==", ch, I32(13)), loop_bb, after_cr_bb)
        b.position_at_end(after_cr_bb)
        b.cbranch(need_grow, grow_bb, put_bb)

        b.position_at_end(grow_bb)
        new_cap = b.mul(b.load(cap_slot), I64(2))
        b.store(b.call(self.realloc_fn, [b.load(buf_slot), new_cap]), buf_slot)
        b.store(new_cap, cap_slot)
        b.branch(put_bb)

        b.position_at_end(put_bb)
        b.store(b.trunc(ch, I8), b.gep(b.load(buf_slot), [length]))
        b.store(b.add(length, I64(1)), len_slot)
        b.branch(loop_bb)

        b.position_at_end(done_bb)
        # المخزن المؤقت يُنسخ إلى نص للغة (برأسه) ثم يُعاد
        buf = b.load(buf_slot)
        length = b.load(len_slot)
        text = self.alloc_call(b, self.runtime("str_alloc"), [length])
        b.call(self.extern("memcpy", ir.FunctionType(I8P, [I8P, I8P, I64])), [text, buf, length])
        b.call(self.extern("free", ir.FunctionType(VOID, [I8P])), [buf])
        b.ret(text)
        self._read_line_fn = fn
        return fn

    def emit_parse_number(self, str_val, target, node):
        """
        يحوّل نصاً إلى عدد/كسر وقت التشغيل: قيمة !عدد أو !كسر (docs/errors-design.md): خطأ.صيغة_خاطئة لنص ليس رقماً،
        وخطأ.خارج_المدى لرقم لا يتسع. النص لاشيء خطأ برمجة: خطأ تشغيل.
        """
        invalid, out_of_range = I32(lang_types.error_code("InvalidFormat")), I32(lang_types.error_code("OutOfRange"))
        text, size = self.require_str(str_val, node)
        b = self.builder
        # الأرقام الهندية (٠–٩) تُقبل كالغربية؛ رسائل الخطأ تعرض النص كما كتبه صاحبه. الناتج نص C منتهٍ بصفر:
        # البايتات نفسها، أو نسخة تُعاد بعد القراءة (العرض الذي لا يتلوه صفر)
        digits = b.call(self.runtime("latin_digits"), [text, size])

        def free_digits():
            # النسخة ذات الأرقام الغربية مخزن داخلي (ليست قيمة في اللغة): تُعاد فور قراءتها
            with b.if_then(b.icmp_unsigned("!=", digits, text)):
                b.call(self.extern("free", ir.FunctionType(VOID, [I8P])), [digits])

        if target == "int":
            out_slot = self.alloca(I64, name="parsed_int")
            status = b.call(self.runtime("parse_int"), [digits, out_slot])
            free_digits()
            b = self.builder
            code = b.select(b.icmp_signed("==", status, I32(PARSE_INVALID)), invalid,
                            b.select(b.icmp_signed("==", status, I32(PARSE_OVERFLOW)), out_of_range, I32(0)))
            from . import error_context
            code = error_context.runtime(self).with_number_context(code, text, size)     # «النص» ليس عدداً
            b = self.builder
            result = b.insert_value(ir.Constant(get_llvm_type(("fallible", "int")), None), code, 0)
            return b.insert_value(result, b.load(out_slot), 1)

        # المقبول: الصيغة العشرية والأسّية (مع فراغات حولها)، و"inf" و"nan" بحروفهما (وإشارة قبل inf).
        # sscanf تقبل أكثر (الست عشري، "infinity"، "nan(...)")، فتُحصر الحروف أولاً.
        pool = self.string_pool
        sscanf = self.extern("sscanf", ir.FunctionType(I32, [I8P, I8P], var_arg=True))
        strspn = self.extern("strspn", ir.FunctionType(I64, [I8P, I8P]))
        strlen = self.extern("strlen", ir.FunctionType(I64, [I8P]))
        out_slot = self.alloca(DOUBLE, name="parsed_float")
        junk_slot = self.alloca(I8, name="parse_junk")
        numeric = b.icmp_unsigned("==", b.call(strspn, [digits, pool.get_global_string_ptr(b, "0123456789.+-eE \t\r\n")]),
                                  b.call(strlen, [digits]))
        named = I1(0)
        for word in ("inf", "+inf", "-inf", "nan"):
            same = b.icmp_signed("==", b.call(self.strcmp, [digits, pool.get_global_string_ptr(b, word)]), I32(0))
            named = b.or_(named, same)
        # "%c" بعد الرقم يلتقط أي حرف زائد: النص صالح فقط إذا طابق الرقم وحده (مع فراغات حوله)
        fmt = pool.get_global_string_ptr(b, "%lf %c")
        matched = b.call(sscanf, [digits, fmt, out_slot, junk_slot])
        free_digits()
        valid = b.and_(b.icmp_signed("==", matched, I32(1)), b.or_(numeric, named))
        value = b.load(out_slot)
        # عدد مكتوب بأرقام وقيمته لا نهاية: تجاوز مدى الكسر ("1e400")
        infinite = b.fcmp_ordered("==", b.call(self.extern("fabs", ir.FunctionType(DOUBLE, [DOUBLE])), [value]),
                                  ir.Constant(DOUBLE, float("inf")))
        code = b.select(b.not_(valid), invalid, b.select(b.and_(numeric, infinite), out_of_range, I32(0)))
        from . import error_context
        code = error_context.runtime(self).with_number_context(code, text, size)
        b = self.builder
        result = b.insert_value(ir.Constant(get_llvm_type(("fallible", "float")), None), code, 0)
        return b.insert_value(result, b.select(valid, value, DOUBLE(0.0)), 1)

    # ===================================================================
    #  القواميس: دوال وقت التشغيل المولَّدة لكل زوج (نوع_المفتاح، نوع_القيمة)
    # ===================================================================

    def dict_runtime(self, key_t, val_t, node=None):
        if not is_dict_key(key_t):
            raise self.error(
                f"the key type '{type_to_arabic(key_t)}' is not supported in maps", node,
                hint="the supported keys are: str, the integers with their widths (i64, u8...), char, bool and an enum.",
            )
        if val_t == "void":
            raise self.error("a value of type 'void' cannot be stored in a map", node)

        cache_key = (key_t, val_t)
        if cache_key in self.dict_helpers:
            return self.dict_helpers[cache_key]

        helpers = dict_impl.build_helpers(self, key_t, val_t, len(self.dict_helpers))
        self.dict_helpers[cache_key] = helpers
        return helpers

    def dict_set(self, hdr, dict_type, key, key_type, val, val_type, node):
        _, key_t, val_t = dict_type
        rt = self.dict_runtime(key_t, val_t, node)
        key = self.dict_key(key, key_type, key_t, node)
        val = self.coerce(val, val_type, val_t, node)
        self.builder.call(rt["set"], [hdr, key, self.load_for_call(val, val_t)])

    def dict_key(self, key, key_type, key_t, node):
        """مفتاح جاهز لدوال القاموس: محوَّل إلى نوع المفاتيح، ومفحوص أنه ليس نصاً لاشيء."""
        key = self.coerce(key, key_type, key_t, node)
        if key_t == "str":
            self.require_str(key, node)         # فحص لاشيء؛ القاموس يأخذ قيمة النص نفسها
        # مفتاح من نوع المبرمج (0.17.0): دوال القاموس تأخذ قيمة المفتاح، والهياكل قيمتها موضعها
        if self.is_aggregate(key_t):
            key = self.builder.load(key)
        return key

    def dict_lookup_slot(self, hdr, dict_type, key, key_type, node):
        """يرجع (مؤشر إلى القيمة، نوعها) مع فحص وجود المفتاح وقت التشغيل."""
        _, key_t, val_t = dict_type
        rt = self.dict_runtime(key_t, val_t, node)
        key = self.dict_key(key, key_type, key_t, node)
        slot = self.builder.call(rt["lookup"], [hdr, key])
        missing = self.builder.icmp_unsigned("==", slot, ir.Constant(slot.type, None))
        self.emit_missing_key_error(missing, key, key_t, node)
        return slot, val_t

    def emit_missing_key_error(self, missing, key, key_t, node):
        if key_t == "str":
            # النسخة (إن لزمت) لا تُعاد: الخطأ ينهي البرنامج
            self.emit_runtime_error_if(missing, node, "the key '%s' is not in the map", lambda: [self.str_cstr(key)])
        elif lang_types.is_integer(key_t):
            self.emit_runtime_error_if(missing, node, "the key %lld is not in the map",
                                       lambda: [self.wide_int(key, key_t)[0]])
        elif key_t == "char":
            self.emit_runtime_error_if(missing, node, "the key '%s' is not in the map", [self.get_char_str_ptr(key)])
        elif isinstance(key_t, tuple) and key_t[0] == "enum" and not lang_types.is_tagged_union(key_t[1]):
            self.emit_runtime_error_if(missing, node, "the key '%s' is not in the map",
                                       lambda: [self.builder.call(self.enum_name_fn(key_t[1]), [key])])
        elif self.is_aggregate(key_t) or (isinstance(key_t, tuple) and key_t[0] == "enum"):
            # مفتاح من نوع المبرمج (0.17.0): لا طباعة لقيمته في رسالة الخطأ، فنوعه يكفي للتشخيص
            self.emit_runtime_error_if(
                missing, node, f"a key of type '{type_to_arabic(key_t)}' is not in the map", [])
        else:
            self.emit_runtime_error_if(missing, node, "the key '%s' is not in the map", [self.get_bool_str_ptr(key)])

    # ===================================================================
    #  العمليات الثنائية
    # ===================================================================

    def none_compare(self, lv, lt, rv, rt, op):
        if lang_types.is_optional(lt) or lang_types.is_optional(rt):
            present = self.opt_present(lv, lt) if lang_types.is_optional(lt) else self.opt_present(rv, rt)
            return (present if op == "!=" else self.builder.not_(present)), "bool"

        def as_i8p(v, t):
            if t == "str":
                return self.builder.extract_value(v, 0)
            if t == "none":
                return v
            if t == "rawptr":
                return v
            if isinstance(t, tuple) and t[0] in ("dict", "ptr", "list"):
                return self.builder.bitcast(v, I8P)
            if isinstance(t, tuple) and t[0] == "slice":
                # شريحة فارغة بلا بيانات (حاول_احجز فشلت، أو حُرّرت) تساوي لاشيء
                return self.builder.bitcast(self.builder.load(self.builder.gep(v, [I32(0), I32(0)])), I8P)
            return None

        lp, rp = as_i8p(lv, lt), as_i8p(rv, rt)
        if lp is not None and rp is not None:
            return self.builder.icmp_unsigned(op, lp, rp, name="none_cmp_tmp"), "bool"
        # قيمة غير مؤشرية لا تساوي لاشيء أبداً
        return I1(1 if op == "!=" else 0), "bool"

    def int_arith(self, op, left_val, right_val, node, t="int", wrap=False):
        """
        + و - و * لصحيح بعرضه وإشارته: خطأ تشغيل عند التجاوز؛ والتفاف معرَّف في --fast (design-numerics القسم 6)
        وفي دوال الالتفاف الصريح (wrap=True: جمع_ملتف ...).
        """
        b = self.builder
        if wrap or not self.check_overflow:
            plain = {"+": b.add, "-": b.sub, "*": b.mul}[op]
            return plain(left_val, right_val, name="arith_tmp")
        signed = lang_types.NUMERIC_INFO[t][1]
        checked = ({"+": b.sadd_with_overflow, "-": b.ssub_with_overflow, "*": b.smul_with_overflow} if signed else
                   {"+": b.uadd_with_overflow, "-": b.usub_with_overflow, "*": b.umul_with_overflow})[op]
        result = checked(left_val, right_val)
        self.emit_runtime_error_if(b.extract_value(result, 1), node,
                                   f"the type '{type_to_arabic(t)}' overflowed in the operation '{op}'")
        return self.builder.extract_value(result, 0)

    def numeric_bin_op(self, left_val, left_type, right_val, right_type, op, node):
        """عملية بين عددين: يُحوَّل الطرفان إلى النوع المشترك (sem_numeric من المحلل)، والعملية بعرضه وإشارته."""
        b = self.builder
        if op in ("<<", ">>"):
            t = left_type
            bits, signed, _ = lang_types.NUMERIC_INFO[t]
            amount = right_val
            outside = b.icmp_unsigned(">", amount, ir.Constant(amount.type, bits - 1))   # السالب كبير بلا إشارة
            self.emit_runtime_error_if(outside, node, f"the shift amount %lld is outside the range 0 to {bits - 1}",
                                       lambda: [self.numeric_cast(amount, right_type, "int", node, checked=False)])
            b = self.builder
            amount = self.numeric_cast(amount, right_type, t, node, checked=False) if right_type != t else amount
            # << يُسقط ما خرج من البتات، و >> حسابي للعدد بإشارة ومنطقي للطبيعي
            if op == "<<":
                return b.shl(left_val, amount, name="shl_tmp"), t
            return (b.ashr if signed else b.lshr)(left_val, amount, name="shr_tmp"), t
        common = getattr(node, "sem_numeric", None) or lang_types.peer_type(left_type, right_type) or "float"
        left_val = self.numeric_cast(left_val, left_type, common, node)
        right_val = self.numeric_cast(right_val, right_type, common, node)
        b = self.builder
        bits, signed, is_float = lang_types.NUMERIC_INFO[common]
        if is_float:
            if op == "+": return b.fadd(left_val, right_val, name="fadd_tmp"), common
            elif op == "-": return b.fsub(left_val, right_val, name="fsub_tmp"), common
            elif op == "*": return b.fmul(left_val, right_val, name="fmul_tmp"), common
            elif op == "/": return b.fdiv(left_val, right_val, name="fdiv_tmp"), common
            elif op == "%": return b.frem(left_val, right_val, name="frem_tmp"), common
            elif op in (">", "<", ">=", "<=", "==", "!="):
                # «ليس عدداً» (NaN) لا يساوي شيئاً ولا نفسه: != صواب معه، وبقية المقارنات خطاء (IEEE 754)
                compare = b.fcmp_unordered if op == "!=" else b.fcmp_ordered
                return compare(op, left_val, right_val, name="fcmp_tmp"), "bool"
        else:
            if op in ("+", "-", "*"):
                return self.int_arith(op, left_val, right_val, node, common), common
            if op in ("&", "|", "^"):
                # عمليات البتات تلتف دائماً (القرار 10): لا فحص تجاوز
                return {"&": b.and_, "|": b.or_, "^": b.xor}[op](left_val, right_val, name="bit_tmp"), common
            if op in ("/", "%"):
                zero = ir.Constant(left_val.type, 0)
                self.emit_runtime_error_if(b.icmp_unsigned("==", right_val, zero), node,
                                           "division by zero" if op == "/" else "the remainder of a division by zero")
                b = self.builder
                if not signed:
                    return (b.udiv if op == "/" else b.urem)(left_val, right_val, name="udiv_tmp"), common
                # أصغر عدد صحيح على -1 لا يتسع ناتجه (والمعالج يوقف البرنامج عنده)
                low, _high = lang_types.int_bounds(common)
                overflows = b.and_(b.icmp_signed("==", left_val, ir.Constant(left_val.type, low)),
                                   b.icmp_signed("==", right_val, ir.Constant(left_val.type, -1)))
                self.emit_runtime_error_if(
                    overflows, node,
                    f"the result of '{op}' is outside the integer range: the smallest integer with -1 as the divisor",
                )
                b = self.builder
                return (b.sdiv if op == "/" else b.srem)(left_val, right_val, name="div_tmp"), common
            if op in (">", "<", ">=", "<=", "==", "!="):
                return (b.icmp_signed if signed else b.icmp_unsigned)(op, left_val, right_val, name="cmp_tmp"), "bool"
        raise self.error(f"the operation '{op}' is not supported for the type '{type_to_arabic(common)}'", node)

    def apply_bin_op(self, left_val, left_type, right_val, right_type, op, node=None):
        b = self.builder
        # عامل على نوع يحقق سمته (0.17.0): المحلل علّق ما يناديه، أو أنه مشتق فيُبنى حقلاً حقلاً
        trait_op = getattr(node, "sem_trait_op", None) if node is not None else None
        if trait_op is not None:
            return self.emit_trait_op(trait_op, left_val, right_val, left_type, node)
        if (left_type == "none" or right_type == "none") and op in ("==", "!="):
            return self.none_compare(left_val, left_type, right_val, right_type, op)

        if ((is_pointer(left_type) or left_type == "rawptr" or (isinstance(left_type, tuple) and left_type[0] == "func"))
                and left_type == right_type and op in ("==", "!=")):
            # مقارنة بالهوية: هل هما الخانة نفسها؟
            return b.icmp_unsigned(op, left_val, right_val, name="ptr_cmp_tmp"), "bool"

        if left_type == "str" and right_type == "str" and op in ("==", "!=", "<", ">", "<=", ">="):
            # الترتيب بترتيب بايتات UTF-8، وهو ترتيب نقاط الترميز نفسه (لا ترتيب معجمي عربي)
            left_text, left_len = self.require_str(left_val, node)
            right_text, right_len = self.require_str(right_val, node)
            b = self.builder
            cmp_res = b.call(self.runtime("str_cmp"), [left_text, left_len, right_text, right_len])
            return b.icmp_signed(op, cmp_res, I32(0), name="strcmp_tmp"), "bool"

        # 0.19.0: error? تمثيله الرقم نفسه، فمقارنته بخطأ مقارنة رقمين
        if op in ("==", "!=") and {left_type, right_type} <= {"error", ("opt", "error")} \
                and "error" in (left_type, right_type):
            left_type = right_type = "error"
        if left_type == right_type == "error" and op in ("==", "!="):
            # الرمز وحده يُقارن: المقبض في البتات العليا سياق لا هوية (منذ 0.11.0)
            mask = I32(0xFFFF)
            return b.icmp_unsigned(op, b.and_(left_val, mask), b.and_(right_val, mask), name="err_cmp"), "bool"
        if left_type == right_type and lang_types.is_enum(left_type) and op in ("==", "!="):
            return b.icmp_unsigned(op, left_val, right_val, name="err_cmp"), "bool"
        if left_type == right_type and left_type in ("char", "bool") and op in (">", "<", ">=", "<=", "==", "!="):
            return b.icmp_unsigned(op, left_val, right_val, name="cmp_tmp"), "bool"

        if lang_types.is_numeric(left_type) and lang_types.is_numeric(right_type):
            return self.numeric_bin_op(left_val, left_type, right_val, right_type, op, node)

        raise self.error(
            f"the operation '{op}' is not supported for the types '{type_to_arabic(left_type)}' and '{type_to_arabic(right_type)}'",
            node,
        )

    # ===================================================================
    #  الدوال
    # ===================================================================

    def call_function(self, node):
        name = node.name
        func_data = self.symbol_table.get_function(name)
        fnode = func_data["node"]
        if func_data.get("extern"):
            return self.call_extern(node, fnode)
        if len(node.args) != len(fnode.params):
            raise self.error(
                f"the function '{name}' needs {len(fnode.params)} arguments, got {len(node.args)}",
                node, length=len(name),
            )
        # نسخة الدالة (أنواع معاملاتها) ونوع ما تُرجعه: من تعليق المحلل على موضع الاستدعاء
        if not hasattr(node, "sem_instance"):
            raise self.error(f"the call to '{name}' has no function instance from the semantic analyzer", node, kind=PHASE_INTERNAL)
        arg_types = tuple(node.sem_instance)
        arg_vals = [self.coerce(v, t, target, node)
                    for (v, t), target in zip(self.eval_all(node.args), arg_types)]
        return self.compile_and_call_function(name, arg_vals, arg_types, self.sem(node), node)

    # ------------------------------------------------------------ الدوال الخارجية (FFI)

    C_INT = {8: I8, 16: ir.IntType(16), 32: I32, 64: I64}

    def c_llvm_type(self, spec):
        kind = spec["c"]
        if kind == "int":
            return self.C_INT[spec["bits"]]
        if kind == "fn":
            return ir.FunctionType(self.c_llvm_type(spec["ret"]), [self.c_llvm_type(p) for p in spec["params"]]).as_pointer()
        if kind == "ptr":
            return I8P          # مؤشر[ن] يمرّ عنواناً (ABI C واحد)؛ التصريح بـ i8* كي لا يتعارض مع ما يصرّح به المجمّع
        return {"double": DOUBLE, "float": ir.FloatType(), "bool": I8, "char32": I32,
                "str": I8P, "rawptr": I8P, "void": VOID}[kind]

    def c_callback(self, func_name, key, spec, node):
        """
        غلاف بتوقيع C لدالة ميم تُمرَّر إلى خارجي (استدعاء عكسي): يحوّل قيم C إلى أنواع اللغة، ويستدعي النسخة،
        ويحوّل الناتج إلى نوع C (العدد الأصغر من 64 بت يُفحص مداه: خارجه خطأ تشغيل عند سطر الاستدعاء).
        """
        lang = spec["type"]
        cache = self.__dict__.setdefault("_c_callbacks", {})
        sig = (func_name, key, tuple(repr(sorted(p.items())) for p in spec["params"]), repr(sorted(spec["ret"].items())))
        if sig in cache:
            return cache[sig]
        fn_type = self.c_llvm_type(spec).pointee
        self.str_counter += 1
        thunk = ir.Function(self.module, fn_type, name=f"c_callback_{func_name}_{self.str_counter}")
        thunk.linkage = "internal"
        cache[sig] = thunk
        saved = (self.builder, self.alloca_builder, self.current_func)
        alloca_bb, body_bb = thunk.append_basic_block("allocas"), thunk.append_basic_block("entry")
        self.alloca_builder, self.builder, self.current_func = ir.IRBuilder(alloca_bb), ir.IRBuilder(body_bb), thunk
        try:
            b = self.builder
            vals = []
            for raw, pspec, ltype in zip(thunk.args, spec["params"], lang[1]):
                kind = pspec["c"]
                if kind == "int" and pspec["bits"] < 64 and ltype == "int":
                    raw = b.sext(raw, I64) if pspec["signed"] else b.zext(raw, I64)
                elif kind == "float" and ltype == "float" and raw.type != DOUBLE:
                    raw = b.fpext(raw, DOUBLE)
                elif kind == "bool":
                    raw = b.icmp_unsigned("!=", raw, I8(0))
                elif kind == "ptr":
                    raw = b.bitcast(raw, get_llvm_type(ltype))
                vals.append(raw)
            llvm_func, _ = self.function_instance(func_name, key, lang[2], node)
            b = self.builder
            result = b.call(llvm_func, vals)
            ret = spec["ret"]
            kind = ret["c"]
            if kind == "void":
                b.ret_void()
            else:
                if kind == "int" and (ret["bits"] < 64 or not ret["signed"]) and result.type == I64 \
                        and ret["bits"] < 64:
                    low, high = ((-(1 << (ret["bits"] - 1)), (1 << (ret["bits"] - 1)) - 1) if ret["signed"]
                                 else (0, min((1 << ret["bits"]) - 1, (1 << 63) - 1)))
                    self.emit_runtime_error_if(
                        b.or_(b.icmp_signed("<", result, I64(low)), b.icmp_signed(">", result, I64(high))), node,
                        f"the value %lld returned by the function '{display_names(func_name)}' is outside the range of '{ret['written']}' that C expects", [result])
                    b = self.builder
                    if ret["bits"] < 64:
                        result = b.trunc(result, self.C_INT[ret["bits"]])
                elif kind == "float" and result.type == DOUBLE and ret["c"] == "float":
                    result = b.fptrunc(result, ir.FloatType())
                elif kind == "bool":
                    result = b.zext(result, I8)
                elif kind == "ptr":
                    result = b.bitcast(result, I8P)
                b.ret(result)
            self.alloca_builder.branch(body_bb)
        finally:
            self.builder, self.alloca_builder, self.current_func = saved
        return thunk

    def call_extern(self, node, fnode):
        """
        استدعاء دالة من مكتبة C: القيم تُحوَّل إلى أنواع C في توقيعها (مع فحص المدى للأعداد الأصغر من 64 بت)،
        والناتج يُحوَّل إلى نوع اللغة (والنص المرتجع يُنسخ).
        """
        signature = fnode.sem_extern
        shown = display_names(f"'{node.name}'").strip("'")
        b = self.builder
        args = []
        temps = []                      # نصوص C مؤقتة تُعاد بعد رجوع C
        evaluated = self.eval_all(node.args)
        for (val, vtype), spec, lang_type in zip(evaluated, signature["params"], signature["param_types"]):
            val = self.coerce(val, vtype, lang_type, node)
            kind = spec["c"]
            b = self.builder
            if kind == "int" and (spec["bits"] < 64 or not spec["signed"]) and lang_type == "int" and val.type == I64 and spec["bits"] <= 64 and not (
                        spec["bits"] == 64 and spec["signed"]):
                # قيمة عدد64 لمعامل أضيق (لا يكون منذ 0.12.0: معامل عدد32 قيمته عدد32): يُفحص المدى ثم يُقطع
                if spec["signed"]:
                    low, high = -(1 << (spec["bits"] - 1)), (1 << (spec["bits"] - 1)) - 1
                else:
                    low, high = 0, min((1 << spec["bits"]) - 1, (1 << 63) - 1)
                out_of_range = b.or_(b.icmp_signed("<", val, I64(low)), b.icmp_signed(">", val, I64(high)))
                self.emit_runtime_error_if(
                    out_of_range, node,
                    f"the value %lld is outside the range of the type '{spec['written']}' for the parameter '{spec['name']}' in the extern function '{shown}'", [val],
                )
                b = self.builder
                if spec["bits"] < 64:
                    val = b.trunc(val, self.C_INT[spec["bits"]])
            elif kind == "float" and val.type == DOUBLE:
                val = b.fptrunc(val, ir.FloatType())
            elif kind == "bool":
                val = b.zext(val, I8)
            elif kind == "ptr":
                val = b.bitcast(val, I8P)
            elif kind == "fn":
                arg = node.args[len(args)]
                val = self.c_callback(arg.sem_function[0], arg.sem_function[1], spec, node)
            if kind == "str":
                # C قد تحتفظ بعنوان البايتات: مخزن النص لا يُلحق به في مكانه بعد اليوم
                self.builder.call(self.runtime("str_foreign"), [val])
            if kind == "str":
                if not spec.get("nullable"):
                    self.require_str(val, node)
                # نص C مؤقت (لاشيء يُمرَّر مؤشراً فارغاً): نسخة إن لم يتلُ البايتاتِ صفرٌ، تُعاد بعد رجوع C
                cstr = self.str_cstr(val)
                temps.append((cstr, val))
                val = cstr
            args.append(val)

        ret = signature["ret"]
        fn_type = ir.FunctionType(self.c_llvm_type(ret), [self.c_llvm_type(spec) for spec in signature["params"]])
        declared = self._externs.get(fnode.c_name) or next(
            (f for f in self.module.functions if f.name == fnode.c_name), None)
        if declared is None:
            declared = self.extern(fnode.c_name, fn_type)
        b = self.builder
        callee = declared
        if declared.function_type != fn_type:
            # الرمز مصرَّح به بتوقيع آخر (دوال C التي يستعملها المجمّع نفسه): يُستدعى بتوقيع المستخدم
            callee = b.bitcast(declared, fn_type.as_pointer())
        self.extern_uses.setdefault((fnode.c_name, fnode.library), (fnode, self.source_code, self.file_label))
        result = b.call(callee, args)
        for cstr, text in temps:
            self.free_cstr(cstr, text)
        b = self.builder

        kind = ret["c"]
        ret_type = signature["ret_type"]
        if kind == "void":
            return None, "void"
        if kind == "int" and ret["bits"] < 64 and ret_type == "int":
            result = b.sext(result, I64) if ret["signed"] else b.zext(result, I64)
        elif kind == "float" and ret_type == "float" and result.type != DOUBLE:
            result = b.fpext(result, DOUBLE)
        elif kind == "bool":
            result = b.icmp_unsigned("!=", result, I8(0))
        elif kind == "ptr":
            result = b.bitcast(result, get_llvm_type(ret_type))
        elif kind == "str":
            # نص C يُنسخ فوراً إلى نص للغة؛ والمملوك يُحرَّر أصله بعد النسخ. NULL لاشيء في نص؟ وحده، وفي نص خطأ
            # تشغيل (منذ 0.11.0: النص لا يكون لاشيء)
            is_null = b.icmp_unsigned("==", result, ir.Constant(I8P, None))
            if not ret.get("nullable"):
                self.emit_runtime_error_if(
                    is_null, node,
                    f"the extern function '{fnode.name}' returned NULL, and the type 'str' is never nil: declare its return as 'str?'")
                b = self.builder
                is_null = b.icmp_unsigned("==", result, ir.Constant(I8P, None))
            copy_bb = self.current_func.append_basic_block("ffi_copy")
            done_bb = self.current_func.append_basic_block("ffi_str")
            start_bb = b.block
            b.cbranch(is_null, done_bb, copy_bb)
            b.position_at_end(copy_bb)
            copied = self.alloc_call(b, self.runtime("str_dup"), [result])
            if ret.get("owned"):
                b.call(self.extern("free", ir.FunctionType(VOID, [I8P])), [result])
            b.branch(done_bb)
            b.position_at_end(done_bb)
            phi = b.phi(I8P, name="ffi_text")
            phi.add_incoming(ir.Constant(I8P, None), start_bb)
            phi.add_incoming(copied, copy_bb)
            result = self.fresh_str(phi)
        return result, ret_type

    def check_extern_symbols(self):
        """
        قبل التنفيذ: كل رمز خارجي مستدعى يجب أن يوجد فعلاً، وإلا أسقط الاستدعاء العملية كلها. المكتبة
        المسمّاة تُحمَّل أولاً. الخطأ خطأ ترجمة عند سطر التصريح.
        """
        if not self.extern_uses:
            return
        import ctypes.util
        binding.load_library_permanently("")        # رموز العملية نفسها (مكتبة C وما حُمّل معها)
        loaded = {}
        handles = {}        # مكتبة حُمّلت بمسار مطلق: رموزها منها هي (add_symbol)
        for (c_name, library), (fnode, source, file_label) in self.extern_uses.items():
            def fail(message, hint):
                return CompilerError(
                    message, fnode.line, fnode.column, source, kind=PHASE_CODEGEN, hint=hint,
                    length=len("extern"), file=file_label,
                )
            if library and library not in loaded:
                last_error = "the system did not find it under this name"
                for candidate in c_library_candidates(library, sys.platform, ctypes.util.find_library):
                    try:
                        binding.load_library_permanently(candidate)
                        loaded[library] = candidate
                        if os.path.isabs(candidate):
                            handles[library] = ctypes.CDLL(candidate)
                        break
                    except RuntimeError as e:
                        last_error = str(e).strip()
                if library not in loaded and library in C_RUNTIME_NAMES:
                    loaded[library] = None      # مكتبة C والرياضيات محمّلتان مع العملية؛ فحص الرمز يحسم
                try:
                    if library not in loaded:
                        raise RuntimeError(last_error)
                except RuntimeError as e:
                    raise fail(
                        f"the library '{library}' named in the extern declaration of '{fnode.name}' is missing or could not be loaded ({str(e).strip()})",
                        "write the library's name without the lib prefix and without the extension "
                        "(like \"m\"), or the full path to its file.",
                    ) from e
            if library in handles:
                # نسخة أخرى من المكتبة قد تكون في العملية قبلها (الحزمة: بايثون يحمّل libz من _internal)، والبحث العام
                # يجد الأولى: الرمز يُثبَّت من المكتبة التي حُمّلت لهذا التصريح (0.10.0)
                try:
                    address = ctypes.cast(getattr(handles[library], c_name), ctypes.c_void_p).value
                except AttributeError:
                    address = None
                if address:
                    binding.add_symbol(c_name, address)
            if not binding.address_of_symbol(c_name):
                where = f"the library '{library}' and not in the C library" if library else "a C library"
                raise fail(
                    f"the symbol '{c_name}' is not in {where} (the extern declaration of '{fnode.name}')",
                    "check the C function's name after 'as', and the library's name after 'extern'.",
                )

    def compile_and_call_function(self, func_name, arg_vals, arg_types, ret_type_info, node=None):
        func_data = self.symbol_table.get_function(func_name)
        llvm_func, ret_type = self.function_instance(func_name, arg_types, ret_type_info, node)
        # لا عدّاد لعمق العودية: امتلاء المكدس يلتقطه حارس المكدس (target_os.build_stack_guard). والنداء
        # «notail»: التحسين لا يحوّل العودية الذيلية حلقة، فالعودية بلا توقف خطأ تشغيل في كل وضع، لا حلقة لا تنتهي
        self.record_user_site(node, func_data.get("module"))
        if not (self.mem_report and node is not None and not self.in_std_module()):
            return self.call_value(llvm_func, arg_vals, ret_type)
        # تقرير الكاشف (--debug-mem، 0.13.0): جمل الدالة تكتب سطرها في «سطر الجملة الجارية»، فيُعاد سطر المستدعي بعد
        # رجوعها (كان ما يُحجز بعد النداء في الجملة نفسها، كنمو قائمة في اضف(ق, ف(...))، يُنسب إلى آخر سطر في الدالة)،
        # وما يُحجز داخلها يحفظ موضع هذا النداء، ويُعاد السابق بعده (النداءات المتداخلة). مع التقرير وحده: الكاشف
        # افتراضي في التشغيل المباشر، والإعادة حول كل نداء أبطأته للعودية الكثيفة (fib(40) 1.5 ← 2.3 ث)
        b = self.builder
        g = self.rc_debug_globals()
        # سطر المستدعي ثابت يُعرف عند الترجمة: سطر الجملة الجارية الذي كتبته هي نفسها (execute_statement)، فيُعاد بقيمته بلا قراءة
        statement_line = self._statement_line
        if statement_line:
            saved_line = I32(statement_line)
            saved_file = self.file_ptr() if self.file_label is not None else None
        else:
            saved_line, saved_file = b.load(g["line"]), b.load(g["file"])
        callee_module = func_data.get("module")
        callee_std = self.program is not None and any(m.key == callee_module and m.is_std for m in self.program.modules)
        # دالة قياسية: ما تحجزه يُنسب أصلاً إلى سطر المستخدم الذي استدعاها (site)، فلا سطر نداء معه
        site = None if callee_std else self.mem_call_site_global()
        if site is not None:
            saved_site = b.load(site)
            b.store(self.call_site_record(node), site)
        result = self.call_value(llvm_func, arg_vals, ret_type)
        b = self.builder
        b.store(saved_line, g["line"])
        if saved_file is not None:
            b.store(saved_file, g["file"])
        if site is not None:
            b.store(saved_site, site)
        return result

    # ---------------------------------------------------------------- الأخطاء (docs/errors-design.md)
    def error_name_fn(self):
        """i8* _error_name(i32): اسم الخطأ بالرقم (lang_types.ERROR_NAMES)، للطباعة ولرسالة «خطأ لم يُعالَج»."""
        if getattr(self, "_error_name", None) is None:
            fn = ir.Function(self.module, ir.FunctionType(I8P, [I32]), name="_meem_error_name")
            fn.linkage = "internal"
            entry = fn.append_basic_block("entry")
            b = ir.IRBuilder(entry)
            unknown_bb = fn.append_basic_block("unknown")
            # الرمز في البتات الدنيا؛ العليا مقبض سياق الخطأ (error_context، منذ 0.11.0)
            switch = b.switch(b.and_(fn.args[0], I32(0xFFFF)), unknown_bb)
            for code, name in enumerate(lang_types.ERROR_NAMES, 1):
                bb = fn.append_basic_block(f"err_{code}")
                switch.add_case(I32(code), bb)
                b.position_at_end(bb)
                b.ret(self.string_pool.get_global_string_ptr(b, name))
            b.position_at_end(unknown_bb)
            b.ret(self.string_pool.get_global_string_ptr(b, "<unknown error>"))
            self._error_name = fn
        return self._error_name

    def enum_const(self, enum, index):
        """ثابت العضو رقم index (موضعه) من التعداد: قيمته بعرض التعداد (0.14.0)."""
        return ir.Constant(get_llvm_type(("enum", enum)), lang_types.enum_values(enum)[index])

    def enum_name_fn(self, enum):
        """i8* (قيمة العضو بعرض التعداد): اسم العضو، للطباعة و نص(...)."""
        cache = self.__dict__.setdefault("_enum_names", {})
        if enum not in cache:
            fn = ir.Function(self.module, ir.FunctionType(I8P, [get_llvm_type(("enum", enum))]),
                             name=f"_meem_enum_names_{len(cache)}")
            fn.linkage = "internal"
            b = ir.IRBuilder(fn.append_basic_block("entry"))
            unknown_bb = fn.append_basic_block("unknown")
            switch = b.switch(fn.args[0], unknown_bb)
            for index, member in enumerate(lang_types.ENUMS[enum]):
                bb = fn.append_basic_block(f"m_{index}")
                switch.add_case(self.enum_const(enum, index), bb)
                b.position_at_end(bb)
                b.ret(self.string_pool.get_global_string_ptr(b, member))
            b.position_at_end(unknown_bb)
            b.ret(self.string_pool.get_global_string_ptr(b, "<unknown member>"))
            cache[enum] = fn
        return cache[enum]

    def _declare_tagged_union_bindings(self, tu_ptr, enum_name, pattern):
        """يُعلن متغيرات الربط لحمولة تعداد موسوم في جسم حاله."""
        b = self.builder
        payload = lang_types.member_payload(enum_name, pattern.sem_member_index)
        if not payload:
            return
        field_llvm_types = [get_llvm_type(ft) for _fn, ft in payload]
        payload_struct_type = ir.LiteralStructType(field_llvm_types)
        bytes_ptr = b.gep(tu_ptr, [I32(0), I32(1)])
        payload_ptr = b.bitcast(bytes_ptr, payload_struct_type.as_pointer())
        for i, (binding, (field_name, field_type)) in enumerate(zip(pattern.bindings, payload)):
            if binding == "_":
                continue
            field_ptr = b.gep(payload_ptr, [I32(0), I32(i)])
            if self.is_aggregate(field_type):
                # قيمة مركّبة: المؤشر نفسه (لا تُنسخ)
                self.declare_var(binding, field_ptr, field_type)
            else:
                val = b.load(field_ptr, name=f"tu_{binding}")
                self.declare_var(binding, val, field_type)

    def error_site(self, code, node):
        """
        موضع الخطأ في مساره (docs/design-0.11.md القسم 2.3): أول موضع منشؤه، في كل الأوضاع؛ وما بعده (جرّب يمرّره، أو
        ارجع خ) خطوة في التتبّع في وضع التطوير وحده (الكاشف). على مسار الفشل وحده.
        """
        from . import error_context
        name = self.frame.name
        func = self.string_pool.get_global_string_ptr(self.builder, name) if name else ir.Constant(I8P, None)
        return self.builder.call(error_context.runtime(self).function("at"), [
            code, self.file_ptr(), I32(getattr(node, "line", 0)), func, I32(1 if self.debug_mem else 0)])

    def fail_current(self, code, node):
        """
        خروج بخطأ من الموضع الجاري: من دالة !م يُخزَّن الخطأ ناتجاً، وتُولَّد الخاتمات كلها (ومعها خاتمه_عند_خطأ)، ثم
        الخروج. وفي المستوى الأعلى (البرنامج نفسه): الخاتمات ثم «خطأ لم يُعالَج» برمز 3.
        """
        ret = self.current_ret_type
        # جرّب يمرّر الخطأ: منشؤه إن لم يكن له (خطأ من مدمجة كـ عدد())، في كل الأوضاع؛ وخطوة في مساره في وضع التطوير
        code = self.error_site(code, node)
        if is_fallible(ret):
            result_ty = get_llvm_type(ret)
            self.builder.store(self.builder.insert_value(ir.Constant(result_ty, None), code, 0), self.frame.ret_slot)
            self.emit_defers(0, on_error=True)
            self.builder.branch(self.frame.exit_bb)
            return
        if ret is not None:
            raise self.error("'try' in a function that does not return an error", node, kind=PHASE_INTERNAL)
        self.emit_defers(0, on_error=True)
        from . import error_context
        context = error_context.runtime(self)
        self.emit_runtime_error_if(I1(1), node, "unhandled error: %s", lambda: [context.format_with_trace(code)[0]])
        self.builder.unreachable()

    def eval_try(self, node):
        val, vtype = self.eval_expr(node.expr)
        b = self.builder
        code = b.extract_value(val, 0)
        fail_bb = self.current_func.append_basic_block("try_fail")
        ok_bb = self.current_func.append_basic_block("try_ok")
        b.cbranch(b.icmp_unsigned("!=", code, I32(0)), fail_bb, ok_bb)
        self.builder.position_at_end(fail_bb)
        self.fail_current(code, node)
        self.builder.position_at_end(ok_bb)
        return self.success_value(val, vtype[1])

    def success_value(self, val, inner):
        """الناتج الناجح من قيمة !ن (المركّب في موضع مؤقت، كما تُمثَّل المركّبات)."""
        if inner == "void":
            return None, "void"
        b = self.builder
        value = b.extract_value(val, 1)
        if self.is_aggregate(inner):
            tmp = self.alloca(get_llvm_type(inner), name="ok_value")
            b.store(value, tmp)
            return tmp, inner
        return value, inner

    def eval_error_context(self, node):
        """خطأ بسياق: خانة جديدة في الحلقة برمز الأصل وسببه ورقم نظامه، ثم القيم بعد «مع» في رسالتها."""
        from . import error_context
        context = error_context.runtime(self)
        base, _ = self.eval_expr(node.expr)
        cause = self.eval_expr(node.cause)[0] if node.cause is not None else I32(0)
        errval = context.make(error_context.code_of(self.builder, base), cause, context.errno_of(base))
        for value in node.values:
            val, vtype = self.eval_expr(value)
            context.append_value(errval, val, vtype, value)
        return errval

    def copy_to_string(self, data, length):
        """نسخة من بايتات في نص جديد من المخصص الجاري (with_string_allocator)."""
        b = self.builder
        buf = self.alloc_call(b, self.runtime("str_alloc"), [length])
        b.call(self.extern("memcpy", ir.FunctionType(I8P, [I8P, I8P, I64])), [buf, data, length])
        return make_str(b, buf, length, b.gep(buf, [I64(-STR_BUF_HEAD)]))

    def eval_catch(self, node):
        val, vtype = self.eval_expr(node.expr)
        inner = vtype[1]
        statement = getattr(node, "sem_statement", False)
        needs_value = inner != "void" and not statement
        b = self.builder
        optional = getattr(node, "sem_optional", False)
        # ن؟ والا بديل: «الفشل» أن تكون لاشيء، ولا خطأ يُسمّى (القسم 14.1)
        code = None if optional else b.extract_value(val, 0)
        failed = b.not_(self.opt_present(val, vtype)) if optional else b.icmp_unsigned("!=", code, I32(0))
        slot = self.alloca(get_llvm_type(inner), name="catch_value") if needs_value else None
        ok_bb = self.current_func.append_basic_block("catch_ok")
        fail_bb = self.current_func.append_basic_block("catch_fail")
        merge_bb = self.current_func.append_basic_block("catch_end")
        b.cbranch(failed, fail_bb, ok_bb)
        b.position_at_end(ok_bb)
        if slot is not None:
            b.store(self.opt_value(val, vtype) if optional else b.extract_value(val, 1), slot)
        b.branch(merge_bb)
        self.builder.position_at_end(fail_bb)
        if node.ignore:
            self.builder.branch(merge_bb)               # «والا _»: الفشل يُهمَل
        elif node.body is None:
            fallback, ftype = self.eval_expr(node.fallback)
            if slot is not None:
                self.store_typed(self.coerce(fallback, ftype, inner, node), inner, slot)
            self.builder.branch(merge_bb)
        else:
            if node.name is None:
                pass                            # «والا:» بلا اسم: لا متغير للخطأ
            elif self.symbol_table.contains_locally(node.name) if hasattr(self.symbol_table, "contains_locally") else False:
                self.builder.store(code, self.symbol_table.get(node.name)["ptr"])
            else:
                self.declare_var(node.name, code, "error")
            if needs_value:
                self.yield_targets.append((slot, inner, len(self.defer_frames), merge_bb))
            try:
                self.execute_block(node.body)
            finally:
                if needs_value:
                    self.yield_targets.pop()
            if not self.builder.block.is_terminated:
                if needs_value:
                    self.builder.unreachable()      # المحلل أثبت أن كل مسار يعطي قيمة أو يقفز
                else:
                    self.builder.branch(merge_bb)
        self.builder.position_at_end(merge_bb)
        if slot is None:
            return None, "void"
        if self.is_aggregate(inner):
            return slot, inner
        return self.builder.load(slot), inner

    def call_value(self, callee, arg_vals, ret_type):
        """نداء دالة ميم (باسمها أو بمؤشرها): الهيكل والمصفوفة المرجَعان بالقيمة يُوضعان في موضع مؤقت."""
        call_res = self.builder.call(callee, arg_vals, tail="notail")
        if self.is_aggregate(ret_type):
            tmp = self.alloca(get_llvm_type(ret_type), name="ret_tmp")
            self.builder.store(call_res, tmp)
            return tmp, ret_type
        return call_res, ret_type

    def emit_trait_op(self, trait_op, left_val, right_val, t, node):
        """
        عامل سمة (0.17.0): '==' و'<' دالةً مكتوبة أو مشتقة، و'!=' و'>' و'<=' و'>=' تُبنى منهما:
            ا > ب  ≡  ب < ا        ا <= ب ≡ !(ب < ا)      ا >= ب ≡ !(ا < ب)      ا != ب ≡ !(ا == ب)
        """
        op, method, _t, written, swap = trait_op
        b = self.builder
        a, c = (right_val, left_val) if swap else (left_val, right_val)
        if written is None:
            base = self.emit_derived_compare(method, a, c, t, node)
        else:
            fn, _ret = self.function_instance(written, [t, t], "bool", node)
            base = b.call(fn, [self.pass_arg(a, t), self.pass_arg(c, t)], name="trait_op")
        if op in ("!=", "<="):
            return b.not_(base, name="trait_not"), "bool"
        if op == ">=":
            # ا >= ب ≡ !(ا < ب): بُنيت base على (ا, ب) بلا تبديل
            return b.not_(base, name="trait_not"), "bool"
        return base, "bool"

    def pass_arg(self, val, t):
        """قيمة تُمرَّر إلى دالة: الهياكل والحاويات كما يمرّرها الاستدعاء العادي."""
        return val

    def emit_derived_compare(self, method, left_val, right_val, t, node):
        """'==' أو '<' مشتقة: حقلاً حقلاً للهيكل، وبالوسم ثم الحمولة للتعداد الموسوم."""
        b = self.builder
        if lang_types.is_enum(t):
            name = t[1]
            if not lang_types.is_tagged_union(name):
                return b.icmp_unsigned("==" if method == "==" else "<", left_val, right_val, name="enum_cmp")
            # الاتحاد الموسوم: الوسم أولاً، ثم بايتات الحمولة (نسخة واحدة بحجم ثابت)
            lt = b.load(b.gep(left_val, [I32(0), I32(0)]))
            rt = b.load(b.gep(right_val, [I32(0), I32(0)]))
            if method == "<":
                return b.icmp_signed("<", lt, rt, name="tu_lt")
            same_tag = b.icmp_unsigned("==", lt, rt, name="tu_tag_eq")
            size = self.tagged_union_payload_size(name)
            cmp = self.memcmp_bytes(b.gep(left_val, [I32(0), I32(1)]), b.gep(right_val, [I32(0), I32(1)]), size)
            return b.and_(same_tag, cmp, name="tu_eq")
        names, types = self.struct_layout(t)

        def field(idx, ftype, side):
            return self.load_typed(b.gep(side, [I32(0), I32(idx)]), ftype)

        if method == "==":
            # '==' المشتقة: كل الحقول متساوية
            result = None
            for idx, ftype in enumerate(types):
                part, _ = self.apply_bin_op(field(idx, ftype, left_val), ftype,
                                            field(idx, ftype, right_val), ftype, "==", None)
                b = self.builder
                result = part if result is None else b.and_(result, part, name="derived_and")
            return result if result is not None else ir.Constant(ir.IntType(1), 1)
        # '<' المشتقة **معجمية بترتيب الحقول** (design-generics 5.5): أول حقل يختلف يحكم.
        #     ا < ب  ≡  ا0 < ب0  او  (ا0 == ب0 و (ا1 < ب1 او ...))
        result = ir.Constant(ir.IntType(1), 0)      # الحقول كلها متساوية ← ليس أصغر
        for idx in reversed(range(len(types))):
            ftype = types[idx]
            less, _ = self.apply_bin_op(field(idx, ftype, left_val), ftype,
                                        field(idx, ftype, right_val), ftype, "<", None)
            b = self.builder
            equal, _ = self.apply_bin_op(field(idx, ftype, left_val), ftype,
                                         field(idx, ftype, right_val), ftype, "==", None)
            b = self.builder
            result = b.or_(less, b.and_(equal, result), name="derived_lex")
        return result

    def memcmp_bytes(self, left_ptr, right_ptr, size):
        """هل البايتات المتساوية العدد متطابقة؟ (مقارنة بايتاً بايتاً، للأحجام الصغيرة الثابتة)."""
        b = self.builder
        lp = b.bitcast(left_ptr, ir.IntType(8).as_pointer())
        rp = b.bitcast(right_ptr, ir.IntType(8).as_pointer())
        result = ir.Constant(ir.IntType(1), 1)
        for i in range(size):
            lv = b.load(b.gep(lp, [I32(i)]))
            rv = b.load(b.gep(rp, [I32(i)]))
            result = b.and_(result, b.icmp_unsigned("==", lv, rv), name="byte_eq")
        return result

    def tagged_union_payload_size(self, name):
        """عدد بايتات الحمولة في نوع LLVM للتعداد الموسوم."""
        tu_type = get_llvm_type(("enum", name))
        return tu_type.elements[1].count

    def function_instance(self, func_name, arg_types, ret_type_info, node=None):
        """نسخة الدالة لهذه الأنواع (تُولَّد عند أول طلب): (دالة LLVM، نوع ما ترجعه)."""
        func_data = self.symbol_table.get_function(func_name)
        func_def_node = func_data["node"]
        version_key = tuple(arg_types)

        if version_key not in func_data["compiled_versions"]:
            llvm_param_types = [self.param_llvm_type(t) for t in arg_types]

            # الحاويات والهياكل تُرجَع بالقيمة (لا بمؤشر إلى مكدس الدالة المنتهية)
            llvm_ret_type = get_llvm_type(ret_type_info)

            func_type = ir.FunctionType(llvm_ret_type, llvm_param_types)
            self.str_counter += 1
            unique_func_name = f"fn_{func_name}_{self.str_counter}"

            llvm_func = ir.Function(self.module, func_type, name=unique_func_name)
            # دالة المستخدم لا تُصدَّر (اسمها مولَّد، ولا عقد يُستدعى به من خارج الوحدة): ربط داخلي يتيح للمحسّن
            # التضمين والاستدعاء المباشر وحذف ما لا يُستدعى (0.13.0، analysis-0.9.1 القسم 4.4). ومؤشرها إلى C عنوان صالح
            llvm_func.linkage = "internal"

            func_data["compiled_versions"][version_key] = {
                "llvm_func": llvm_func,
                "ret_type": ret_type_info
            }

            saved = (self.builder, self.alloca_builder, self.current_func,
                     self.symbol_table, self.loop_stack, self.current_ret_type, self.frame, self.defer_frames)

            alloca_bb = llvm_func.append_basic_block("allocas")
            body_bb = llvm_func.append_basic_block("entry")
            self.alloca_builder = ir.IRBuilder(alloca_bb)
            self.builder = ir.IRBuilder(body_bb)
            self.current_func = llvm_func
            # جسم الدالة يُولَّد في سياق ملفها: نطاقه الأعلى، ونصه واسمه لرسائل التشغيل
            caller_module = self.enter_module(func_data.get("module"))
            self.symbol_table = SymbolTable(parent=self.main_table)
            self.loop_stack = []
            self.defer_frames = []
            self.current_ret_type = ret_type_info
            frame = self.frame = Frame()
            frame.name = display_names(func_name)
            frame.exit_bb = llvm_func.append_basic_block("exit")
            if not isinstance(llvm_ret_type, ir.VoidType):
                frame.ret_slot = self.alloca(llvm_ret_type, name="ret_value")

            # الجسم المولَّد هو النسخة التي حلّلها المحلل الدلالي لهذه الأنواع بالذات
            body = func_def_node.instances.get(version_key)
            # معامل لا تسند إليه الدالة مستعار: المستدعي يُبقي قيمته حية، فلا زيادة عند الدخول ولا تخلٍّ عند
            # الخروج. ومعامل تسند إليه (أو تعدّل حقلاً أو عنصراً فيه) يملك مرجعه كأي متغير محلي.
            written = assigned_names(body) if body is not None else set()
            for idx, (param_name, _) in enumerate(func_def_node.params):
                self.declare_var(param_name, llvm_func.args[idx], arg_types[idx])

            if body is None:
                raise self.error(
                    f"no analyzed instance of the function '{func_name}' with the types ({', '.join((type_to_arabic(t) for t in arg_types))})", node, kind=PHASE_INTERNAL,
                )
            self.execute_block(body)

            if not self.builder.block.is_terminated:
                if isinstance(llvm_ret_type, ir.VoidType):
                    self.builder.branch(frame.exit_bb)
                elif ret_type_info == ("fallible", "void"):
                    # !فراغ بلغت نهايتها: نجاح
                    self.builder.store(ir.Constant(llvm_ret_type, None), frame.ret_slot)
                    self.builder.branch(frame.exit_bb)
                else:
                    # مسار وصل نهاية الدالة دون 'return': خطأ تشغيل بدل إرجاع قيمة صفرية/مؤشر فارغ
                    self.emit_runtime_error(
                        func_def_node,
                        f"the function '{func_name}' ended without returning a value of type "
                        f"'{type_to_arabic(ret_type_info)}' (add 'return' on every path)",
                    )
                    self.builder.ret(ir.Constant(llvm_ret_type, None))

            # كتلة الخروج الواحدة: التخلي عن متغيرات الدالة (ومنها معاملاتها) ثم الإرجاع
            exit_builder = self.builder = ir.IRBuilder(frame.exit_bb)
            if frame.ret_slot is None:
                exit_builder.ret_void()
            else:
                exit_builder.ret(exit_builder.load(frame.ret_slot))
            self.alloca_builder.branch(body_bb)

            (self.builder, self.alloca_builder, self.current_func,
             self.symbol_table, self.loop_stack, self.current_ret_type, self.frame, self.defer_frames) = saved
            self.enter_module(caller_module)

        compiled_info = func_data["compiled_versions"][version_key]
        return compiled_info["llvm_func"], compiled_info["ret_type"]

    # ===================================================================
    #  التعابير
    # ===================================================================

    def eval_container(self, var_name, node):
        if isinstance(var_name, str):
            var = VarNode(var_name, line=node.line, column=node.column)
            var.synthetic = True
            var.read_for = node
            if getattr(node, "sem_module", None) is not None:
                var.sem_module = node.sem_module       # حاوية هي ثابت من وحدة مستوردة
            var.maybe_unassigned = getattr(node, "maybe_unassigned", False)
            return self.eval_expr(var)
        return self.eval_expr(var_name)

    def eval_container_and_index(self, node, for_read=False):
        """
        يقيّم الحاوية ثم الفهرس لـ حاوية[فهرس]، من اليسار كما في كل اللغة. إن كان في الفهرس استدعاء قد يغيّر
        ما قُرئت منه الحاوية:
          * حاوية بمقبض (نص، قائمة، قاموس) قُرئت من موضع: تُمسك حتى نهاية الجملة، فلا تُحرَّر إن أزالها الاستدعاء.
          * مصفوفة داخل عنصر قائمة أو قيمة قاموس (مؤشر إلى مخزن يتحرك إن كبر، ومدخلاته تُرصّ أو تُزاح):
            للقراءة (for_read) تُنسخ المصفوفة قبل تقييم الفهرس، فالمقروء ما كان فيها قبله دائماً؛ وللكتابة يُصحَّح
            المؤشر بمقدار تحرّك المخزن (إن أزاح الاستدعاء المدخل نفسه فالموضع غير محدد: docs/semantics.md).
        """
        container_val, container_type = self.eval_container(node.var_name, node)
        crossing = self._crossing
        guarded = contains_call(node.index_expr) and not isinstance(node.var_name, str)
        old_base = None
        if guarded:
            if container_type == "str" or (isinstance(container_type, tuple) and container_type[0] in ("list", "dict")):
                pass                # (كان العدّ يُمسك الحاوية؛ بلا عدّ لا يزيلها استدعاء)
            elif crossing is not None and for_read:
                container_val = self.materialize(container_val, container_type)
                crossing = None
            elif crossing is not None:
                old_base = self.storage_base(crossing)
        idx_val, idx_type = self.eval_expr(node.index_expr)
        if lang_types.is_integer(idx_type):
            # الفهرس أي صحيح يُحوَّل إلى عدد64 (والطبيعي64 فوق 2^63 خطأ مدى)؛ ومفتاح القاموس إلى نوع مفاتيحه
            wanted = (container_type[1] if isinstance(container_type, tuple) and container_type[0] == "dict"
                      else "int")
            if wanted != idx_type and lang_types.is_integer(wanted):
                idx_val, idx_type = self.numeric_cast(idx_val, idx_type, wanted, node), wanted
        if old_base is not None:
            b = self.builder
            moved = b.sub(self.storage_base(crossing), old_base)
            container_val = b.inttoptr(b.add(b.ptrtoint(container_val, I64), moved), container_val.type)
        self._crossing = crossing       # عبور مسار الحاوية، لا ما تركه تقييم الفهرس
        return container_val, container_type, idx_val, idx_type

    def check_freed_container(self, val, vtype, key, node, label):
        """
        قائمة أو قاموس يُقرأ من موضع يحرره البرنامج في مكان ما (حرر يجعله لاشيء): لاشيء خطأ تشغيل لا سقوط. المحلل جمع
        هذه المواضع (program.freed_containers)، فما لا يُحرَّر أبداً لا فحص عليه.
        """
        if self._null_compare or not (isinstance(vtype, tuple) and vtype[0] in ("list", "dict")):
            return val
        freed = getattr(getattr(self, "program", None), "freed_containers", None)
        b = self.builder
        if freed is None or key in freed:
            self.emit_runtime_error_if(b.icmp_unsigned("==", val, ir.Constant(val.type, None)), node,
                                       f"the container '{label}' was used after it was freed (its value is nil)")
        if self.debug_mem:
            # الكاشف: حاوية حُرّرت عبر اسم آخر (أو أُعيدت ساحتها) رأسها محرَّر: «بعد التحرير» لا قراءة نفايات
            with b.if_then(b.icmp_unsigned("!=", val, ir.Constant(val.type, None))):
                header = self.mem_header(b.gep(b.bitcast(val, I8P), [I64(-8)]))
                self.emit_runtime_error_if(self.mem_is_freed(header), node,
                                           f"using the list or the map after it was freed ({self.freed_history()})",
                                           lambda: self.mem_lines(header))
        return val

    def check_loop_container(self, node, iter_val, iter_type):
        """
        لكل على قائمة أو قاموس (0.13.0، design-memory-visibility القسم 13): الحلقة تحمل مقبض الحاوية، فتحريرها في الجسم
        كان يُقرأ بعده رأس محرَّر (سقوط في وضع الكاشف). في كل دورة: إن كان ما يُكرَّر عليه متغيراً أُعيدت قراءته بفحوصه
        (check_freed_container: لاشيء بعد حرر بالاسم نفسه E0428 في كل الأوضاع لما يُحرَّر في البرنامج، والرأس المحرَّر E0429
        في الكاشف)؛ وفي الكاشف يُفحص رأس المقبض الذي تحمله الحلقة نفسه (حُرّر عبر اسم آخر، أو أُعيد إسناد المتغير بعد تحريره).
        """
        source = node.iterable_expr
        if isinstance(source, VarNode):
            self.eval_expr(source)
        if self.debug_mem:
            b = self.builder
            with b.if_then(b.icmp_unsigned("!=", iter_val, ir.Constant(iter_val.type, None))):
                header = self.mem_header(b.gep(b.bitcast(iter_val, I8P), [I64(-8)]))
                self.emit_runtime_error_if(self.mem_is_freed(header), source,
                                           f"using the list or the map after it was freed ({self.freed_history()})",
                                           lambda: self.mem_lines(header))

    def freed_history(self):
        if self.file_label is not None:
            return "it was made at %s:%d and freed at %s:%d"
        return "it was made on line %d and freed on line %d"

    def check_str_live(self, val, node):
        """الكاشف (0.10.0): نص مخزنه حُرّر (بحرر، أو اعد لساحته) خطأ تشغيل «بعد التحرير»، ولو كان عرضاً عليه."""
        if not self.debug_mem:
            return
        b = self.builder
        owner = b.extract_value(val, 2)
        with b.if_then(b.icmp_unsigned("!=", owner, ir.Constant(I8P, None))):
            header = self.mem_header(owner)
            self.emit_runtime_error_if(self.mem_is_freed(header), node,
                                       f"using the str after it was freed ({self.freed_history()})",
                                       lambda: self.mem_lines(header))

    def emit_bounds_check(self, idx_val, count_i64, node):
        if self._unchecked or not self.check_bounds:
            return                      # بلا_فحص (داخل منطقة خطر) أو --fast: الفهرس على عاتق كاتبه
        b = self.builder
        bad = b.or_(b.icmp_signed("<", idx_val, I64(0)), b.icmp_signed(">=", idx_val, count_i64))
        self.emit_runtime_error_if(bad, node, "the index %lld is out of bounds (the size is %lld)", [idx_val, count_i64])

    def eval_slot(self, node):
        """يرجع (مؤشر موضع التخزين، النوع) لمتغير أو حقل هيكل أو عنصر بالفهرس."""
        b = self.builder

        if isinstance(node, VarNode):
            info = self.lookup_var(node.name, node)
            self._crossing = None
            return info["ptr"], info["type"]

        if isinstance(node, FuncCallNode):
            builtin = resolve_builtin(node.name, self.symbol_table)
            if builtin is None or builtin.special != "deref":
                raise self.error("this call's result is not a place that can be modified", node)
            return self.deref_slot(node)

        if isinstance(node, GetFieldNode):
            obj_ptr, obj_type = self.eval_expr(node.obj_expr)
            obj_ptr, obj_type = self.struct_base(obj_ptr, obj_type, node)
            if not (isinstance(obj_type, tuple) and obj_type[0] == "struct"):
                raise self.error(f"the type '{type_to_arabic(obj_type)}' has no fields", node)
            struct_name = obj_type[1]
            field_names, field_types = self.struct_layout(obj_type)
            if node.field_name not in field_names:
                raise self.error(
                    f"the struct '{struct_name}' has no field named '{node.field_name}'", node,
                    hint=did_you_mean(node.field_name, field_names),
                )
            field_idx = field_names.index(node.field_name)
            return b.gep(obj_ptr, [I32(0), I32(field_idx)]), field_types[field_idx]

        if isinstance(node, IndexNode):
            return self.index_slot(*self.eval_container_and_index(node), node)

        raise self.error("this expression is not a place that can be modified", node)

    def struct_base(self, obj_val, obj_type, node):
        """
        الهيكل الذي يُقرأ حقله: الكائن نفسه، أو (الفك التلقائي الذي علّقه المحلل على العقدة) الخانة
        التي يشير إليها مؤشر إلى هيكل، بعد فحص أنه ليس فارغاً. الخانة لا تتحرك.
        """
        if getattr(node, "sem_deref", False):
            self.require_pointer(obj_val, node)
            self._crossing = None
            return obj_val, obj_type[1]
        return obj_val, obj_type

    def require_pointer(self, ptr, node):
        """فك مؤشر فارغ خطأ تشغيل (بدل الانهيار)."""
        is_null = self.builder.icmp_unsigned("==", ptr, ir.Constant(ptr.type, None))
        self.emit_runtime_error_if(
            is_null, node, "dereferencing a pointer whose value is nil (check it first: pointer != nil)",
        )
        if self.debug_mem:
            header = self.mem_header(ptr)
            self.emit_runtime_error_if(
                self.mem_is_freed(header), node,
                "using a pointer after it was freed: " + self.mem_history_text(),
                lambda: self.mem_lines(header),
            )
        return ptr

    # ---------------------------------------------------------------- --debug-mem
    # رأس الخانة في وضع الكشف، قبل ما يراه البرنامج مباشرة (64 بايتاً، فيبقى المحتوى مُحاذى):
    #   { الحالة i64، عدّاد موضع الإنشاء i64*، سطر الإنشاء i32، سطر التحرير i32، ملف الإنشاء i8*،
    #     ملف التحرير i8* (لبرنامج متعدد الملفات)، حجم ما يراه البرنامج i64، المخصص المالك i8*، التالي i8* }
    # المالك والتالي لكتل المخصصات (allocators.py): خانة جديد() بلا مخصص مالكها لاشيء. والعدّاد لكتلة مخصص
    # يشير إلى عدد كتله الحية، وتليه بايتاتها.
    MEM_HEADER = ir.LiteralStructType([I64, I64.as_pointer(), I32, I32, I8P, I8P, I64, I8P, I8P])
    MEM_HEADER_BYTES = 64
    MEM_LIVE = 0x4C495645           # خانة حية
    MEM_FREED = 0x46524545          # خانة محرَّرة (ذاكرتها محجورة لا تُعاد، فيبقى رأسها مقروءاً)

    def mem_header(self, ptr):
        b = self.builder
        raw = b.gep(b.bitcast(ptr, I8P), [I64(-self.MEM_HEADER_BYTES)])
        return b.bitcast(raw, self.MEM_HEADER.as_pointer())

    def mem_tracked(self, header):
        """رأس كشف حقيقي (حالته حية أو محرَّرة)؛ وإلا ذاكرة لم يحجزها الكاشف (من C، أو مخزن_ثابت)."""
        b = self.builder
        state = b.load(b.gep(header, [I32(0), I32(0)]))
        return b.or_(b.icmp_unsigned("==", state, I64(self.MEM_LIVE)), b.icmp_unsigned("==", state, I64(self.MEM_FREED)))

    MEM_FILLED = 0xDFDFDFDFDFDFDFDF  # رأس كتلة داخل ذاكرة حُرّرت فمُلئت (ساحة أُعيدت قطعها إلى أصلها): محرَّرة كذلك

    def mem_is_freed(self, header):
        b = self.builder
        state = b.load(b.gep(header, [I32(0), I32(0)]))
        return b.or_(b.icmp_unsigned("==", state, I64(self.MEM_FREED)), b.icmp_unsigned("==", state, I64(self.MEM_FILLED)))

    def mem_history_text(self):
        """صيغة «أين أُنشئت الخانة وأين حُرّرت» لرسائل الكشف؛ مع اسم الملف في برنامج متعدد الملفات."""
        if self.file_label is not None:
            return "the slot was made at %s:%d and freed at %s:%d"
        return "the slot was made on line %d and freed on line %d"

    def mem_lines(self, header):
        b = self.builder
        field = lambda index: b.load(b.gep(header, [I32(0), I32(index)]))
        if self.file_label is not None:
            return [field(4), field(2), field(5), field(3)]
        return [field(2), field(3)]

    def mem_site(self, node, pointer_type, cell_ty):
        """عدّاد الخانات الحية لموضع جديد() هذا (سطره ونوعه)، مشترك بين نسخ الدالة التي فيها الموضع."""
        key = (self.file_label or "", getattr(node, "line", 0), type_to_arabic(pointer_type))
        site = self._mem_sites.get(key)
        if site is None:
            # زوج: عدد الحيّ من هذا الموضع، ثم بايتاته (الكتل تختلف أحجامها فلا تُحسب البايتات من العدد)
            pair_ty = ir.ArrayType(I64, 2)
            pair = ir.GlobalVariable(self.module, pair_ty, name=self.module.get_unique_name("_mem_site"))
            pair.linkage = "internal"
            pair.initializer = ir.Constant(pair_ty, [0, 0])
            site = self._mem_sites[key] = {"counter": pair.gep([I32(0), I32(0)]), "bytes": pair.gep([I32(0), I32(1)]),
                                           "cell_ty": cell_ty}
        return site

    def mem_register(self, raw, size, node, pointer_type, cell_ty):
        """
        وضع الكشف: يملأ رأس خانة أو كتلة حُجزت للتو (raw: بدايتها مع الرأس؛ size: بايتات ما يراه البرنامج) ويعدّها
        في موضع إنشائها. يرجع عنوان ما يراه البرنامج (i8*). الحجم في الرأس: به تُفحص حدود م[ف] وطول الشريحة.
        """
        b = self.builder
        site = self.mem_site(node, pointer_type, cell_ty)
        header = b.bitcast(raw, self.MEM_HEADER.as_pointer())
        b.store(I64(self.MEM_LIVE), b.gep(header, [I32(0), I32(0)]))
        b.store(site["counter"], b.gep(header, [I32(0), I32(1)]))
        line, file_name = self.site(node)
        b.store(line, b.gep(header, [I32(0), I32(2)]))
        b.store(I32(0), b.gep(header, [I32(0), I32(3)]))
        b.store(file_name, b.gep(header, [I32(0), I32(4)]))
        b.store(size, b.gep(header, [I32(0), I32(6)]))
        b.store(ir.Constant(I8P, None), b.gep(header, [I32(0), I32(7)]))     # بلا مخصص مالك
        b.store(ir.Constant(I8P, None), b.gep(header, [I32(0), I32(8)]))
        b.store(b.add(b.load(site["counter"]), I64(1)), site["counter"])
        b.store(b.add(b.load(site["bytes"]), size), site["bytes"])
        b.store(b.add(b.load(self.mem_total()), I64(1)), self.mem_total())
        return b.gep(raw, [I64(self.MEM_HEADER_BYTES)])

    def mem_total(self):
        if self._mem_total is None:
            self._mem_total = ir.GlobalVariable(self.module, I64, name="_mem_total")
            self._mem_total.linkage = "internal"
            self._mem_total.initializer = I64(0)
        return self._mem_total

    def emit_mem_report(self):
        """تقرير الذاكرة عند النهاية الطبيعية للبرنامج (على stderr): ما لم يُحرَّر من الخانات، بموضع إنشائها."""
        b = self.builder
        text = lambda t: self.string_pool.get_global_string_ptr(b, t)
        self.target.flush_output(self, b)
        sites = sorted(self._mem_sites.items())
        if not sites:
            return                      # برنامج بلا جديد(): لا تقرير
        live = [(key, site, b.load(site["counter"])) for key, site in sites]
        total_live, total_bytes = I64(0), I64(0)
        for _key, site, count in live:
            total_live = b.add(total_live, count)
            total_bytes = b.add(total_bytes, b.load(site["bytes"]))
        clean_bb = self.current_func.append_basic_block("mem_clean")
        leak_bb = self.current_func.append_basic_block("mem_leak")
        done_bb = self.current_func.append_basic_block("mem_done")
        some_bb = self.current_func.append_basic_block("mem_some")
        # لم تُحجز أي خانة في هذا التشغيل: لا تقرير
        b.cbranch(b.icmp_signed("==", b.load(self.mem_total()), I64(0)), done_bb, some_bb)
        b.position_at_end(some_bb)
        b.cbranch(b.icmp_signed("==", total_live, I64(0)), clean_bb, leak_bb)

        b.position_at_end(clean_bb)
        self.target.error_printf(self, b, [text("[memory] every slot was freed (%lld of them).\n"), b.load(self.mem_total())])
        b.branch(done_bb)

        b.position_at_end(leak_bb)
        self.target.error_printf(self, b, [text("[memory] slots not freed: %lld of %lld (%lld bytes)\n"),
                                 total_live, b.load(self.mem_total()), total_bytes])
        for (file_name, line, type_text), _site, count in live:
            print_bb = self.current_func.append_basic_block("mem_site")
            next_bb = self.current_func.append_basic_block("mem_next")
            b.cbranch(b.icmp_signed(">", count, I64(0)), print_bb, next_bb)
            b.position_at_end(print_bb)
            where = f"{file_name}, line {line}" if file_name else f"line {line}"
            self.target.error_printf(self, b, [text(f"  {where}: {type_text}".replace("%", "%%") + " × %lld\n"), count])
            b.branch(next_bb)
            b.position_at_end(next_bb)
        b.branch(done_bb)
        b.position_at_end(done_bb)
        return total_live               # الخانات الباقية (--debug-mem=fail)

    def deref_slot(self, call):
        """محتوى(مؤشر) كموضع: (عنوان الخانة، نوع ما فيها)، بعد فحص الفراغ."""
        ptr, ptr_type = self.eval_expr(call.args[0])
        if not is_pointer(ptr_type):
            raise self.error(f"'deref' needs a pointer but the type '{type_to_arabic(ptr_type)}' was found", call)
        self.require_pointer(ptr, call)
        self._crossing = None
        return ptr, ptr_type[1]

    def emit_new(self, node):
        """جديد(قيمة): خانة على الكومة تُنسخ إليها القيمة بقاعدة الإسناد العادية."""
        pointer_type = self.sem(node)
        pointee = pointer_type[1]
        val, val_type = self.eval_expr(node.args[0])
        val = self.coerce(val, val_type, pointee, node)
        b = self.builder
        cell_ty = get_llvm_type(pointee)
        size = self.sizeof(b, cell_ty)
        if len(node.args) > 1 and not allocators.is_default_allocator(node.args[1]):
            # جديد(قيمة, م) بمخصص صريح: الخانة منه (المحلل منع القيم المُدارة فيها)
            allocator, _ = self.eval_expr(node.args[1])
            raw = self.allocators().allocate(allocator, size, node)
            cell = self.builder.bitcast(raw, cell_ty.as_pointer(), name="cell")
            self.init_slot(val, pointee, cell)
            return cell, pointer_type
        if self.debug_mem:
            raw = b.call(self.malloc_fn, [b.add(size, I64(self.MEM_HEADER_BYTES))])
            cell = b.bitcast(self.mem_register(raw, size, node, pointer_type, cell_ty), cell_ty.as_pointer(), name="cell")
        else:
            cell = b.bitcast(b.call(self.malloc_fn, [size]), cell_ty.as_pointer(), name="cell")
        self.init_slot(val, pointee, cell)          # الخانة تملك ما فيها (docs/pointers.md، القسم 9)
        return cell, pointer_type

    def emit_free(self, node):
        """حرر(مؤشر): ينهي حياة الخانة ويعيد ذاكرتها، ويجعل الوسيط لاشيء إن كان موضعاً."""
        target = node.args[0]
        b = self.builder
        slot = None
        piece = None
        if self.sem(target) == "str":
            self.emit_free_str(node)
            return
        if isinstance(self.sem(target), tuple) and self.sem(target)[0] in ("list", "dict"):
            self.emit_free_container(node)
            return
        if is_slice(self.sem(target)):
            # شريحة من احجز: تُحرَّر كتلتها (مالكها)، والشريحة تُفرَّغ في موضعها
            piece, piece_type = self.eval_expr(target)
            b = self.builder
            owner = b.load(b.gep(piece, [I32(0), I32(2)]))
            data = b.bitcast(b.load(b.gep(piece, [I32(0), I32(0)])), I8P)
            self.emit_runtime_error_if(b.icmp_unsigned("==", owner, ir.Constant(I8P, None)), node,
                                       "freeing a slice that owns no block (empty, or already freed, or from raw_slice)")
            b = self.builder
            self.emit_runtime_error_if(b.icmp_unsigned("!=", data, owner), node,
                                       "freeing part of a block: free the whole slice that alloc returned")
            b = self.builder
            ptr_type = ("ptr", piece_type[1])
            ptr = b.bitcast(owner, get_llvm_type(ptr_type))
        elif getattr(node, "sem_free_nulls", False):
            slot, ptr_type = self.eval_slot(target)
            ptr = self.builder.load(slot)
        else:
            ptr, ptr_type = self.eval_expr(target)
        if not is_pointer(ptr_type):
            raise self.error(f"'free' needs a pointer but the type '{type_to_arabic(ptr_type)}' was found", node)
        b = self.builder
        is_null = b.icmp_unsigned("==", ptr, ir.Constant(ptr.type, None))
        self.emit_runtime_error_if(is_null, node, "freeing a pointer whose value is nil (was it freed before?)")
        b = self.builder
        if len(node.args) > 1 and not allocators.is_default_allocator(node.args[1]):
            # حرر(ص, م) بمخصص صريح (المحلل منع القيم المُدارة في خانته: لا شيء يُتخلى عنه)
            allocator, _ = self.eval_expr(node.args[1])
            self.allocators().free(allocator, ptr, node)
            if slot is not None:
                self.builder.store(ir.Constant(ptr.type, None), slot)
            if piece is not None:
                self.empty_slice(piece)
            return
        if self.debug_mem:
            header = self.mem_header(ptr)
            self.emit_runtime_error_if(
                self.mem_is_freed(header), node,
                "a double free: " + self.mem_history_text(),
                lambda: self.mem_lines(header),
            )
            b = self.builder
            owner = b.load(b.gep(header, [I32(0), I32(7)]))
            if self._allocators is not None:
                # كتلة من مخصص صريح لا تُحرَّر بالافتراضي
                foreign = b.and_(b.icmp_unsigned("!=", owner, ir.Constant(I8P, None)),
                                 b.icmp_unsigned("!=", owner, self._allocators.default_value()))
                self.emit_runtime_error_if(
                    foreign, node, "freeing with the default allocator a slot allocated from another one: free it with that one, free(pointer, allocator)")
                b = self.builder
            # الذاكرة لا تُعاد (حجر): العنوان لا يُعطى لخانة أخرى، ورأسها يبقى شاهداً على تحريرها
            b.store(I64(self.MEM_FREED), b.gep(header, [I32(0), I32(0)]))
            line, file_name = self.site(node)
            b.store(line, b.gep(header, [I32(0), I32(3)]))
            b.store(file_name, b.gep(header, [I32(0), I32(5)]))
            counter = b.load(b.gep(header, [I32(0), I32(1)]))
            b.store(b.sub(b.load(counter), I64(1)), counter)
            held = b.gep(counter, [I64(1)])                 # بايتات الموضع تلي عدده (mem_site)
            b.store(b.sub(b.load(held), b.load(b.gep(header, [I32(0), I32(6)]))), held)
        else:
            b.call(self.extern("free", ir.FunctionType(VOID, [I8P])), [b.bitcast(ptr, I8P)])
        if slot is not None:
            b.store(ir.Constant(ptr.type, None), slot)
        if piece is not None:
            self.empty_slice(piece)

    def emit_free_container(self, node):
        """
        حرر(ق[, م]): يعيد بيانات القائمة أو القاموس ورأسه إلى مخصصه، والمتغير يصير لاشيء. لا يتبع ما في الحاوية
        (قائمة قوائم تبقى قوائمها). مخصص صريح غير الذي حجزها خطأ تشغيل.
        """
        target = node.args[0]
        if getattr(node, "sem_free_nulls", False):
            slot, ctype = self.eval_slot(target)
            box = self.builder.load(slot)
        else:
            slot = None
            box, ctype = self.eval_expr(target)
        b = self.builder
        self.emit_runtime_error_if(b.icmp_unsigned("==", box, ir.Constant(box.type, None)), node,
                                   "freeing a container whose value is nil (was it freed before?)")
        b = self.builder
        if len(node.args) > 1 and not allocators.is_default_allocator(node.args[1]):
            allocator, _ = self.eval_expr(node.args[1])
            self.emit_runtime_error_if(b.icmp_unsigned("!=", box_allocator(self.builder, box), allocator), node,
                                       "freeing a container with an allocator other than the one that allocated it")
        if self.debug_mem:
            # رأس الحاوية حُجز متتبَّعاً: حاوية حُرّرت عبر اسم آخر تحريرٌ مزدوج من المستخدم (لا خطأ داخلي)
            raw = self.builder.gep(self.builder.bitcast(box, I8P), [I64(-8)])
            self.emit_runtime_error_if(self.mem_is_freed(self.mem_header(raw)), node,
                                       "a double free: the container was already freed (under another name holding it)")
        self.builder.call(self.box_free_fn(ctype), [self.builder.bitcast(box, I8P)])
        if self.debug_mem:
            # الرأس شاهد على موضع التحرير (رسالة «بعد التحرير»): الإعادة الداخلية لا تعرف السطر
            b = self.builder
            header = self.mem_header(b.gep(b.bitcast(box, I8P), [I64(-8)]))
            line, file_name = self.site(node)
            b.store(line, b.gep(header, [I32(0), I32(3)]))
            b.store(file_name, b.gep(header, [I32(0), I32(5)]))
        if slot is not None:
            self.builder.store(ir.Constant(box.type, None), slot)

    def emit_free_str(self, node):
        """
        حرر(نص[, م]): يعيد مخزن النص إلى مخصصه، والنص يصير لاشيء. نص لا مخزن له (حرفيّ، أو جزء لا يبدأ عند أول مخزنه)
        خطأ تشغيل. نصوص أخرى في المخزن نفسه (ما أُلحق به في مكانه) تصير على ذاكرة محرَّرة: على كاتبها.
        """
        target = node.args[0]
        b = self.builder
        if getattr(node, "sem_free_nulls", False):
            slot, _ = self.eval_slot(target)
            text = self.builder.load(slot)
        else:
            slot = None
            text, _ = self.eval_expr(target)
        b = self.builder
        owner = b.extract_value(text, 2)
        self.emit_runtime_error_if(b.icmp_unsigned("==", owner, ir.Constant(I8P, None)), node,
                                   "freeing a str that owns no buffer (a literal, or nil, or already freed)")
        if self.debug_mem:
            # الكاشف: مخزن حُرّر عبر اسم آخر تحرير مزدوج (قبل فحص «الجزء»: المخزن المحرَّر مملوء فلا يُقرأ طوله)
            self.emit_runtime_error_if(self.mem_is_freed(self.mem_header(owner)), node,
                                       "a double free: the str was already freed (under another name holding it)")
        b = self.builder
        start = b.gep(owner, [I64(STR_BUF_HEAD)])
        used = b.load(b.bitcast(b.gep(owner, [I64(8)]), I64.as_pointer()))
        whole = b.and_(b.icmp_unsigned("==", b.extract_value(text, 0), start),
                       b.icmp_unsigned("==", b.extract_value(text, 1), used))
        self.emit_runtime_error_if(b.not_(whole), node,
                                   "freeing part of a str: free the str that fills its buffer (not a part of it and not one appended after it), or it was already freed under another name")
        b = self.builder
        if len(node.args) > 1 and not allocators.is_default_allocator(node.args[1]):
            allocator, _ = self.eval_expr(node.args[1])
            self.allocators().free(allocator, owner, node)
        elif self.debug_mem:
            # وضع الكشف: التحرير المزدوج (نص آخر في المخزن نفسه حُرّر) خطأ تشغيل
            runtime = self.allocators()
            runtime.free(runtime.default_value(), owner, node)
        else:
            self.str_free_buffer(self.builder, text)
        if slot is not None:
            self.builder.store(self.STR_NULL, slot)

    def empty_slice(self, piece):
        """الشريحة بعد تحرير كتلتها: فارغة بلا مالك (تساوي لاشيء)."""
        b = self.builder
        for index in range(3):
            field = b.gep(piece, [I32(0), I32(index)])
            b.store(ir.Constant(field.type.pointee, None), field)

    def index_slot(self, container_val, container_type, idx_val, idx_type, node):
        """موضع حاوية[فهرس] بعد تقييم الطرفين، مع فحص الحدود أو وجود المفتاح وقت التشغيل."""
        if container_type == "str":
            self._crossing = None
            return self.eval_string_index(container_val, idx_val, idx_type, node)

        if not isinstance(container_type, tuple):
            raise self.error(f"the type '{type_to_arabic(container_type)}' does not support indexing", node)
        kind = container_type[0]

        if kind in ("ptr", "slice"):
            return self.low_level_slot(container_val, container_type, idx_val, node)
        if kind == "dict":
            self._crossing = (container_val, "dict")
            return self.dict_lookup_slot(container_val, container_type, idx_val, idx_type, node)

        if idx_type != "int":
            raise self.error(f"a list's or an array's index must be an integer, not '{type_to_arabic(idx_type)}'", node)
        elem_type = container_type[1]
        if kind == "array":
            # المصفوفة جزء من موضع حاويتها: العبور هو ما تركه تقييم الحاوية
            self.emit_bounds_check(idx_val, I64(container_type[2]), node)
            elem_ptr = self.builder.gep(container_val, [I32(0), idx_val])
        elif kind == "list":
            self._crossing = (container_val, "list")
            p_data = self.builder.gep(container_val, [I32(0), I32(0)])
            p_count = self.builder.gep(container_val, [I32(0), I32(1)])
            count = self.builder.zext(self.builder.load(p_count), I64)
            self.emit_bounds_check(idx_val, count, node)
            data_ptr = self.builder.load(p_data)
            elem_ptr = self.builder.gep(data_ptr, [idx_val])
            # TBAA (0.13.0، analysis-0.9.1 القسم 4.4): كتابة عنصر كسر لا تغيّر رأس قائمة، فيُرفع الطول والمؤشر من الحلقة
            self.tbaa_mark(p_count, "list.count")
            self.tbaa_mark(p_data, "list.data")
            if elem_type in lang_types.FLOAT_TYPES:
                # عنصر كسر وحده: وسم الأعداد الصحيحة والمنطقي لم يُظهر كسباً مقيساً (الغربال 0.368 ← 0.377، docs/performance.md)
                self.tbaa_mark(elem_ptr, "elem." + elem_type)
        else:
            raise self.error(f"the type '{type_to_arabic(container_type)}' does not support indexing", node)
        return elem_ptr, elem_type

    TBAA_TYPES = ("list.count", "list.data", "elem.float", "elem.f32")

    def tbaa_mark(self, ptr, tag):
        """موضع تُوسم به كل قراءة وكتابة عبره (tbaa_apply قبل طباعة الوحدة). ما لم يُوسم يبقى «قد يطابق كل شيء»."""
        self._tbaa_marks[id(ptr)] = (ptr, tag)

    def tbaa_apply(self):
        """
        بيانات TBAA بسيطة: جذر وأربعة أنواع متجاورة (طول القائمة، مؤشر بياناتها، عنصر كسر64، عنصر كسر32) لا يطابق
        أحدها الآخر. تُوسم القراءة والكتابة التي مؤشرها موضع موسوم (index_slot)؛ ووقت التشغيل
        والنسخ (memcpy) بلا وسم، فيبقى «قد يطابق كل شيء». عناصر القائمة الواحدة من نوع واحد، فلا يُقرأ موضع بنوعين.
        """
        if not self._tbaa_marks:
            return
        m = self.module
        root = m.add_metadata([ir.MetaDataString(m, "meem tbaa")])
        tags = {}
        for name in self.TBAA_TYPES:
            node = m.add_metadata([ir.MetaDataString(m, name), root, ir.Constant(I64, 0)])
            tags[name] = m.add_metadata([node, node, ir.Constant(I64, 0)])
        for fn in m.functions:
            for block in fn.blocks:
                for instr in block.instructions:
                    if instr.opname == "load":
                        ptr = instr.operands[0]
                    elif instr.opname == "store":
                        ptr = instr.operands[1]
                    else:
                        continue
                    mark = self._tbaa_marks.get(id(ptr))
                    if mark is not None and mark[0] is ptr:
                        instr.set_metadata("tbaa", tags[mark[1]])

    def storage_base(self, crossing):
        """عنوان مخزن عناصر القائمة أو قيم القاموس الآن (يتغير إن كبرت الحاوية)."""
        header, kind = crossing
        field = 0 if kind == "list" else 1
        return self.builder.ptrtoint(self.builder.load(self.builder.gep(header, [I32(0), I32(field)])), I64)

    def eval_string_index(self, str_val, idx_val, idx_type, node):
        """نص[ف]: الحرف رقم ف (بعدد الأحرف لا البايتات) كقيمة 'char' في موضع مؤقت."""
        if idx_type != "int":
            raise self.error(f"a str's index must be an integer, not '{type_to_arabic(idx_type)}'", node)
        text, size = self.require_str(str_val, node)
        b = self.builder
        # مرور واحد على النص يجد الحرف ويكشف الخروج عن الحدود؛ الطول يُحسب للرسالة في مسار الخطأ وحده
        offset = b.call(self.runtime("utf8_offset_checked"), [text, size, idx_val])
        self.emit_runtime_error_if(b.icmp_signed("<", offset, I64(0)), node, "the index %lld is outside the str's bounds (the length is %lld)",
                                   lambda: [idx_val, self.builder.call(self.get_utf8_len_fn(), [text, size])])
        slot = self.alloca(I32, name="str_char")
        self.builder.store(self.builder.call(self.runtime("utf8_decode"), [self.builder.gep(text, [offset])]), slot)
        return slot, "char"

    def eval_logical(self, node):
        """'و' / 'او' بتقييم مختصر: الطرف الأيمن لا يُقيَّم إن حسم الأيسر النتيجة."""
        is_and = node.op == "and"

        def operand(expr):
            val, vtype = self.eval_expr(expr)
            if vtype != "bool":
                raise self.error(
                    f"the logical operator '{node.op}' needs boolean values but the type '{type_to_arabic(vtype)}' was found",
                    node,
                )
            return val

        left = operand(node.left)
        left_bb = self.builder.block
        rhs_bb = self.current_func.append_basic_block("logic_rhs")
        end_bb = self.current_func.append_basic_block("logic_end")
        if is_and:
            self.builder.cbranch(left, rhs_bb, end_bb)
        else:
            self.builder.cbranch(left, end_bb, rhs_bb)

        self.builder.position_at_end(rhs_bb)
        right = operand(node.right)
        right_bb = self.builder.block     # قد يكون الطرف الأيمن أنشأ كتلاً جديدة
        self.builder.branch(end_bb)

        self.builder.position_at_end(end_bb)
        result = self.builder.phi(I1, name="and_tmp" if is_and else "or_tmp")
        result.add_incoming(I1(0 if is_and else 1), left_bb)
        result.add_incoming(right, right_bb)
        return result, "bool"

    def shadow_check(self, node, gen_type):
        """وضع الظل: هل النوع الذي استنتجه المولّد هو ما علّقه المحلل الدلالي على العقدة؟"""
        if getattr(node, "synthetic", False):
            return                      # عقدة أنشأها المولّد نفسه، لم يرها المحلل
        self.shadow_checked += 1
        sem_type = getattr(node, "sem_type", _MISSING)
        where = (getattr(node, "line", 0), getattr(node, "column", 0), type(node).__name__)
        if sem_type is _MISSING:
            self.shadow_findings.setdefault(where + ("unannotated",), f"codegen: {type_to_arabic(gen_type)}")
        elif sem_type != gen_type:
            self.shadow_findings.setdefault(
                where + ("mismatch",),
                f"analyzer: {type_to_arabic(sem_type)} | codegen: {type_to_arabic(gen_type)}",
            )

    def shadow_compare(self, node, attr, gen_type, kind):
        """وضع الظل لأنواع المتغيرات: نوع علّقه المحلل على الجملة (attr) مقابل ما سجّله المولّد."""
        sem_type = getattr(node, attr, _MISSING)
        where = (getattr(node, "line", 0), getattr(node, "column", 0), type(node).__name__)
        self.shadow_checked += 1
        if sem_type is _MISSING:
            self.shadow_findings.setdefault(where + ("unannotated",), f"({kind}) codegen: {type_to_arabic(gen_type)}")
        elif sem_type != gen_type:
            self.shadow_findings.setdefault(
                where + (kind,),
                f"analyzer: {type_to_arabic(sem_type)} | codegen: {type_to_arabic(gen_type)}",
            )

    def shadow_write(self):
        import json
        with open(self.shadow_path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"checked": self.shadow_checked}, ensure_ascii=False) + "\n")
            for (line, column, node, kind), detail in sorted(self.shadow_findings.items()):
                f.write(json.dumps(
                    {"kind": kind, "line": line, "column": column, "node": node, "detail": detail},
                    ensure_ascii=False) + "\n")

    def eval_expr(self, node):
        prev = self.current_node
        self.current_node = node
        try:
            res = self._eval_expr(node)
            if not isinstance(node, (GetFieldNode, IndexNode)):
                self._crossing = None       # قيمة ليست موضعاً داخل حاوية
            if self.shadow_path:
                self.shadow_check(node, res[1])
            cast = getattr(node, "sem_cast", None)
            if cast is not None and res[1] != cast:
                # وسيط مدمجة يتسع في النوع الذي تنتظره (المحلل: accepts_number)
                res = (self.coerce(res[0], res[1], cast, node), cast)
            kind = getattr(node, "free_after_use", None)
            if kind and self.temp_frames and res[0] is not None:
                self.temp_frames[-1].append((res[0], res[1], kind, node))     # يُعاد بعد مستهلكه (with_temps)
        except CompilerError:
            raise
        except Exception as e:
            raise self.wrap_internal_error(e, node) from e
        finally:
            self.current_node = prev
        return res

    def is_private_local(self, node):
        """
        موضع لا يغيّره استدعاءٌ أثناء الجملة: متغير محلي في دالته، أو ثابت مستورد، أو متغير عام لا تصرّح أي
        دالة بأنها تسند إليه (عام س)؛ وحقل هيكل أو عنصر مصفوفة بالقيمة داخل موضع كذلك. ما يُبلغ عبر قائمة أو
        قاموس أو مؤشر ليس خاصاً: الحاوية قد يراها غير هذه الجملة.
        """
        if isinstance(node, VarNode):
            if getattr(node, "sem_module", None) is not None:
                return True
            if isinstance(self.symbol_table.get(node.name)["ptr"], ir.AllocaInstr):
                return True
            return node.name not in self.global_decl_names
        if isinstance(node, GetFieldNode):
            base_type = getattr(node.obj_expr, "sem_type", None)
            return (isinstance(base_type, tuple) and base_type[0] == "struct"
                    and self.is_private_local(node.obj_expr))
        if isinstance(node, IndexNode) and not isinstance(node.var_name, str):
            base_type = getattr(node.var_name, "sem_type", None)
            return (isinstance(base_type, tuple) and base_type[0] == "array"
                    and self.is_private_local(node.var_name))
        return False

    def _eval_expr(self, node):
        b = self.builder

        const = getattr(node, "sem_const", None)
        if const is not None:
            # حرفية تكيّفت مع النوع المطلوب (المحلل: adapt_literal)، وفُحص مداها عند الترجمة
            t, value = const
            ty = get_llvm_type(t)
            if lang_types.is_integer(t) and value >= 1 << (ty.width - 1):
                value -= 1 << ty.width          # طبيعي64 فوق 2^63: بتاته نفسها
            return ir.Constant(ty, value), t
        if isinstance(node, NumberNode):
            return I64(node.value), "int"
        elif isinstance(node, FloatNode):
            return DOUBLE(node.value), "float"
        elif isinstance(node, StringNode):
            return self.str_literal(node.value), "str"
        elif isinstance(node, CharNode):
            return I32(ord(node.value)), "char"
        elif isinstance(node, BoolNode):
            return I1(1 if node.value else 0), "bool"
        elif isinstance(node, NoneNode):
            return ir.Constant(I8P, None), "none"

        elif isinstance(node, DefaultAllocatorNode):
            return self.allocators().default_value(), "allocator"

        elif isinstance(node, ErrorValueNode):
            return I32(node.sem_error_code), "error"

        elif isinstance(node, TupleNode):
            return self.eval_tuple(node)

        elif isinstance(node, GetFieldNode) and getattr(node, "sem_enum_value", None) is not None:
            enum_nm, member_idx = node.sem_enum_value
            if lang_types.is_tagged_union(enum_nm):
                # عضو بلا حمولة: أنشئ هيكل {وسم, حمولة صفرية} في الذاكرة
                tu_type = get_llvm_type(("enum", enum_nm))
                tu_ptr = self.alloca(tu_type, name=f"tu_{enum_nm}_{member_idx}")
                b = self.builder
                b.store(I64(member_idx), b.gep(tu_ptr, [I32(0), I32(0)]))
                # تصفير كامل الحمولة
                payload_ptr = b.gep(tu_ptr, [I32(0), I32(1)])
                n_bytes = tu_type.elements[1].count
                b.store(ir.Constant(ir.ArrayType(ir.IntType(8), n_bytes),
                                    [ir.Constant(ir.IntType(8), 0)] * n_bytes), payload_ptr)
                return tu_ptr, ("enum", enum_nm)
            return self.enum_const(enum_nm, member_idx), ("enum", enum_nm)

        elif isinstance(node, FuncCallNode) and getattr(node, "sem_enum_conversion", None) is not None:
            name = node.sem_enum_conversion
            val, _ = self.eval_expr(node.args[0])
            b = self.builder
            values = lang_types.enum_values(name)
            if values == list(range(len(values))):
                outside = b.or_(b.icmp_signed("<", val, I64(0)), b.icmp_signed(">=", val, I64(len(values))))
            else:
                # قيم مكتوبة (0.14.0): العدد عضو إن ساوى قيمة أحد الأعضاء
                inside = ir.Constant(ir.IntType(1), 0)
                for value in values:
                    inside = b.or_(inside, b.icmp_signed("==", val, I64(value)))
                outside = b.not_(inside)
            result_t = ("fallible", ("enum", name))
            code = b.select(outside, I32(lang_types.error_code("OutOfRange")), I32(0))
            result = b.insert_value(ir.Constant(get_llvm_type(result_t), None), code, 0)
            member = b.trunc(b.select(outside, I64(values[0]), val), get_llvm_type(("enum", name)))
            return b.insert_value(result, member, 1), result_t

        elif isinstance(node, TryNode):
            return self.eval_try(node)

        elif isinstance(node, CatchNode):
            return self.eval_catch(node)

        elif isinstance(node, ErrorContextNode):
            return self.eval_error_context(node), "error"

        elif isinstance(node, ErrorPartNode):
            # 0.19.0: خطأ قيمةٍ قد تفشل = الحقل 0 (رقم الخطأ، و0 هو nil)
            val, _ = self.eval_expr(node.value_expr)
            return b.extract_value(val, 0), ("opt", "error")

        elif isinstance(node, ValuePartNode):
            # 0.19.0: قيمة قيمةٍ قد تفشل = الحقل 1، وعند الفشل بتات صفرية (design-errors-go القرار 1د):
            # فما ترجعه دالة أو مدمجة مع خطأ لا يُقرأ قيمةً ذات معنى
            val, vtype = self.eval_expr(node.value_expr)
            inner = vtype[1] if is_fallible(vtype) else self.sem(node)
            inner_val = b.extract_value(val, 1)
            no_error = b.icmp_unsigned("==", b.extract_value(val, 0), I32(0), name="ok")
            inner_val = b.select(no_error, inner_val, ir.Constant(inner_val.type, None), name="val_or_zero")
            if self.is_aggregate(inner):
                slot = self.alloca(get_llvm_type(inner), "val_part")
                b.store(inner_val, slot)
                return slot, inner
            return inner_val, inner

        elif isinstance(node, VarNode):
            constant = getattr(node, "sem_allocator_const", None)
            if constant is not None:
                runtime = self.allocators()
                return (runtime.default_value() if constant == "default" else runtime.system_value()), "allocator"
            function = getattr(node, "sem_function", None)
            if function is not None:
                # اسم دالة بلا أقواس: مؤشر إلى نسختها بأنواع معاملاتها المعلنة
                fn_type = self.sem(node)
                llvm_func, _ = self.function_instance(function[0], function[1], fn_type[2], node)
                return llvm_func, fn_type
            info = self.lookup_var(node.name, node)
            if self.is_aggregate(info["type"]):
                return info["ptr"], info["type"]
            val = b.load(info["ptr"], name=f"load_{node.name}")
            vtype = info["type"]
            if getattr(node, "sem_unwrap", False) and lang_types.is_optional(vtype):
                # متغير مضيَّق (اذا س != لاشيء): قيمته الداخلية (القسم 14.1)
                return self.opt_value(val, vtype), vtype[1]
            # المحلل الدلالي علّم هذا الموضع «قد يُستخدم قبل إسناده»: القائمة/القاموس غير المسند
            # مؤشر فارغ، فنوقف البرنامج برسالة بدل الانهيار عند استعماله
            if getattr(node, "maybe_unassigned", False) and isinstance(vtype, tuple) and vtype[0] in ("list", "dict"):
                is_null = b.icmp_unsigned("==", val, ir.Constant(val.type, None))
                self.emit_runtime_error_if(
                    is_null, node, f"the variable '{node.name}' was used before a value was assigned to it",
                )
            elif getattr(node, "sem_module", None) is None:
                val = self.check_freed_container(val, vtype, ("var", node.name), node, node.name)
            return val, vtype

        elif isinstance(node, (FuncCallNode, StructInitNode)):
            name = node.name if isinstance(node, FuncCallNode) else node.struct_name

            builtin = resolve_builtin(name, self.symbol_table) if isinstance(node, FuncCallNode) else None
            if builtin is not None:
                if builtin.names[0] in self.TEMP_CONSUMERS:
                    return self.with_temps(node.args, node, lambda: builtin.emit(self, node))
                return builtin.emit(self, node)

            if self.symbol_table.contains_struct(name):
                return self.build_struct(node, name, b)

            elif self.symbol_table.contains_function(name):
                temp_args = getattr(node, "sem_temp_args", ())
                if temp_args:
                    # وسيط لا تحتفظ به الدالة (ملخصها، memory_check): مؤقته يُعاد بعد النداء، سطحياً (قد تخزّن عناصره)
                    return self.with_temps([node.args[i] for i in temp_args], node, lambda: self.call_function(node),
                                           shallow=True)
                return self.call_function(node)

            indirect = getattr(node, "sem_indirect", None)
            if indirect is not None:
                # استدعاء عبر متغير من نوع داله(...): القيم تُحوَّل إلى أنواع المعاملات كالاستدعاء المباشر
                callee = self.builder.load(self.lookup_var(name, node)["ptr"], name=f"load_{name}")
                arg_vals = [self.coerce(v, t, target, node)
                            for (v, t), target in zip(self.eval_all(node.args), indirect[1])]
                return self.call_value(callee, arg_vals, indirect[2])

            candidates = list(self.symbol_table.functions.keys()) + list(self.symbol_table.structs.keys())
            raise self.error(
                f"the function or struct '{name}' is not defined", node,
                hint=did_you_mean(name, candidates), length=len(name),
            )

        elif isinstance(node, CallExprNode) and getattr(node, "sem_tagged_union_ctor", None) is not None:
            # بناء تعداد موسوم: شكل.دائرة(1.0) → {وسم i64، حمولة [N x i8]}
            enum_nm, member_idx = node.sem_tagged_union_ctor
            tu_type = get_llvm_type(("enum", enum_nm))
            tu_ptr = self.alloca(tu_type, name=f"tu_{enum_nm}")
            b = self.builder
            tag_ptr = b.gep(tu_ptr, [I32(0), I32(0)])
            b.store(I64(member_idx), tag_ptr)
            # تصفير الحمولة قبل ملء حقولها: بايتات الحشو تصير محدَّدة، فمقارنة '==' المشتقة سليمة
            # (0.17.0) ولا تتبع ما تركه المكدس. العضو بلا حمولة يُصفَّر أصلاً في مساره.
            b.store(ir.Constant(tu_type.elements[1], None), b.gep(tu_ptr, [I32(0), I32(1)]))
            payload = lang_types.member_payload(enum_nm, member_idx)
            if payload:
                field_llvm_types = [get_llvm_type(ft) for _fn, ft in payload]
                payload_struct_type = ir.LiteralStructType(field_llvm_types)
                bytes_ptr = b.gep(tu_ptr, [I32(0), I32(1)])
                payload_ptr = b.bitcast(bytes_ptr, payload_struct_type.as_pointer())
                for i, (arg, (_fn, ft)) in enumerate(zip(node.args, payload)):
                    val, vtype = self.eval_expr(arg)
                    val = self.coerce(val, vtype, ft, arg)
                    field_ptr = b.gep(payload_ptr, [I32(0), I32(i)])
                    if self.is_aggregate(ft):
                        b.store(b.load(val), field_ptr)
                    else:
                        b.store(val, field_ptr)
            return tu_ptr, ("enum", enum_nm)

        elif isinstance(node, CallExprNode) and getattr(node, "sem_generic_struct", None) is not None:
            # بناء هيكل معمَّم بمعاملات نوع صريحة (0.16.0): زوج[نص, عدد64]("س", 1)
            return self.build_struct(node, node.sem_generic_struct, self.builder)

        elif isinstance(node, CallExprNode):
            # ق[0](س)، ع.ف(س): قيمة التعبير مؤشر الدالة نفسه
            ftype = node.sem_indirect
            callee, _ = self.eval_expr(node.callee)
            arg_vals = [self.coerce(v, t, target, node)
                        for (v, t), target in zip(self.eval_all(node.args), ftype[1])]
            return self.call_value(callee, arg_vals, ftype[2])

        elif isinstance(node, IndexNode):
            located = self.eval_container_and_index(node, for_read=True)
            slot, slot_type = self.index_slot(*located, node)
            if (isinstance(located[1], tuple) and located[1][0] in ("ptr", "slice")) or is_sized(slot_type):
                return self.load_element(slot, slot_type)
            val = self.check_freed_container(self.value_from_slot(slot, slot_type), slot_type, ("elem",), node, "item")
            if (isinstance(located[1], tuple) and located[1][0] == "dict" and self.temp_kind(node.index_expr) == "str"
                    and not self.is_aggregate(slot_type)):
                self.free_temp(located[2], "str", "str", node.index_expr)   # المفتاح المبني: القراءة لا تحتفظ به
            return val, slot_type

        elif isinstance(node, UncheckedNode):
            saved, self._unchecked = self._unchecked, True
            try:
                return self.eval_expr(node.expr)
            finally:
                self._unchecked = saved

        elif isinstance(node, GetFieldNode):
            slot, slot_type = self.eval_slot(node)
            if is_sized(slot_type):
                return self.load_element(slot, slot_type)       # حقل بحجم ثابت: يُمدَّد إلى عدد أو كسر
            val = self.check_freed_container(self.value_from_slot(slot, slot_type), slot_type,
                                             ("field", node.field_name), node, node.field_name)
            return val, slot_type

        elif isinstance(node, UnaryOpNode):
            val, vtype = self.eval_expr(node.expr)
            if node.op == "!" and vtype == "bool":
                return b.not_(val, name="not_tmp"), "bool"
            elif node.op == "~" and lang_types.is_integer(vtype):
                return b.not_(val, name="bitnot_tmp"), vtype
            elif node.op == "-":
                if lang_types.is_integer(vtype):
                    return self.int_arith("-", ir.Constant(val.type, 0), val, node, vtype), vtype
                elif lang_types.is_float_type(vtype):
                    return b.fsub(ir.Constant(val.type, 0.0), val, name="fneg_tmp"), vtype
            raise self.error(
                f"the operation '{node.op}' is not supported for the type '{type_to_arabic(vtype)}'", node,
            )

        elif isinstance(node, BinaryOpNode):
            if node.op in ("and", "or"):
                return self.eval_logical(node)
            parts = self.concat_parts(node)
            if parts is not None and all(isinstance(p, StringNode) for p in parts):
                # ثوابت فقط: تُطوى وقت الترجمة نصاً حرفياً (القرار 2)، بلا حجز
                return self.str_literal("".join(p.value for p in parts)), "str"
            if parts is not None:
                # '+' على نصين: مسار الدمج نفسه الذي يسلكه '..'
                text = self.with_temps(parts, node,
                                       lambda: self.emit_to_string([self.concat_part(p) for p in parts], node))
                return text, "str"

            def compute():
                l_val, l_type = self.eval_expr(node.left)
                r_val, r_type = self.eval_expr(node.right)
                return self.apply_bin_op(l_val, l_type, r_val, r_type, node.op, node)
            if node.op in ("==", "!=") and (isinstance(node.left, NoneNode) or isinstance(node.right, NoneNode)):
                # المقارنة بلاشيء هي الفحص نفسه: حاوية حُرّرت تُقارن ولا تُعد استعمالاً بعد التحرير
                saved, self._null_compare = self._null_compare, True
                try:
                    return compute()
                finally:
                    self._null_compare = saved
            if node.op in ("==", "!=", "<", ">", "<=", ">="):
                return self.with_temps((node.left, node.right), node, compute)
            return compute()

        elif isinstance(node, (ArrayNode, ListNode, DictNode)):
            return self.build_literal(node)

        raise self.error(
            f"the expression type '{type(node).__name__}' is not supported in code generation", node,
            kind=PHASE_INTERNAL,
        )

    # ===================================================================
    #  الطباعة
    # ===================================================================

    def struct_print_fn(self, struct_type):
        """دالة تطبع هيكلاً من هذا النوع (بلا سطر جديد): الاسم { حقل: قيمة, ... }"""
        name = struct_type[1]
        fn = self._struct_print_fns.get(name)
        if fn is not None:
            return fn
        llvm_ty = get_llvm_type(struct_type)
        fn = ir.Function(self.module, ir.FunctionType(VOID, [llvm_ty.as_pointer()]),
                         name=self.module.get_unique_name(f"_print_struct_{name}"))
        fn.linkage = "internal"
        self._struct_print_fns[name] = fn       # يُحجز قبل بناء جسمه: حقل قد يطبع الهيكل نفسه

        saved = (self.builder, self.alloca_builder, self.current_func)
        alloca_bb = fn.append_basic_block("allocas")
        body_bb = fn.append_basic_block("entry")
        self.alloca_builder = ir.IRBuilder(alloca_bb)
        self.builder = ir.IRBuilder(body_bb)
        self.current_func = fn
        try:
            pool = self.string_pool
            val = fn.args[0]

            def pfmt(text):
                self.builder.call(self.printf, [pool.get_global_string_ptr(self.builder, text)])

            field_names, field_types = self.struct_layout(struct_type)
            is_tuple = name in lang_types.TUPLES
            pfmt("(" if is_tuple else f"{struct_display(name)} {{ ")      # الصف: (خارج: 3, باقي: 1)
            for idx, f_name in enumerate(field_names):
                f_type = field_types[idx]
                pfmt(f"{f_name}: ")
                f_ptr = self.builder.gep(val, [I32(0), I32(idx)])
                if is_sized(f_type):
                    self.emit_print_single_inline(*self.load_element(f_ptr, f_type))
                else:
                    self.emit_print_single_inline(self.value_from_slot(f_ptr, f_type), f_type)
                if idx < len(field_names) - 1:
                    pfmt(", ")
            pfmt(")" if is_tuple else " }")
            self.builder.ret_void()
            self.alloca_builder.branch(body_bb)
        finally:
            self.builder, self.alloca_builder, self.current_func = saved
        return fn

    def tagged_union_print_fn(self, enum_name):
        """دالة تطبع تعداداً موسوماً (بلا سطر جديد): اسم_عضو(حقل: قيمة, ...)"""
        fn = self._tagged_union_print_fns.get(enum_name)
        if fn is not None:
            return fn
        VOID = ir.VoidType()
        tu_type = get_llvm_type(("enum", enum_name))
        fn = ir.Function(self.module, ir.FunctionType(VOID, [tu_type.as_pointer()]),
                         name=self.module.get_unique_name(f"_print_tu_{enum_name}"))
        fn.linkage = "internal"
        self._tagged_union_print_fns[enum_name] = fn   # يُحجز قبل بناء جسمه

        saved = (self.builder, self.alloca_builder, self.current_func)
        alloca_bb = fn.append_basic_block("allocas")
        entry_bb = fn.append_basic_block("entry")
        self.alloca_builder = ir.IRBuilder(alloca_bb)
        self.builder = ir.IRBuilder(entry_bb)
        self.current_func = fn
        try:
            pool = self.string_pool
            b = self.builder
            val = fn.args[0]

            def pfmt(text, *args):
                b.call(self.printf, [pool.get_global_string_ptr(b, text)] + list(args))

            members = lang_types.ENUMS[enum_name]
            payloads = lang_types.ENUM_INFO[enum_name].get("payloads", [])
            tag = b.load(b.gep(val, [I32(0), I32(0)]))
            end_bb = fn.append_basic_block("tu_print_end")
            unknown_bb = fn.append_basic_block("tu_print_unknown")
            switch = b.switch(tag, unknown_bb)

            for idx, (member_name, payload) in enumerate(zip(members, payloads + [[]] * (len(members) - len(payloads)))):
                member_bb = fn.append_basic_block(f"tu_m_{idx}")
                switch.add_case(I64(idx), member_bb)
                b.position_at_end(member_bb)
                member_str = pool.get_global_string_ptr(b, member_name)
                b.call(self.printf, [pool.get_global_string_ptr(b, "%s")] + [member_str])
                if payload:
                    pfmt("(")
                    field_llvm_types = [get_llvm_type(ft) for _fn2, ft in payload]
                    payload_struct_type = ir.LiteralStructType(field_llvm_types)
                    bytes_ptr = b.gep(val, [I32(0), I32(1)])
                    payload_ptr = b.bitcast(bytes_ptr, payload_struct_type.as_pointer())
                    for fi, (field_name, field_type) in enumerate(payload):
                        pfmt(f"{field_name}: ")
                        f_ptr = b.gep(payload_ptr, [I32(0), I32(fi)])
                        if self.is_aggregate(field_type):
                            self.emit_print_single_inline(f_ptr, field_type)
                        else:
                            self.emit_print_single_inline(b.load(f_ptr), field_type)
                        if fi < len(payload) - 1:
                            pfmt(", ")
                    pfmt(")")
                b.branch(end_bb)

            b.position_at_end(unknown_bb)
            pfmt("<unknown enum>")
            b.branch(end_bb)
            b.position_at_end(end_bb)
            b.ret_void()
            self.alloca_builder.branch(entry_bb)
        finally:
            self.builder, self.alloca_builder, self.current_func = saved
        return fn

    def emit_print_single_inline(self, val, vtype):
        self.emit_print_value(val, vtype, newline=False)

    def type_can_cycle(self, t):
        """
        هل يمكن أن تحوي قيمة من هذا النوع نفسها؟ (قائمة فيها هيكل حقله قائمة من النوع نفسه).
        الطباعة لا تتبع المؤشرات، فلا تُعدّ هنا.
        """
        known = self._cyclic_types.get(t)
        if known is not None:
            return known

        def children(x):
            if x[0] == "struct":
                return self.struct_layout(x)[1]
            if x[0] in ("list", "array"):
                return (x[1],)
            if x[0] == "dict":
                return (x[2],)
            return ()

        seen, pending, found = set(), list(children(t)), False
        while pending and not found:
            x = pending.pop()
            if x == t:
                found = True
            elif isinstance(x, tuple) and x not in seen:
                seen.add(x)
                pending.extend(children(x))
        self._cyclic_types[t] = found
        return found

    def print_seen_fn(self):
        """هل هذه الحاوية قيد الطباعة الآن؟ يمشي مكدس الحاويات الجاري طباعتها (عقد على مكدس التنفيذ)."""
        if self._print_seen_fn is not None:
            return self._print_seen_fn
        node_ty = ir.LiteralStructType([I8P, I8P])       # { عنوان الحاوية، العقدة السابقة }
        self._print_stack = self.thread_state("_print_stack", I8P)
        fn = ir.Function(self.module, ir.FunctionType(I1, [I8P]), name="_print_seen")
        fn.linkage = "internal"
        b = ir.IRBuilder(fn.append_basic_block("entry"))
        cur = b.alloca(I8P)
        b.store(b.load(self._print_stack), cur)
        cond_bb, body_bb, next_bb = (fn.append_basic_block(n) for n in ("cond", "body", "next"))
        yes_bb, no_bb = fn.append_basic_block("yes"), fn.append_basic_block("no")
        b.branch(cond_bb)
        b.position_at_end(cond_bb)
        b.cbranch(b.icmp_unsigned("==", b.load(cur), ir.Constant(I8P, None)), no_bb, body_bb)
        b.position_at_end(body_bb)
        node = b.bitcast(b.load(cur), node_ty.as_pointer())
        same = b.icmp_unsigned("==", b.load(b.gep(node, [I32(0), I32(0)])), fn.args[0])
        b.cbranch(same, yes_bb, next_bb)
        b.position_at_end(next_bb)
        b.store(b.load(b.gep(node, [I32(0), I32(1)])), cur)
        b.branch(cond_bb)
        b.position_at_end(yes_bb)
        b.ret(I1(1))
        b.position_at_end(no_bb)
        b.ret(I1(0))
        self._print_seen_fn = fn
        return fn

    def emit_print_value(self, val, val_type, newline=True):
        """
        يطبع قيمة. القائمة أو القاموس من نوع قد يحوي نفسه تُتتبَّع: إن كانت الحاوية نفسها قيد الطباعة
        الآن (بنية دائرية) يُطبع [...] أو {...} مكانها كما يفعل بايثون. ما سواها يُطبع كاملاً،
        ومنه الفرع المشترك غير الدائري والبنية العميقة.
        """
        if not (isinstance(val_type, tuple) and val_type[0] in ("list", "dict")
                and self.type_can_cycle(val_type)):
            return self.emit_print_plain(val, val_type, newline)

        b = self.builder
        seen_fn = self.print_seen_fn()
        addr = b.bitcast(val, I8P)
        seen_bb = self.current_func.append_basic_block("print_cycle")
        fresh_bb = self.current_func.append_basic_block("print_fresh")
        done_bb = self.current_func.append_basic_block("print_done")
        b.cbranch(b.call(seen_fn, [addr]), seen_bb, fresh_bb)

        b.position_at_end(seen_bb)
        mark = "[...]" if val_type[0] == "list" else "{...}"
        b.call(self.printf, [self.string_pool.get_global_string_ptr(b, mark)])
        b.branch(done_bb)

        b.position_at_end(fresh_bb)
        node = self.alloca(ir.LiteralStructType([I8P, I8P]), name="print_node")
        b.store(addr, b.gep(node, [I32(0), I32(0)]))
        b.store(b.load(self._print_stack), b.gep(node, [I32(0), I32(1)]))
        b.store(b.bitcast(node, I8P), self._print_stack)
        self.emit_print_plain(val, val_type, False)
        b = self.builder
        b.store(b.load(b.gep(node, [I32(0), I32(1)])), self._print_stack)
        b.branch(done_bb)

        b.position_at_end(done_bb)
        if newline:
            b.call(self.printf, [self.string_pool.get_global_string_ptr(b, "\n")])

    def emit_print_plain(self, val, val_type, newline=True):
        nl = "\n" if newline else ""
        pool = self.string_pool
        b = self.builder

        def pfmt(fmt, *args):
            b.call(self.printf, [pool.get_global_string_ptr(b, fmt)] + list(args))

        if lang_types.is_optional(val_type):
            # القيمة، أو لاشيء (القسم 14.1)
            some_bb = self.current_func.append_basic_block("print_some")
            none_bb = self.current_func.append_basic_block("print_none")
            end_bb = self.current_func.append_basic_block("print_opt_end")
            b.cbranch(self.opt_present(val, val_type), some_bb, none_bb)
            b.position_at_end(some_bb)
            self.emit_print_value(self.opt_value(val, val_type), val_type[1], newline=False)
            self.builder.branch(end_bb)
            b.position_at_end(none_bb)
            pfmt("nil")
            b.branch(end_bb)
            b.position_at_end(end_bb)
            if newline:
                pfmt("\n")
        elif val_type == "str":
            text, length = self.printable_str(val)
            pfmt(f"%.*s{nl}", b.trunc(length, I32), text)
        elif lang_types.is_integer(val_type):
            wide, unsigned = self.wide_int(val, val_type)
            pfmt(f"%llu{nl}" if unsigned else f"%lld{nl}", wide)
        elif val_type in ("float", "f32"):
            pfmt(f"%s{nl}", self.float_text(val, val_type))
        elif val_type == "bool":
            pfmt(f"%s{nl}", self.get_bool_str_ptr(val))
        elif val_type == "char":
            pfmt(f"%s{nl}", self.get_char_str_ptr(val))
        elif val_type == "none":
            pfmt(f"nil{nl}")
        elif val_type == "void":
            raise self.error("a value of type 'void' cannot be printed", hint="the function called returns no value.")
        elif val_type == "allocator":
            pfmt(f"<allocator>{nl}")
        elif isinstance(val_type, tuple) and val_type[0] == "func":
            pfmt(f"%s{nl}", pool.get_global_string_ptr(b, "<func>"))
        elif val_type == "error":
            from . import error_context
            text, length = error_context.runtime(self).format(val)       # الخطأ كله: الاسم والرسالة والسبب (0.11.0)
            pfmt(f"%.*s{nl}", b.trunc(length, I32), text)
        elif lang_types.is_enum(val_type):
            if lang_types.is_tagged_union(val_type[1]):
                b.call(self.tagged_union_print_fn(val_type[1]), [val])
                if newline:
                    pfmt("\n")
                return
            pfmt(f"%s{nl}", b.call(self.enum_name_fn(val_type[1]), [val]))
        elif is_pointer(val_type) or val_type == "rawptr":
            # العنوان لا يُطبع (غير حتمي) والطباعة لا تتبع المؤشر: نص ثابت
            is_null = b.icmp_unsigned("==", val, ir.Constant(val.type, None))
            text = b.select(is_null, pool.get_global_string_ptr(b, "nil"),
                            pool.get_global_string_ptr(b, "<raw pointer>" if val_type == "rawptr" else "<pointer>"))
            pfmt(f"%s{nl}", text)
        elif isinstance(val_type, tuple):
            kind = val_type[0]

            if kind == "struct":
                # دالة واحدة لكل نوع هيكل (لا توليد في كل موضع): تصلح لهيكل يذكر نوعه في حقوله
                b.call(self.struct_print_fn(val_type), [val])
                if newline:
                    pfmt("\n")
                return

            if kind == "dict":
                _, key_t, val_t = val_type
                keys = b.load(b.gep(val, [I32(0), I32(0)]))
                vals = b.load(b.gep(val, [I32(0), I32(1)]))
                count_val = dict_impl.used_count(b, val)

                pfmt("{")
                i_var = self.alloca(I32, name="d_idx")
                b.store(I32(0), i_var)
                first_var = self.alloca(I1, name="d_first")
                b.store(I1(1), first_var)
                step_bb = self.current_func.append_basic_block("dict_print_step")
                loop_bb = self.current_func.append_basic_block("dict_print_loop")
                body_bb = self.current_func.append_basic_block("dict_print_body")
                sep_bb = self.current_func.append_basic_block("dict_print_sep")
                item_bb = self.current_func.append_basic_block("dict_print_item")
                after_bb = self.current_func.append_basic_block("dict_print_after")
                b.branch(loop_bb)

                b.position_at_end(loop_bb)
                curr_i = b.load(i_var)
                b.cbranch(b.icmp_unsigned(">=", curr_i, count_val), after_bb, body_bb)

                b.position_at_end(body_bb)
                shown_bb = self.current_func.append_basic_block("dict_print_live")
                b.cbranch(dict_impl.entry_is_live(b, val, b.zext(curr_i, I64)), shown_bb, step_bb)   # المحذوف يُتخطى
                b.position_at_end(shown_bb)
                b.cbranch(b.load(first_var), item_bb, sep_bb)

                b.position_at_end(sep_bb)
                pfmt(", ")
                b.branch(item_bb)

                b.position_at_end(item_bb)
                k_ptr = b.gep(keys, [curr_i])
                v_ptr = b.gep(vals, [curr_i])
                self.emit_print_single_inline(self.value_from_slot(k_ptr, key_t), key_t)
                pfmt(": ")
                self.emit_print_single_inline(self.value_from_slot(v_ptr, val_t), val_t)
                b.store(I1(0), first_var)
                b.branch(step_bb)

                b.position_at_end(step_bb)
                b.store(b.add(b.load(i_var), I32(1)), i_var)
                b.branch(loop_bb)

                b.position_at_end(after_bb)
                pfmt(f"}}{nl}")
                return

            elem_type = val_type[1]
            pfmt("[")

            if kind == "array":
                count = val_type[2]
                for i in range(count):
                    elem_ptr = b.gep(val, [I32(0), I32(i)])
                    self.emit_print_single_inline(*self.load_element(elem_ptr, elem_type))
                    if i < count - 1:
                        pfmt(", ")

            elif kind in ("list", "slice"):
                # الشريحة: { العناصر، عددها i64، المالك }، وعناصرها قد تكون بحجم ثابت (تُمدَّد عند القراءة)
                index_ty = I64 if kind == "slice" else I32
                p_data = b.gep(val, [I32(0), I32(0)])
                p_count = b.gep(val, [I32(0), I32(1)])
                data_ptr = b.load(p_data)
                count_val = b.load(p_count)

                i_var = self.alloca(index_ty, name="p_idx")
                b.store(index_ty(0), i_var)
                loop_bb = self.current_func.append_basic_block("list_print_loop")
                body_bb = self.current_func.append_basic_block("list_print_body")
                sep_bb = self.current_func.append_basic_block("list_print_sep")
                item_bb = self.current_func.append_basic_block("list_print_item")
                after_bb = self.current_func.append_basic_block("list_print_after")
                b.branch(loop_bb)

                b.position_at_end(loop_bb)
                curr_i = b.load(i_var)
                b.cbranch(b.icmp_unsigned(">=", curr_i, count_val), after_bb, body_bb)

                b.position_at_end(body_bb)
                b.cbranch(b.icmp_unsigned("==", curr_i, index_ty(0)), item_bb, sep_bb)

                b.position_at_end(sep_bb)
                pfmt(", ")
                b.branch(item_bb)

                b.position_at_end(item_bb)
                elem_ptr = b.gep(data_ptr, [curr_i])
                self.emit_print_single_inline(*self.load_element(elem_ptr, elem_type))
                b.store(b.add(curr_i, index_ty(1)), i_var)
                b.branch(loop_bb)

                b.position_at_end(after_bb)

            pfmt(f"]{nl}")

    # ===================================================================
    #  الجمل
    # ===================================================================

    def execute_statement(self, node):
        prev = self.current_node
        prev_line = self._statement_line
        self.current_node = node
        try:
            if self.debug_mem and getattr(node, "line", 0) and not self.in_std_module():
                # موضع الجملة الجارية: سطر الكتل التي تُحجز أثناءها في تقرير الكاشف. جمل المكتبة القياسية لا تغيّره:
                # ما يُحجز في دالة قياسية يُنسب إلى سطر المستخدم الذي استدعاها (6.6)
                g = self.rc_debug_globals()
                self.builder.store(I32(node.line), g["line"])
                if self.file_label is not None:
                    self.builder.store(self.file_ptr(), g["file"])
                self._statement_line = node.line
            return self._execute_statement(node)
        except CompilerError:
            raise
        except Exception as e:
            raise self.wrap_internal_error(e, node) from e
        finally:
            self.current_node = prev
            self._statement_line = prev_line

    def push_loop(self, continue_bb, break_bb):
        self.loop_stack.append((continue_bb, break_bb))
        self.frame.defer_depths[break_bb] = len(self.defer_frames)

    # ---------------------------------------------------------------- خاتمه
    def execute_block(self, stmts):
        """
        جمل كتلة (جسم دالة أو حلقة أو فرع) حتى أول جملة تنهيها. ما أُجِّل فيها بـ«خاتمه» يُولَّد عند نهايتها بعكس
        ترتيبه؛ ومخارجها الأخرى (ارجع، توقف، تجاوز) تولّده بنفسها قبل القفز (emit_defers).
        """
        self.defer_frames.append([])
        try:
            result = None
            for stmt in stmts:
                result = self.execute_statement(stmt)
                if result in ("RETURN", "BREAK", "CONTINUE", "YIELD"):
                    break
            if result not in ("RETURN", "BREAK", "CONTINUE", "YIELD") and not self.builder.block.is_terminated:
                self.emit_defers(len(self.defer_frames) - 1)
            return result
        finally:
            self.defer_frames.pop()

    def emit_defers(self, down_to, on_error=False):
        """
        يولّد المؤجَّل في الكتل الجارية من الأعمق حتى الكتلة رقم down_to (شاملة)، كلٌّ بعكس ترتيبه. خاتمه_عند_خطأ في المكدس
        نفسه ولا تُولَّد إلا للخروج بخطأ (on_error).
        """
        for frame_index in range(len(self.defer_frames) - 1, down_to - 1, -1):
            pending = self.defer_frames[frame_index]
            for index in range(len(pending) - 1, -1, -1):
                deferred = pending[index]
                if deferred.on_error and not on_error:
                    continue
                if isinstance(deferred.stmt, TryNode):
                    self.emit_deferred_try(deferred.stmt, frame_index, index, on_error)
                else:
                    self.execute_statement(deferred.stmt)

    def emit_deferred_try(self, stmt, frame_index, index, on_error):
        """
        خاتمه جرّب ف() (0.11.0، القسم 2.4): في خروج بخطأ يبقى الخطأ الأول ويُهمَل فشل التنظيف. وفي غيره فشل التنظيف خطأ
        الدالة: يُخزَّن ناتجاً، وتُولَّد الخاتمات المعلنة قبله (في كتلتها وما حولها حتى الدالة) كمسار فشل، ثم الخروج.
        """
        val, _ = self.eval_expr(stmt.expr)
        if on_error:
            return
        b = self.builder
        code = b.extract_value(val, 0)
        fail_bb = self.current_func.append_basic_block("defer_try_fail")
        ok_bb = self.current_func.append_basic_block("defer_try_ok")
        b.cbranch(b.icmp_unsigned("!=", code, I32(0)), fail_bb, ok_bb)
        b.position_at_end(fail_bb)
        code = self.error_site(code, stmt)
        # ما لم يُولَّد بعد في هذا الخروج: ما قبله في كتلته، ثم الكتل حولها حتى الدالة
        saved = self.defer_frames
        self.defer_frames = saved[:frame_index] + [saved[frame_index][:index]]
        try:
            ret = self.current_ret_type
            if is_fallible(ret):
                result = self.builder.load(self.frame.ret_slot)
                self.builder.store(self.builder.insert_value(result, code, 0), self.frame.ret_slot)
                self.emit_defers(0, on_error=True)
                self.builder.branch(self.frame.exit_bb)
            else:
                self.fail_current(code, stmt)
        finally:
            self.defer_frames = saved
        self.builder.position_at_end(ok_bb)

    def eval_condition(self, expr, what):
        cond_val, cond_type = self.eval_expr(expr)
        if cond_type != "bool":
            raise self.error(
                f"{what} must be a boolean value but it is of type '{type_to_arabic(cond_type)}'", expr,
                hint="use a comparison like:  x != 0",
            )
        return cond_val

    def _execute_statement(self, node):
        if getattr(node, "sem_yield", None) is not None and self.yield_targets:
            # آخر سطر في مسار من كتلة «والا خ:»: قيمة البديل، ثم خاتمات الكتل حتى الكتلة نفسها، ثم الخروج منها
            slot, inner, depth, merge_bb = self.yield_targets[-1]
            val, vtype = self.eval_expr(node)
            self.store_typed(self.coerce(val, vtype, inner, node), inner, slot)
            self.emit_defers(depth)
            self.builder.branch(merge_bb)
            return "YIELD"
        if isinstance(node, BreakNode):
            if not self.loop_stack:
                raise self.error("'stop' outside a loop", node)
            continue_bb, break_bb = self.loop_stack[-1]
            self.emit_defers(self.frame.defer_depths[break_bb])
            self.builder.branch(break_bb)
            return "BREAK"

        elif isinstance(node, ContinueNode):
            if not self.loop_stack:
                raise self.error("'skip' outside a loop", node)
            continue_bb, break_bb = self.loop_stack[-1]
            self.emit_defers(self.frame.defer_depths[break_bb])
            self.builder.branch(continue_bb)
            return "CONTINUE"

        elif isinstance(node, GlobalDeclNode):
            for name, _column in node.names:
                entry = self.main_table.symbols.get(name)
                if entry is None or not self.in_function:
                    raise self.error(f"there is no global variable named '{name}' to declare here", node)
                self.symbol_table.symbols[name] = entry    # الاسم المحلي يشير إلى المتغير العام نفسه

        elif isinstance(node, ExternFuncNode):
            self.symbol_table.define_function(node.name, {"node": node, "extern": True, "module": self.module_key})

        elif isinstance(node, FuncDefNode):
            self.symbol_table.define_function(node.name, {
                "node": node,
                "module": self.module_key,
                "compiled_versions": {}
            })

        elif isinstance(node, ReturnNode) and is_fallible(self.current_ret_type):
            ret = self.current_ret_type
            result_ty = get_llvm_type(ret)
            result = ir.Constant(result_ty, None)
            failing = getattr(node, "sem_error_return", False)
            if failing:
                code, _ = self.eval_expr(node.error_expr)
                code = self.error_site(code, node)     # منشأ الخطأ، أو خطوة في مساره (0.11.0)
                result = self.builder.insert_value(result, code, 0)
                if node.value_expr is not None:        # 0.19.0: ارجع قيمة, خطأ — القيمة محفوظة
                    val, vtype = self.eval_expr(node.value_expr)
                    val = self.coerce(val, vtype, ret[1], node)
                    if self.is_aggregate(ret[1]):
                        val = self.builder.load(val)
                    result = self.builder.insert_value(result, val, 1)
            elif node.value_expr is not None:
                val, vtype = self.eval_expr(node.value_expr)
                val = self.coerce(val, vtype, ret[1], node)
                if self.is_aggregate(ret[1]):
                    val = self.builder.load(val)
                result = self.builder.insert_value(result, val, 1)
            self.builder.store(result, self.frame.ret_slot)
            self.emit_defers(0, on_error=failing)
            self.builder.branch(self.frame.exit_bb)
            return "RETURN"

        elif isinstance(node, ReturnNode):
            if self.current_ret_type is None:
                raise self.error("'return' outside a function", node)
            if self.shadow_path:
                # نوع إرجاع النسخة كما رآه المحلل عند هذه الجملة مقابل ما أخذه المولّد من موضع الاستدعاء
                self.shadow_compare(node, "sem_ret_type", self.current_ret_type, "ret_mismatch")
            if node.value_expr is not None:
                if self.current_ret_type == "void":
                    raise self.error("the function is of type 'void' and cannot return a value", node)
                val, vtype = self.eval_expr(node.value_expr)
                val = self.coerce(val, vtype, self.current_ret_type, node)
                self.store_typed(val, self.current_ret_type, self.frame.ret_slot)
            elif self.current_ret_type != "void":
                raise self.error(
                    f"the function must return a value of type '{type_to_arabic(self.current_ret_type)}'", node,
                )
            # القيمة حُسبت وحُفظت أولاً، ثم خاتمات الكتل كلها حتى جسم الدالة
            self.emit_defers(0)
            self.builder.branch(self.frame.exit_bb)
            return "RETURN"

        elif isinstance(node, (FuncCallNode, StructInitNode, CallExprNode)):
            self.eval_expr(node)

        elif isinstance(node, DeferNode):
            self.defer_frames[-1].append(node)

        elif isinstance(node, (ErrorSetNode, EnumDefNode)):
            pass                        # الأسماء رقّمها المحلل الدلالي (lang_types.ERROR_NAMES و ENUMS)

        elif isinstance(node, (TryNode, CatchNode)):
            self.eval_expr(node)

        elif isinstance(node, NoDefaultNode):
            pass                        # ترويسة يفحصها المحلل الدلالي وحده

        elif isinstance(node, DestructureNode):
            # خ, ب = ف() (0.14.0): ما وسّعه المحلل، الصف في متغير مخفي ثم إسناد لكل اسم
            for stmt in node.sem_expanded:
                self.execute_statement(stmt)

        elif isinstance(node, StructDefNode):
            # مع الحقول نطاق التعريف: القيم الافتراضية تُقيَّم فيه لا في نطاق موضع الإنشاء
            self.symbol_table.define_struct(node.struct_name, (node.fields, self.symbol_table))
            self.register_struct(node)

        elif isinstance(node, SetFieldNode):
            # القيمة أولاً ثم موضع الحقل: تقييمها قد يكبّر الحاوية التي فيها الهيكل فيتحرك موضعه
            val, val_type = self.eval_expr(node.value_expr)
            val = self.materialize(val, val_type) if contains_call(node.obj_expr) else val
            obj_ptr, obj_type = self.eval_expr(node.obj_expr)
            obj_ptr, obj_type = self.struct_base(obj_ptr, obj_type, node)
            if not (isinstance(obj_type, tuple) and obj_type[0] == "struct"):
                raise self.error(f"the type '{type_to_arabic(obj_type)}' has no fields", node)
            struct_name = obj_type[1]
            field_names, field_types = self.struct_layout(obj_type)
            if node.field_name not in field_names:
                raise self.error(
                    f"the struct '{struct_name}' has no field named '{node.field_name}'", node,
                    hint=did_you_mean(node.field_name, field_names),
                )
            field_idx = field_names.index(node.field_name)
            field_type = field_types[field_idx]
            f_ptr = self.builder.gep(obj_ptr, [I32(0), I32(field_idx)])
            if is_sized(field_type):
                # حقل بحجم ثابت: الكتابة تفحص المدى
                self.store_element(val, val_type, f_ptr, field_type, node)
                return None
            val = self.coerce(val, val_type, field_type, node)
            self.assign(val, field_type, f_ptr)

        elif isinstance(node, IfNode):
            cond_val = self.eval_condition(node.condition, "the condition of 'if'")

            then_bb = self.current_func.append_basic_block("if_then")
            else_bb = self.current_func.append_basic_block("if_else") if node.else_body else None
            merge_bb = self.current_func.append_basic_block("if_after")

            if else_bb:
                self.builder.cbranch(cond_val, then_bb, else_bb)
            else:
                self.builder.cbranch(cond_val, then_bb, merge_bb)

            self.builder.position_at_end(then_bb)
            then_ret = self.execute_block(node.body) == "RETURN"
            if not self.builder.block.is_terminated:
                self.builder.branch(merge_bb)

            else_ret = False
            if else_bb:
                self.builder.position_at_end(else_bb)
                else_ret = self.execute_block(node.else_body) == "RETURN"
                if not self.builder.block.is_terminated:
                    self.builder.branch(merge_bb)

            self.builder.position_at_end(merge_bb)
            # الجملة تُنهي الدالة فقط إذا أرجع الفرعان معاً (يلزم وجود 'غير ذلك')
            if node.else_body and then_ret and else_ret:
                return "RETURN"

        elif isinstance(node, SwitchNode):
            target_val, target_type = self.eval_expr(node.expr)
            is_tagged = lang_types.is_enum(target_type) and lang_types.is_tagged_union(target_type[1])

            # للتعداد الموسوم: استخرج الوسم من الهيكل {i64, [N x i8]}
            if is_tagged:
                b = self.builder
                tag_val = b.load(b.gep(target_val, [I32(0), I32(0)]))
                compare_val = tag_val
                compare_type = "int"
            else:
                compare_val = target_val
                compare_type = target_type

            end_bb = self.current_func.append_basic_block("switch_end")

            case_bodies = []
            test_bbs = []
            default_body_bb = None

            for idx, case in enumerate(node.cases):
                body_bb = self.current_func.append_basic_block(f"switch_body_{idx}")
                case_bodies.append(body_bb)
                if case.is_default:
                    default_body_bb = body_bb
                    test_bbs.append(None)
                else:
                    test_bb = self.current_func.append_basic_block(f"switch_test_{idx}")
                    test_bbs.append(test_bb)

            if default_body_bb is None:
                default_body_bb = end_bb

            first_test = next((tb for tb in test_bbs if tb is not None), default_body_bb)
            self.builder.branch(first_test)

            non_default_indices = [i for i, c in enumerate(node.cases) if not c.is_default]

            for k, idx in enumerate(non_default_indices):
                case = node.cases[idx]
                curr_test_bb = test_bbs[idx]
                body_bb = case_bodies[idx]

                if k + 1 < len(non_default_indices):
                    next_failure_bb = test_bbs[non_default_indices[k + 1]]
                else:
                    next_failure_bb = default_body_bb

                self.builder.position_at_end(curr_test_bb)

                for p_idx, pattern in enumerate(case.patterns):
                    if isinstance(pattern, TaggedUnionPatternNode):
                        member_idx = pattern.sem_member_index
                        pat_val = I64(member_idx)
                        match_cond = self.builder.icmp_signed("==", compare_val, pat_val)
                    elif is_tagged and getattr(pattern, "sem_enum_value", None) is not None:
                        # عضو بلا حمولة في تعداد موسوم: قارن الوسم i64 بالفهرس
                        member_idx = pattern.sem_enum_value[1]
                        match_cond = self.builder.icmp_signed("==", compare_val, I64(member_idx))
                    else:
                        pat_val, pat_type = self.eval_expr(pattern)
                        match_cond, _ = self.apply_bin_op(compare_val, compare_type, pat_val, pat_type, "==", pattern)

                    if p_idx == len(case.patterns) - 1:
                        self.builder.cbranch(match_cond, body_bb, next_failure_bb)
                    else:
                        next_pat_bb = self.current_func.append_basic_block(f"switch_test_{idx}_pat_{p_idx+1}")
                        self.builder.cbranch(match_cond, body_bb, next_pat_bb)
                        self.builder.position_at_end(next_pat_bb)

            for idx, case in enumerate(node.cases):
                body_bb = case_bodies[idx]
                self.builder.position_at_end(body_bb)

                # للحالة الموسومة: أعلن روابط الحمولة في نطاق جديد ثم أعد الجدول
                saved_table = self.symbol_table
                if is_tagged:
                    tu_patterns = [p for p in case.patterns if isinstance(p, TaggedUnionPatternNode)]
                    if tu_patterns:
                        self.symbol_table = SymbolTable(parent=saved_table)
                        self._declare_tagged_union_bindings(target_val, target_type[1], tu_patterns[0])

                self.execute_block(case.body)
                self.symbol_table = saved_table

                if not self.builder.block.is_terminated:
                    self.builder.branch(end_bb)

            self.builder.position_at_end(end_bb)

        elif isinstance(node, ConstAssignNode):
            val, val_type = self.eval_expr(node.value_expr)
            if self.has_assign_target(node.var_name):
                info = self.symbol_table.get(node.var_name)
                if info.get("is_const", False):
                    raise self.error(f"the constant '{node.var_name}' cannot be defined again", node)
                raise self.error(f"the variable '{node.var_name}' is already defined and cannot be defined again as a constant", node)

            var_type = self.sem(node, "sem_var_type")
            self.declare_var(node.var_name, self.coerce(val, val_type, var_type, node), var_type, is_const=True)

        elif isinstance(node, AssignNode):
            if self.append_in_place(node):
                return None
            # نوع المتغير بعد الإسناد من تعليق المحلل: النوع المصرّح به عند التعريف، ونوع المتغير
            # القائم عند إعادة الإسناد (ومتغير بدأ بـ لاشيء يصير نصاً عند أول نص يُسند إليه)
            val, val_type = self.eval_expr(node.value_expr)
            var_type = self.sem(node, "sem_var_type")
            val = self.coerce(val, val_type, var_type, node)
            if self.has_assign_target(node.var_name):
                info = self.symbol_table.get(node.var_name)
                if info.get("is_const", False):
                    raise self.error(f"the value of the constant '{node.var_name}' cannot be changed", node, length=len(node.var_name))
                info["type"] = var_type
                self.assign(val, var_type, info["ptr"])
            else:
                self.declare_var(node.var_name, val, var_type)

        elif isinstance(node, DerefAssignNode):
            # القيمة أولاً ثم الخانة، كسائر صور الإسناد
            val, val_type = self.eval_expr(node.value_expr)
            if contains_call(node.target):
                val = self.materialize(val, val_type)
            slot, slot_type = self.deref_slot(node.target)
            if is_sized(slot_type):
                self.store_element(val, val_type, slot, slot_type, node)
            else:
                self.assign(self.coerce(val, val_type, slot_type, node), slot_type, slot)

        elif isinstance(node, IndexAssignNode):
            # اسم[حجم] = [عناصر]: الصيغة القديمة لتعريف مصفوفة إن لم يكن الاسم حاوية يُسند إلى عنصرها
            # (القرار علّقه المحلل الدلالي على الجملة)
            if getattr(node, "sem_array_form", False):
                return self.execute_statement(node.array_form)

            # القيمة أولاً (كما في الإسناد المركّب وإسناد الحقل) ثم الحاوية والفهرس
            val, val_type = self.eval_expr(node.value_expr)
            if contains_call(node.index_expr) or contains_call(node.var_name):
                val = self.materialize(val, val_type)
            container_val, container_type, idx_val, idx_type = self.eval_container_and_index(node)

            if not isinstance(container_type, tuple):
                raise self.error(f"the type '{type_to_arabic(container_type)}' does not support assigning by index", node)
            kind = container_type[0]

            if kind in ("ptr", "slice"):
                unchecked = getattr(node, "unchecked", None) is not None
                saved, self._unchecked = self._unchecked, unchecked
                try:
                    slot, storage_t = self.low_level_slot(container_val, container_type, idx_val, node)
                finally:
                    self._unchecked = saved
                self.store_element(val, val_type, slot, storage_t, node, unchecked=unchecked)
            elif kind == "dict":
                self.dict_set(container_val, container_type, idx_val, idx_type, val, val_type, node)
                if self.temp_kind(node.index_expr) == "str":
                    self.free_temp(idx_val, "str", "str", node.index_expr)   # القاموس ينسخ مفتاحه (القرار 3، 0.7.0)
            else:
                if idx_type != "int":
                    raise self.error(f"a list's or an array's index must be an integer, not '{type_to_arabic(idx_type)}'", node)
                elem_type = container_type[1]
                if not is_sized(elem_type):
                    val = self.coerce(val, val_type, elem_type, node)
                # بلا_فحص قبل الجملة (في خطر): لا فحص حدود لهذا الإسناد
                saved_unchecked, self._unchecked = self._unchecked, getattr(node, "unchecked", None) is not None
                if kind == "array":
                    self.emit_bounds_check(idx_val, I64(container_type[2]), node)
                    elem_ptr = self.builder.gep(container_val, [I32(0), idx_val])
                elif kind == "list":
                    p_data_ptr = self.builder.gep(container_val, [I32(0), I32(0)])
                    p_count = self.builder.gep(container_val, [I32(0), I32(1)])
                    count = self.builder.zext(self.builder.load(p_count), I64)
                    self.emit_bounds_check(idx_val, count, node)
                    data_ptr = self.builder.load(p_data_ptr)
                    elem_ptr = self.builder.gep(data_ptr, [idx_val])
                    self.tbaa_mark(p_count, "list.count")       # كما في index_slot (tbaa_apply)
                    self.tbaa_mark(p_data_ptr, "list.data")
                    if elem_type in lang_types.FLOAT_TYPES:
                        self.tbaa_mark(elem_ptr, "elem." + elem_type)
                else:
                    raise self.error(f"the type '{type_to_arabic(container_type)}' does not support assigning by index", node)
                self._unchecked = saved_unchecked
                if is_sized(elem_type):
                    self.store_element(val, val_type, elem_ptr, elem_type, node,
                                       unchecked=getattr(node, "unchecked", None) is not None)
                else:
                    self.assign(val, elem_type, elem_ptr)

        elif isinstance(node, AugAssignNode):
            # الترتيب كما في بايثون: يُحدَّد الموضع (المتغير، أو الحاوية والفهرس مع فحص الحدود أو
            # وجود المفتاح) وتُقرأ قيمته الحالية، ثم يُقيَّم الطرف الأيمن، ثم تُكتب النتيجة. فإن عدّل
            # الطرف الأيمن الموضع نفسه (دالة تغيّر المتغير العام أو العنصر) استُبدل تعديله بالنتيجة.
            target = node.target
            if isinstance(target, VarNode) and self.lookup_var(target.name, target).get("is_const", False):
                raise self.error(
                    f"the value of the constant '{target.name}' cannot be changed", target, length=len(target.name),
                )
            if (node.op == "+" and isinstance(target, VarNode) and self.lookup_var(target.name, target)["type"] == "str"
                    and self.emit_append(target, self.concat_parts(node.value_expr) or [node.value_expr], node)):
                return None             # نص += ذيل: الإلحاق في المكان، كما في ن = ن + ذيل
            dict_target = None
            if isinstance(target, FuncCallNode) and is_sized(self.sem(target.args[0])[1] if is_pointer(getattr(target.args[0], "sem_type", None)) else None):
                # محتوى(م) += قيمة  لمؤشر إلى عنصر بحجم ثابت
                slot, storage_t = self.deref_slot(target)
                current, current_type = self.load_element(slot, storage_t)
                val, val_type = self.eval_expr(node.value_expr)
                res, res_type = self.apply_bin_op(current, current_type, val, val_type, node.op, node)
                self.store_element(res, res_type, slot, storage_t, node)
                return None
            if isinstance(target, IndexNode):
                located = self.eval_container_and_index(target)
                if isinstance(located[1], tuple) and located[1][0] in ("ptr", "slice"):
                    # عنصر كتلة أو شريحة: الذاكرة الخام لا تتحرك، والعنصر قد يكون بحجم ثابت
                    unchecked = getattr(node, "unchecked", None) is not None
                    saved, self._unchecked = self._unchecked, unchecked
                    try:
                        slot, storage_t = self.index_slot(*located, target)
                    finally:
                        self._unchecked = saved
                    current, current_type = self.load_element(slot, storage_t)
                    val, val_type = self.eval_expr(node.value_expr)
                    res, res_type = self.apply_bin_op(current, current_type, val, val_type, node.op, node)
                    self.store_element(res, res_type, slot, storage_t, node, unchecked=unchecked)
                    return None
                slot, slot_type = self.index_slot(*located, target)
                if isinstance(located[1], tuple) and located[1][0] == "dict":
                    dict_target = located
            else:
                slot, slot_type = self.eval_slot(target)
            if is_sized(slot_type):
                # حقل بحجم ثابت (ه.حقل += قيمة): يُقرأ عدداً، والكتابة تفحص المدى (والهيكل لا يتحرك أثناء الجملة)
                current, current_type = self.load_element(slot, slot_type)
                val, val_type = self.eval_expr(node.value_expr)
                res, res_type = self.apply_bin_op(current, current_type, val, val_type, node.op, node)
                self.store_element(res, res_type, slot, slot_type, node)
                return None
            crossing = self._crossing
            current = self.builder.load(slot)
            # الطرف الأيمن إن كان فيه استدعاء قد يكبّر الحاوية التي فيها الموضع فيتحرك مخزنها
            may_move = crossing is not None and contains_call(node.value_expr)
            old_base = self.storage_base(crossing) if may_move and dict_target is None else None
            if slot_type == "str":
                # نص += نص (حيث لا يصلح الإلحاق في المكان): دمج في نص جديد يأخذه الموضع، كما في س = س + ذيل
                val, val_type = self.eval_expr(node.value_expr)
                res = self.emit_to_string([(current, "str"), (val, val_type)], node)
            else:
                val, val_type = self.eval_expr(node.value_expr)
                res, res_type = self.apply_bin_op(current, slot_type, val, val_type, node.op, node)
                res = self.coerce(res, res_type, slot_type, node)
            if may_move and dict_target is not None:
                # الكتابة بالمفتاح كما في بايثون: إن حذفه الطرف الأيمن أُعيد إدراجه
                container_val, container_type, key_val, key_type = dict_target
                self.dict_set(container_val, container_type, key_val, key_type, res, slot_type, node)
            else:
                if may_move:
                    b = self.builder
                    moved = b.sub(self.storage_base(crossing), old_base)
                    slot = b.inttoptr(b.add(b.ptrtoint(slot, I64), moved), slot.type)
                self.assign(res, slot_type, slot)

        elif isinstance(node, UnsafeBlockNode):
            # خطر: لا نطاق للمتغيرات ولا كود خاص (المنطقة قيد يفحصه المحلل الدلالي)؛ وهي كتلة لـ خاتمه كغيرها
            return self.execute_block(node.body)

        elif isinstance(node, WhileNode):
            loop_cond_bb = self.current_func.append_basic_block("while_cond")
            loop_body_bb = self.current_func.append_basic_block("while_body")
            loop_after_bb = self.current_func.append_basic_block("while_after")

            self.builder.branch(loop_cond_bb)

            self.builder.position_at_end(loop_cond_bb)
            cond_val = self.eval_condition(node.condition, "the condition of 'while'")
            self.builder.cbranch(cond_val, loop_body_bb, loop_after_bb)

            self.builder.position_at_end(loop_body_bb)
            self.push_loop(loop_cond_bb, loop_after_bb)

            self.execute_block(node.body)

            self.loop_stack.pop()

            if not self.builder.block.is_terminated:
                self.builder.branch(loop_cond_bb)

            self.builder.position_at_end(loop_after_bb)

        elif isinstance(node, ForInNode):
            if getattr(node, "sem_enum_iter", None) is not None:
                return self.execute_enum_loop(node)
            if is_range_call(node.iterable_expr, self.symbol_table):
                return self.execute_range_loop(node)

            iter_val, iter_type = self.eval_expr(node.iterable_expr)
            # ما يُكرَّر عليه حجزاً جديداً بلا اسم (لكل ك في تقسيم(...)): يُعاد بعد الحلقة (0.13.0)؛ وأجزاء القائمة معها إن
            # لم يُستعمل متغير الحلقة إلا قراءةً (وإلا فقد خُزّن عنصر منها)
            loop_temp = self.temp_kind(node.iterable_expr)
            if loop_temp == "deep_str" and not self.loop_reads_only(node.body, node.item_name):
                loop_temp = "shallow"
            if iter_type == "str":
                # النص يبقى حياً طوال الحلقة ولو أسند جسمها إلى المتغير الذي جاء منه
                self.execute_string_loop(node, iter_val)
                if loop_temp == "str" and not self.builder.block.is_terminated:
                    self.free_temp(iter_val, iter_type, "str", node.iterable_expr)
                return None
            if isinstance(iter_type, tuple) and iter_type[0] == "slice":
                return self.execute_slice_loop(node, iter_val, iter_type)
            if not (isinstance(iter_type, tuple) and iter_type[0] in ("array", "list", "dict")):
                raise self.error(
                    f"cannot iterate over the type '{type_to_arabic(iter_type)}'", node.iterable_expr,
                    hint="iteration is available for arrays, lists and maps.",
                )
            if self.is_aggregate(iter_type) and contains_call(node.body):
                # مصفوفة مأخوذة من داخل حاوية قد يكبّرها جسم الحلقة: نمرّ على نسخة ثابتة منها
                iter_val = self.materialize(iter_val, iter_type)
            kind, elem_type = iter_type[0], iter_type[1]   # للقاموس: العنصر هو المفتاح
            storage_t = elem_type                           # مصفوفة[طبيعي8, ن]: العنصر يُخزَّن بحجمه ويُقرأ عدداً
            elem_type = value_type(elem_type)
            elem_llvm_ty = get_llvm_type(elem_type)

            if kind == "array":
                count_val = I32(iter_type[2])
            elif kind == "list":
                count_val = self.builder.load(self.builder.gep(iter_val, [I32(0), I32(1)]))
            else:
                # القاموس: المرور على مدخلاته بترتيب الإدراج (ومنها المحذوفة، وتُتخطى)
                count_val = dict_impl.used_count(self.builder, iter_val)

            idx_var = self.alloca(I32, name="for_idx")
            self.builder.store(I32(0), idx_var)

            if self.shadow_path:
                self.shadow_compare(node, "sem_item_type", elem_type, "var_mismatch")
            elem_type = self.sem(node, "sem_item_type")
            item_alloc = self.new_var_slot(elem_llvm_ty, node.item_name)
            self.symbol_table.set(node.item_name, item_alloc, elem_type)

            loop_cond_bb = self.current_func.append_basic_block("for_cond")
            loop_body_bb = self.current_func.append_basic_block("for_body")
            loop_step_bb = self.current_func.append_basic_block("for_step")
            loop_after_bb = self.current_func.append_basic_block("for_after")

            self.builder.branch(loop_cond_bb)

            self.builder.position_at_end(loop_cond_bb)
            if kind in ("list", "dict"):
                self.check_loop_container(node, iter_val, iter_type)
            curr_idx = self.builder.load(idx_var)
            cond = self.builder.icmp_unsigned("<", curr_idx, count_val)
            if kind == "dict":
                # قد يُحذف من القاموس (أو تُرصّ مدخلاته) داخل الحلقة: لا نتجاوز عدد مدخلاته الحالي
                used_now = dict_impl.used_count(self.builder, iter_val)
                cond = self.builder.and_(cond, self.builder.icmp_unsigned("<", curr_idx, used_now))
            self.builder.cbranch(cond, loop_body_bb, loop_after_bb)

            self.builder.position_at_end(loop_body_bb)
            curr_idx = self.builder.load(idx_var)
            if kind == "dict":
                # مدخل محذوف (شاهد): يُتخطى إلى التالي
                live_bb = self.current_func.append_basic_block("for_live")
                is_live = dict_impl.entry_is_live(self.builder, iter_val, self.builder.zext(curr_idx, I64))
                self.builder.cbranch(is_live, live_bb, loop_step_bb)
                self.builder.position_at_end(live_bb)

            # مؤشر العنصر يُحسب داخل الجسم من الرأس مباشرة كي يبقى صالحاً حتى لو أُعيد تخصيص الذاكرة
            if kind == "array":
                elem_ptr = self.builder.gep(iter_val, [I32(0), curr_idx])
            else:
                data_ptr = self.builder.load(self.builder.gep(iter_val, [I32(0), I32(0)]))
                elem_ptr = self.builder.gep(data_ptr, [curr_idx])

            self.assign(self.load_element(elem_ptr, storage_t)[0], elem_type, item_alloc)

            self.push_loop(loop_step_bb, loop_after_bb)

            self.execute_block(node.body)

            self.loop_stack.pop()

            if not self.builder.block.is_terminated:
                self.builder.branch(loop_step_bb)

            self.builder.position_at_end(loop_step_bb)
            curr_idx_step = self.builder.load(idx_var)
            next_idx = self.builder.add(curr_idx_step, I32(1))
            self.builder.store(next_idx, idx_var)
            self.builder.branch(loop_cond_bb)

            self.builder.position_at_end(loop_after_bb)
            if loop_temp in ("shallow", "deep_str") and kind in ("list", "dict"):
                self.free_temp(iter_val, iter_type, loop_temp, node.iterable_expr)

    def execute_string_loop(self, node, str_val):
        """لكل ح في نص: يمر على حروف النص (نقاط ترميز) مرة واحدة، بموضع بايت يتقدم حرفاً حرفاً."""
        text, size = self.require_str(str_val, node.iterable_expr)
        b = self.builder
        pos = self.alloca(I64, name="str_pos")
        b.store(I64(0), pos)
        if self.shadow_path:
            self.shadow_compare(node, "sem_item_type", "char", "var_mismatch")
        item_alloc = self.new_var_slot(I32, node.item_name)
        self.symbol_table.set(node.item_name, item_alloc, "char")

        cond_bb = self.current_func.append_basic_block("str_cond")
        body_bb = self.current_func.append_basic_block("str_body")
        step_bb = self.current_func.append_basic_block("str_step")
        after_bb = self.current_func.append_basic_block("str_after")
        b.branch(cond_bb)

        b.position_at_end(cond_bb)
        # الكاشف (0.13.0): نص حُرّر مخزنه أثناء الحلقة خطأ «بعد التحرير» لا قراءة نفايات (design-memory-visibility 13)
        self.check_str_live(str_val, node.iterable_expr)
        b = self.builder
        at = b.gep(text, [b.load(pos)])
        b.cbranch(b.icmp_signed(">=", b.load(pos), size), after_bb, body_bb)

        b.position_at_end(body_bb)
        b.store(b.call(self.runtime("utf8_decode"), [at]), item_alloc)
        self.push_loop(step_bb, after_bb)
        self.execute_block(node.body)
        self.loop_stack.pop()
        if not self.builder.block.is_terminated:
            self.builder.branch(step_bb)

        # الحرف التالي: طول الحرف الحالي بالبايتات (1 لبايت غير صالح، فلا يُتجاوز الصفر المنهي)
        b = self.builder
        b.position_at_end(step_bb)
        here = b.load(pos)
        b.store(b.add(here, b.call(self.runtime("utf8_char_len"), [b.gep(text, [here])])), pos)
        b.branch(cond_bb)

        b.position_at_end(after_bb)

    def execute_enum_loop(self, node):
        """لكل ل في لون: الأعضاء بترتيب تعريفها؛ والمتغير قيمة العضو (من جدول ثابت للقيم المكتوبة، 0.14.0)."""
        name = node.sem_enum_iter
        count = len(lang_types.ENUMS[name])
        b = self.builder
        member_t = get_llvm_type(("enum", name))
        values = lang_types.enum_values(name)
        table = None
        if values != list(range(count)):
            table_t = ir.ArrayType(member_t, count)
            table = ir.GlobalVariable(self.module, table_t, name=self.module.get_unique_name("_enum_values"))
            table.linkage, table.global_constant = "internal", True
            table.initializer = ir.Constant(table_t, [ir.Constant(member_t, v) for v in values])
        counter = self.alloca(I32, name="enum_idx")
        b.store(I32(0), counter)
        item_alloc = self.new_var_slot(member_t, node.item_name)
        self.symbol_table.set(node.item_name, item_alloc, ("enum", name))
        cond_bb = self.current_func.append_basic_block("enum_cond")
        body_bb = self.current_func.append_basic_block("enum_body")
        step_bb = self.current_func.append_basic_block("enum_step")
        after_bb = self.current_func.append_basic_block("enum_after")
        b.branch(cond_bb)
        b.position_at_end(cond_bb)
        current = b.load(counter)
        b.cbranch(b.icmp_signed("<", current, I32(count)), body_bb, after_bb)
        b.position_at_end(body_bb)
        if table is not None:
            b.store(b.load(b.gep(table, [I32(0), current])), item_alloc)
        else:
            b.store(b.trunc(current, member_t) if member_t.width < 32 else
                    (b.sext(current, member_t) if member_t.width > 32 else current), item_alloc)
        self.push_loop(step_bb, after_bb)
        self.execute_block(node.body)
        self.loop_stack.pop()
        if not self.builder.block.is_terminated:
            self.builder.branch(step_bb)
        self.builder.position_at_end(step_bb)
        self.builder.store(self.builder.add(self.builder.load(counter), I32(1)), counter)
        self.builder.branch(cond_bb)
        self.builder.position_at_end(after_bb)

    def execute_range_loop(self, node):
        """لكل ع في مدى(البداية, النهاية[, الخطوة]): عدّاد صحيح من البداية إلى ما قبل النهاية."""
        call = node.iterable_expr
        bounds = []
        for arg in call.args:
            val, vtype = self.eval_expr(arg)
            if vtype != "int":
                raise self.error(
                    f"the bounds of 'range' must be integers but the type '{type_to_arabic(vtype)}' was found", arg,
                )
            bounds.append(val)
        step_val = None
        if len(bounds) == 1:
            start_val, end_val = I64(0), bounds[0]
        elif len(bounds) == 2:
            start_val, end_val = bounds
        elif len(bounds) == 3:
            start_val, end_val, step_val = bounds
            self.emit_runtime_error_if(
                self.builder.icmp_signed("==", step_val, I64(0)), call.args[2],
                "the step of 'range' cannot be zero",
            )
        else:
            raise self.error("'range' takes one to three arguments", call, length=len(call.name))

        # العدّاد الداخلي مستقل عن متغير الحلقة: تعديل المتغير داخل الجسم لا يغيّر عدد الدورات
        counter = self.alloca(I64, name="range_idx")
        self.builder.store(start_val, counter)
        if self.shadow_path:
            self.shadow_compare(node, "sem_item_type", "int", "var_mismatch")
        item_alloc = self.new_var_slot(I64, node.item_name)
        self.symbol_table.set(node.item_name, item_alloc, "int")

        loop_cond_bb = self.current_func.append_basic_block("range_cond")
        loop_body_bb = self.current_func.append_basic_block("range_body")
        loop_step_bb = self.current_func.append_basic_block("range_step")
        loop_after_bb = self.current_func.append_basic_block("range_after")
        self.builder.branch(loop_cond_bb)

        self.builder.position_at_end(loop_cond_bb)
        current = self.builder.load(counter)
        keep_going = self.builder.icmp_signed("<", current, end_val)
        if step_val is not None:
            # خطوة سالبة: العدّ تنازلي ويستمر ما دام العدّاد أكبر من النهاية
            keep_going = self.builder.select(
                self.builder.icmp_signed(">", step_val, I64(0)),
                keep_going, self.builder.icmp_signed(">", current, end_val),
            )
        self.builder.cbranch(keep_going, loop_body_bb, loop_after_bb)

        self.builder.position_at_end(loop_body_bb)
        self.builder.store(current, item_alloc)
        self.push_loop(loop_step_bb, loop_after_bb)
        self.execute_block(node.body)
        self.loop_stack.pop()
        if not self.builder.block.is_terminated:
            self.builder.branch(loop_step_bb)

        self.builder.position_at_end(loop_step_bb)
        step = step_val if step_val is not None else I64(1)
        self.builder.store(self.builder.add(self.builder.load(counter), step), counter)
        self.builder.branch(loop_cond_bb)

        self.builder.position_at_end(loop_after_bb)

    # ===================================================================
    #  التجميع والتنفيذ
    # ===================================================================

    def execute_program(self, program):
        """يولّد جمل المستوى الأعلى لكل وحدة بترتيب التبعيات (تهيئة المكتبات ثم البرنامج الرئيسي)."""
        self.program = program
        for module in program.modules:
            self.module_tables[module.key] = SymbolTable(parent=self.root_table)
        for module in program.modules:
            self.enter_module(module.key)
            self.symbol_table = self.main_table
            self.execute_top_level(module.nodes)

    def execute_top_level(self, nodes):
        """جمل المستوى الأعلى لملف: كتلة كغيرها، فخاتماتها تُنفَّذ عند نهاية جمله (نهاية البرنامج للملف الرئيسي)."""
        self.defer_frames = [[]]
        for node in nodes:
            self.execute_statement(node)
        if not self.builder.block.is_terminated:
            self.emit_defers(0)
        self.defer_frames = []

    def generate(self, ast_nodes):
        """يولّد IR البرنامج كله في self.module. ast_nodes: جمل برنامج من ملف واحد، أو modules.Program."""
        self.global_decl_names = global_declared_names(
            [module.nodes for module in ast_nodes.modules] if hasattr(ast_nodes, "modules") else ast_nodes)
        if self.debug_mem:
            # حرر بالافتراضي يفحص مالك الكتلة في وضع الكشف: حالات المخصصات تلزم قبل أول حرر (لا تطبع شيئاً
            # لبرنامج لا يستعمل المخصصات)
            self.allocators()
        self.register_tuples()
        try:
            if hasattr(ast_nodes, "modules"):
                self.execute_program(ast_nodes)
            else:
                self.execute_top_level(ast_nodes)
        finally:
            if self.shadow_path:
                self.shadow_write()     # يُكتب التقرير ولو أوقف خطأٌ التوليد (الاختلاف قد يكون سببه)

        if not self.builder.block.is_terminated:
            remaining = I64(0)
            if self.mem_report:
                remaining = self.emit_mem_report() or I64(0)
            if self._allocators is not None:
                self.target.flush_output(self, self.builder)
                left = self.builder.call(self._allocators.function("report"), [])
                remaining = self.builder.add(remaining, left)
            if self.mem_fail:
                # --debug-mem=fail (0.13.0، الدرجة 3): كتلة أو خانة باقية عند الخروج تُفشل التشغيل برمز خاص
                b = self.builder
                fail_bb, ok_bb = self.current_func.append_basic_block("mem_fail"), self.current_func.append_basic_block("mem_ok")
                b.cbranch(b.icmp_signed(">", remaining, I64(0)), fail_bb, ok_bb)
                b.position_at_end(fail_bb)
                self.target.error_printf(self, b, [self.string_pool.get_global_string_ptr(
                    b, "[memory] --debug-mem=fail: %lld left unfreed at exit, so the run failed\n"), remaining])
                b.ret(I32(memory_policy.DEBUG_MEM_FAIL_EXIT))
                b.position_at_end(ok_bb)
            self.builder.ret(I32(0))
        # أول ما تفعله دالة البرنامج، في خيطها: حارس المكدس
        self.alloca_builder.call(self.target.build_stack_guard(self), [])
        self.alloca_builder.branch(self.main_body_bb)

    def optimize_module(self, backing_mod, target_machine, level):
        """
        تحسينات LLVM على مستوى IR قبل توليد الكود (القياس في docs/performance.md):
          * دائماً (المستوى 0، التشغيل المباشر والبناء): تضمين النداءات المعلَّمة، ثم SROA (المتغيرات من الذاكرة
            إلى مسجِّلات) وتبسيط خفيف. يسرّع الكود المولَّد **ويقصّر** زمن الترجمة (مولّد الكود يستلم تعليمات أقل).
          * المستوى 2 (meem build، الافتراضي منذ 0.6.0): مسار O2 الكامل، وفيه تضمين الدوال. أسرع تنفيذاً وأطول ترجمةً.
            و meem build -O0 يعود إلى المستوى 0.
        برنامج ضخم جداً (يُولَّد كوده بالمستوى 0) لا يُحسَّن: زمن ترجمته هو الأولى.
        """
        if level >= 1:
            builder = binding.create_pass_builder(target_machine,
                                                  binding.create_pipeline_tuning_options(speed_level=level))
            builder.getModulePassManager().run(backing_mod, builder)
            return
        passes = binding.create_new_module_pass_manager()
        if self.needs_inliner:
            passes.add_always_inliner_pass()
        if level == 0:
            passes.add_sroa_pass()
            passes.add_instruction_combine_pass()
            passes.add_simplify_cfg_pass()
        tuning = binding.create_pipeline_tuning_options(speed_level=1)
        passes.run(backing_mod, binding.create_pass_builder(target_machine, tuning))

    def finish_module(self, emit_ir_path=None, triple=None, reloc="default", module_asm=None, optimize=0,
                      native_cpu=False, codemodel="jitdefault", block_threshold=FAST_COMPILE_BLOCK_THRESHOLD):
        """
        يتحقق من IR المولَّد ويجهّزه للترجمة: يرجع (وحدة LLVM، آلة الهدف). triple: هدف غير هذا الجهاز
        (للبناء المتقاطع)؛ reloc: نموذج إعادة التموضع ("pic" لملف كائني يُربط في ملف تنفيذي)؛ codemodel: نموذج
        الشيفرة ("small" للملف الكائني منذ 0.10.0: نداءات وعناوين قريبة بلا GOT؛ والتشغيل المباشر يبقى على افتراضي llvmlite).
        """
        if triple:
            self.module.triple = triple
        self.tbaa_apply()
        ir_text = str(self.module)
        if module_asm:
            # تجميع على مستوى الوحدة (نقطة البدء _start للربط بلا ملفات بدء من النظام)
            quoted = lambda line: line.replace("\\", "\\5C").replace('"', "\\22")
            lines = "".join(f'module asm "{quoted(line)}"\n' for line in module_asm.strip().splitlines())
            # بعد سطرَي الهدف: محلل LLVM يقرأ تعريفات الهدف في أول الوحدة فقط
            header_end = ir_text.index("\n", ir_text.index("target datalayout")) + 1
            ir_text = ir_text[:header_end] + lines + ir_text[header_end:]
        if emit_ir_path:
            with open(emit_ir_path, "w", encoding="utf-8") as f:
                f.write(ir_text)

        if triple:
            binding.initialize_all_targets()
            binding.initialize_all_asmprinters()
        else:
            binding.initialize_native_target()
            binding.initialize_native_asmprinter()
        if module_asm:
            binding.initialize_native_asmparser()

        target = binding.Target.from_triple(triple) if triple else binding.Target.from_default_triple()
        # زمن ترجمة LLVM يتزايد بأسرع من الخطي مع عدد الكتل في الدالة الواحدة (وكل عملية حسابية
        # مفحوصة تضيف كتلتين). البرنامج الضخم جداً يُترجم بالمستوى 0 (أسرع ترجمةً بمراتب، وأبطأ
        # تنفيذاً بنحو النصف)، فلا ينتظر صاحبه ثواني طويلة قبل أن يبدأ برنامجه.
        block_count = sum(len(fn.blocks) for fn in self.module.functions)
        opt_level = 0 if block_count > block_threshold else 2
        # -1: بلا تحسين IR (التضمين المعلَّم وحده)، للبرنامج الضخم
        ir_optimization = -1 if opt_level == 0 else optimize
        if native_cpu:
            # --cpu=native: تعليمات معالج هذا الجهاز (الملف قد لا يعمل على معالج أقدم)
            target_machine = target.create_target_machine(
                opt=opt_level, reloc=reloc, cpu=binding.get_host_cpu_name(),
                features=binding.get_host_cpu_features().flatten(), codemodel=codemodel)
        else:
            target_machine = target.create_target_machine(opt=opt_level, reloc=reloc, codemodel=codemodel)
        try:
            backing_mod = binding.parse_assembly(ir_text)
            # تخطيط بيانات الهدف (محاذاة i64 ثمانية في x86-64): بدونه يطوي المحسّن sizeof والإزاحات بتخطيط LLVM
            # الافتراضي (محاذاة i64 أربعة)، فلا يطابق هيكل_سي تخطيط C
            backing_mod.data_layout = str(target_machine.target_data)
            backing_mod.verify()
            self.optimize_module(backing_mod, target_machine, ir_optimization)
        except RuntimeError as e:
            first = str(e).strip().splitlines()
            summary = " | ".join(line.strip() for line in first[:3] if line.strip())
            raise CompilerError(
                f"verification of the generated LLVM code failed: {summary}",
                kind=PHASE_INTERNAL,
                hint="this is an internal problem in the compiler. Run the command with --emit-ir to save the intermediate code and inspect it.",
            ) from e

        return backing_mod, target_machine

    def build_object(self, ast_nodes, object_path, decide, emit_ir_path=None, line_buffered=True, optimize=2,
                     native_cpu=False):
        """
        يترجم البرنامج إلى ملف كائني يُربط في ملف تنفيذي مستقل (meem build). decide(مكتبات C التي تطلبها
        تصريحات «خارجي» المستدعاة) يرجع قرار الربط (build.plan): هدف غير هذا الجهاز، وهل يحمل الملف الكائني
        نقطة البدء _start نفسها. يرجع (المكتبات، القرار).
        """
        self.generate(ast_nodes)
        libraries = []
        for (_c_name, library) in self.extern_uses:
            if library and library not in libraries:
                libraries.append(library)
        chosen = decide(libraries)
        self.target.emit_startup(self, self.main_func, line_buffered)
        self.check_extern_symbols()             # الرمز المفقود خطأ ترجمة بموضعه في المصدر، لا خطأ ربط
        backing_mod, target_machine = self.finish_module(
            emit_ir_path, triple=chosen.get("triple"), reloc="pic", module_asm=chosen.get("module_asm"),
            optimize=optimize, native_cpu=native_cpu, codemodel="small", block_threshold=BUILD_BLOCK_THRESHOLD)
        with open(object_path, "wb") as f:
            f.write(target_machine.emit_object(backing_mod))
        return libraries, chosen

    def compile_and_run(self, ast_nodes, emit_ir_path=None, line_buffered=True, program_args=()):
        """يولّد البرنامج ويترجمه في الذاكرة وينفّذه (التشغيل المباشر). program_args: ما تعطيه نظام.وسائط()."""
        self.generate(ast_nodes)
        self.check_extern_symbols()
        backing_mod, target_machine = self.finish_module(emit_ir_path)
        engine = binding.create_mcjit_compiler(backing_mod, target_machine)
        engine.finalize_object()
        engine.run_static_constructors()

        if line_buffered and not os.isatty(1):
            line_buffer_c_stdout()

        if self.uses_program_args():
            # ما يفعله main في الملف المبني: الوسائط نصوص C تبقى حية طوال التنفيذ
            encoded = [arg.encode("utf-8", "surrogateescape") for arg in program_args]
            argv = (ctypes.c_char_p * (len(encoded) + 1))(*encoded, None)
            ctypes.c_int32.from_address(engine.get_global_value_address("_meem_argc")).value = len(encoded)
            ctypes.c_void_p.from_address(engine.get_global_value_address("_meem_argv")).value = ctypes.addressof(argv)

        func_ptr = engine.get_function_address("main")
        cfunc = ctypes.CFUNCTYPE(ctypes.c_int32)(func_ptr)
        return run_with_big_stack(cfunc)