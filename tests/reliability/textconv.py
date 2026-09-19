"""Strict UTF-8 boundaries and destination-preserving import failures."""
from run import guest_test, do

if __name__ == "__main__":
    do.BUILD.mkdir(parents=True, exist_ok=True)
    raise SystemExit(guest_test("sw/user/textconv", "textconv.t27", "textconv",
                               "text boundary checks passed", programs=("textconv",)))
