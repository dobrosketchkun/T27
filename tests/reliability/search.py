"""Recursive guest search, sector-spanning matches and asynchronous cancellation."""
from run import guest_test, do

if __name__ == "__main__":
    do.BUILD.mkdir(parents=True, exist_ok=True)
    raise SystemExit(guest_test("sw/user/search", "search.t27", "search",
                               "directory search checks passed", programs=("search",)))
