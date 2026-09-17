"""Concurrent resource capacity, failed allocation and exit reclamation."""
from run import guest_test, do

if __name__ == "__main__":
    do.BUILD.mkdir(parents=True, exist_ok=True)
    raise SystemExit(guest_test("sw/user/echo", "echo.t27", "resources",
                               "resource lifecycle checks passed"))
