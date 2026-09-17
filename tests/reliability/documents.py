"""Real editor loading/saving through a path-bound guest document broker."""
from run import guest_test, do

if __name__ == "__main__":
    do.BUILD.mkdir(parents=True, exist_ok=True)
    raise SystemExit(guest_test("sw/app/write", "f_loop.t27", "documents",
                               "delegated document checks passed", programs=("docopen", "runapp")))
