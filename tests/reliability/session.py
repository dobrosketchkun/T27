"""Real guest session ownership, authorization, settings and workspace restore."""
from run import guest_test, do

if __name__ == "__main__":
    do.BUILD.mkdir(parents=True, exist_ok=True)
    raise SystemExit(guest_test("sw/user/sessionctl", "sessionctl.t27", "session",
                               "session checks passed", programs=("session", "runapp")))
