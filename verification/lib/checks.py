"""Assertions shared by every verification case.

A case is one Python function that receives the fixture and calls these checks.
Every successful check prints one `PASS <label>` line. On failure it raises
`CheckFailed` with a single line that names the assertion, the mismatched
member and the expected value, so the runner can print exactly which assertion
is red without a traceback.
"""


class CheckFailed(AssertionError):
    """Raised when one assertion does not match the observed value."""


def check(label, actual, expected):
    """Fails unless `actual == expected`; prints the label on success."""
    if actual != expected:
        raise CheckFailed(f"{label}: expected {expected!r}, actual {actual!r}")
    print(f"PASS {label}")


def check_true(label, condition):
    """Fails unless `condition` is truthy."""
    if not condition:
        raise CheckFailed(f"{label}: expected truthy, actual {condition!r}")
    print(f"PASS {label}")


def check_false(label, condition):
    """Fails when `condition` is truthy."""
    if condition:
        raise CheckFailed(f"{label}: expected falsey, actual {condition!r}")
    print(f"PASS {label}")


def check_close(label, actual, expected, tolerance=1e-4):
    """Fails unless `actual` is within `tolerance` of `expected`."""
    if abs(actual - expected) > tolerance:
        raise CheckFailed(f"{label}: expected {expected!r} (+-{tolerance!r}), actual {actual!r}")
    print(f"PASS {label}")


def check_in(label, member, container):
    """Fails unless `member` is in `container`."""
    if member not in container:
        raise CheckFailed(f"{label}: expected {member!r} in {container!r}, actual missing")
    print(f"PASS {label}")


def check_none(label, value):
    """Fails unless `value is None`."""
    if value is not None:
        raise CheckFailed(f"{label}: expected None, actual {value!r}")
    print(f"PASS {label}")
