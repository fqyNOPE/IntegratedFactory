#!/usr/bin/env python3
"""Runs the headless verification cases of the Integrated Factory mod.

Usage:
    python verification/run.py smoke
    python verification/run.py smoke power

Every positional argument names a module under ``verification/cases/``. A case
is one Python function named ``test_*`` in that module; functions run in source
order and share a single fixture, so all cases of one invocation reuse one
Mindustry headless process. Each case function must call ``fx.reset(...)``
first, so cases do not observe world state left by an earlier case.

Exit code 0 means every assertion printed PASS; exit code 1 means at least one
assertion is red, and the failing line names the assertion, the compared member
and the expected value.
"""

import argparse
import importlib
import sys
from pathlib import Path

# Keeps repeated runs from leaving __pycache__ inside the tracked tree.
sys.dont_write_bytecode = True

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from verification.lib import checks  # noqa: E402
from verification.lib.fixture import Fixture, FixtureError  # noqa: E402


def case_functions(module):
    """Returns the module's ``test_*`` functions in source order."""
    functions = [
        (name, value)
        for name, value in vars(module).items()
        if name.startswith("test_") and callable(value) and getattr(value, "__module__", "") == module.__name__
    ]
    functions.sort(key=lambda item: item[1].__code__.co_firstlineno)
    return functions


def _single_line(message):
    return " | ".join(str(message).splitlines())


def main(argv):
    parser = argparse.ArgumentParser(description="Run headless verification cases.")
    parser.add_argument("cases", nargs="+", metavar="CASE", help="case module name under verification/cases/")
    parser.add_argument("--verbose", action="store_true", help="stream the game log to stdout")
    args = parser.parse_args(argv)

    fixture = Fixture(case="_".join(args.cases), verbose=args.verbose)
    failures = 0
    try:
        fixture.start()
        for case_name in args.cases:
            try:
                module = importlib.import_module(f"verification.cases.{case_name}")
            except ImportError as error:
                print(f"FAIL {case_name} -- cannot import case: {_single_line(error)}")
                failures += 1
                continue

            functions = case_functions(module)
            if not functions:
                print(f"FAIL {case_name} -- no test_* function defined")
                failures += 1
                continue

            for name, function in functions:
                try:
                    function(fixture)
                except checks.CheckFailed as failure:
                    print(f"FAIL {case_name}.{name} -- {_single_line(failure)}")
                    failures += 1
                except FixtureError as error:
                    print(f"FAIL {case_name}.{name} -- fixture error: {_single_line(error)}")
                    failures += 1
                except Exception as error:  # noqa: BLE001 - surface any case bug as one red line
                    print(f"FAIL {case_name}.{name} -- {type(error).__name__}: {_single_line(error)}")
                    failures += 1
    except FixtureError as error:
        print(f"FAIL fixture -- {_single_line(error)}")
        failures += 1
    finally:
        fixture.stop()

    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
