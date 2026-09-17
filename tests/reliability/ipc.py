"""Native guest mailboxes, descriptor delegation and unified readiness."""
from run import guest_test, do

if __name__ == "__main__":
    do.BUILD.mkdir(parents=True, exist_ok=True)
    raise SystemExit(guest_test("sw/user/echo", "echo.t27", "ipc",
                               "IPC and wait set checks passed"))
