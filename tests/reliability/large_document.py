"""Large documents exercise the actual editor storage, undo, save and buffers."""
from run import guest_test, do

if __name__ == "__main__":
    do.BUILD.mkdir(parents=True, exist_ok=True)
    raise SystemExit(guest_test("sw/app/write", "f_loop.t27", "large_document",
                               "large document checks passed", timeout=240, max_steps=4000000000))
