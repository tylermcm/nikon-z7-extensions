"""MIT. Fast exact-module f2 ARM audit; no camera/card or firmware generation."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import unittest
from build_z7_module import ROOT
from prepare_flash_review import require_private_output


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--module', type=Path, required=True)
    p.add_argument('--stock', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    out = require_private_output(a.output)
    os.environ['Z7_F2_MODULE'] = str(a.module.resolve())
    os.environ['Z7_F2_STOCK'] = str(a.stock.resolve())
    spec = importlib.util.spec_from_file_location('f2_tests', ROOT / 'tests/test_af_area_roles.py')
    tests = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tests)
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(tests))
    meta = json.loads((a.module / 'module.json').read_text())
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(dict(passed=result.wasSuccessful() and not result.skipped,
        tests=result.testsRun, failures=len(result.failures), errors=len(result.errors),
        module_sha256=meta['module_sha256'], camera_access=False,
        scope=tests.__doc__), indent=2) + '\n')
    raise SystemExit(0 if result.wasSuccessful() and not result.skipped else 1)


if __name__ == '__main__':
    main()
