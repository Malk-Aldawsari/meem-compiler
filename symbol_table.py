# my_compiler/symbol_table.py

class Symbol:
    def __init__(self, name, type_info, ptr=None, is_const=False):
        self.name = name
        self.type = type_info
        self.ptr = ptr
        self.is_const = is_const

class SymbolTable:
    def __init__(self, parent=None):
        self.parent = parent
        self.symbols = {}
        self.structs = {} if parent is None else parent.structs
        self.functions = {} if parent is None else parent.functions

    def define(self, name, symbol_or_type, ptr=None, is_const=False):
        if isinstance(symbol_or_type, Symbol):
            self.symbols[name] = {
                "ptr": symbol_or_type.ptr,
                "type": symbol_or_type.type,
                "is_const": symbol_or_type.is_const,
                "symbol": symbol_or_type
            }
        else:
            self.symbols[name] = {
                "ptr": ptr,
                "type": symbol_or_type,
                "is_const": is_const,
                "symbol": Symbol(name, symbol_or_type, ptr, is_const)
            }

    def set(self, name, ptr, var_type, is_const=False):
        self.define(name, var_type, ptr, is_const)

    def lookup(self, name):
        if name in self.symbols:
            s = self.symbols[name]
            return s.get("symbol") or Symbol(name, s["type"], s.get("ptr"), s.get("is_const", False))
        if self.parent:
            return self.parent.lookup(name)
        return None

    def get(self, name):
        if name in self.symbols:
            return self.symbols[name]
        if self.parent:
            return self.parent.get(name)
        raise SyntaxError(f"the variable '{name}' is not defined!")

    def contains(self, name):
        if name in self.symbols:
            return True
        if self.parent:
            return self.parent.contains(name)
        return False

    def contains_locally(self, name):
        return name in self.symbols

    def define_struct(self, name, fields):
        self.structs[name] = fields

    # الصفوف (0.14.0): هياكل بلا اسم تُسجَّل مرة للبرنامج كله، فتُرى في كل وحدة ونطاق (آخر السلسلة)
    SHARED_STRUCTS = {}

    def get_struct(self, name):
        if name in self.structs:
            return self.structs[name]
        if self.parent:
            return self.parent.get_struct(name)
        if name in SymbolTable.SHARED_STRUCTS:
            return SymbolTable.SHARED_STRUCTS[name]
        raise SyntaxError(f"the struct '{name}' is not defined!")

    def lookup_struct(self, name):
        if name in self.structs:
            return self.structs[name]
        if self.parent:
            return self.parent.lookup_struct(name)
        return SymbolTable.SHARED_STRUCTS.get(name)

    def contains_struct(self, name):
        if name in self.structs:
            return True
        if self.parent:
            return self.parent.contains_struct(name)
        return name in SymbolTable.SHARED_STRUCTS

    def define_function(self, name, func_info):
        self.functions[name] = func_info

    def get_function(self, name):
        if name in self.functions:
            return self.functions[name]
        if self.parent:
            return self.parent.get_function(name)
        raise SyntaxError(f"the function '{name}' is not defined!")

    def lookup_function(self, name):
        if name in self.functions:
            return self.functions[name]
        if self.parent:
            return self.parent.lookup_function(name)
        return None

    def contains_function(self, name):
        if name in self.functions:
            return True
        if self.parent:
            return self.parent.contains_function(name)
        return False

    # مرادفات للتوافق مع استدعاءات lookup_func و contains_func و define_func و get_func
    define_func = define_function
    get_func = get_function
    lookup_func = lookup_function
    contains_func = contains_function