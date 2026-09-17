"""Native pixel handoff, including malformed/truncated streams."""
from run import guest_test, do

if __name__ == "__main__":
    do.BUILD.mkdir(parents=True, exist_ok=True)
    raise SystemExit(guest_test("sw/app/paint", "e_main.t27", "pixels", "pixel handoff checks passed"))
