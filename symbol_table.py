# my_compiler/symbol_table.py

class Symbol:
    def __init__(self, name: str, type_, is_const: bool = False):
        self.name = name
        self.type = type_
        self.is_const = is_const

class SymbolTable:
    def __init__(self, parent=None):
        self.parent = parent
        self.symbols = {}
        self.structs = {} if parent is None else parent.structs
        self.functions = {} if parent is None else parent.functions

    # --- طرق المفسر الدلالي (Semantic Analyzer) ---
    def define(self, name, symbol):
        self.symbols[name] = symbol

    def lookup(self, name):
        if name in self.symbols:
            return self.symbols[name]
        if self.parent:
            return self.parent.lookup(name)
        return None

    def lookup_struct(self, name):
        if name in self.structs:
            return self.structs[name]
        if self.parent:
            return self.parent.lookup_struct(name)
        return None

    def define_func(self, name, func_info):
        self.functions[name] = func_info

    def lookup_func(self, name):
        if name in self.functions:
            return self.functions[name]
        if self.parent:
            return self.parent.lookup_func(name)
        return None

    # --- طرق التنفيذ وLLVM IR (Evaluator) ---
    def set(self, name, ptr, var_type, is_const=False):
        self.symbols[name] = {"ptr": ptr, "type": var_type, "is_const": is_const}

    def get(self, name):
        if name in self.symbols:
            return self.symbols[name]
        if self.parent:
            return self.parent.get(name)
        raise SyntaxError(f"المتغير '{name}' غير معرف!")

    def contains(self, name):
        if name in self.symbols:
            return True
        if self.parent:
            return self.parent.contains(name)
        return False

    def define_struct(self, name, fields):
        self.structs[name] = fields

    def get_struct(self, name):
        if name in self.structs:
            return self.structs[name]
        if self.parent:
            return self.parent.get_struct(name)
        raise SyntaxError(f"الهيكل '{name}' غير معرف!")

    def contains_struct(self, name):
        if name in self.structs:
            return True
        if self.parent:
            return self.parent.contains_struct(name)
        return False

    def define_function(self, name, func_info):
        self.functions[name] = func_info

    def get_function(self, name):
        if name in self.functions:
            return self.functions[name]
        if self.parent:
            return self.parent.get_function(name)
        raise SyntaxError(f"الدالة '{name}' غير معرفة!")

    def contains_function(self, name):
        if name in self.functions:
            return True
        if self.parent:
            return self.parent.contains_function(name)
        return False