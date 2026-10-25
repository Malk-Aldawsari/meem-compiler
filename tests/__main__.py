# my_compiler/tests/__main__.py
import sys
import unittest

from . import test_cli, test_dict_modes, test_std_modules, test_examples, test_differential, test_docs, test_golden, test_language, test_memory, test_modules, test_stdlib, test_tools
from . import test_message_ids, test_fuzz_parser, test_stress

if __name__ == "__main__":
    loader = unittest.defaultTestLoader
    suite = unittest.TestSuite([loader.loadTestsFromModule(m) for m in (test_golden, test_language, test_tools, test_modules, test_cli, test_stdlib, test_memory, test_docs, test_dict_modes, test_std_modules, test_examples, test_differential, test_message_ids, test_fuzz_parser, test_stress)])
    result = unittest.TextTestRunner().run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
