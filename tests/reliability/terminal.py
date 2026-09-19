"""Guest command contracts and composed native-text pipelines."""
from run import guest_test

if __name__ == "__main__":
    raise SystemExit(guest_test("sw/user/cat", "cat.t27", "terminal",
        "terminal checks passed", programs=("cat", "head", "tail", "sort", "uniq", "cut", "tee", "cmp", "search", "diff", "cp", "rm", "find", "archive", "test", "echo")))
