"""Quoted words and operators must survive shell and guest argv parsing."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do


def run():
    do.require_conda_env()
    image = do._guest_disk(["sh", "echo", "cat", "cp", "mkdir"], [
        ("environment", 'echo "$GREETING" > /inherited\nset GREETING child\necho "$GREETING" > /child-value\n')])
    script = r'''echo "two words" > "/quoted file"
cat "/quoted file"
echo 'literal | < > &' | cat
echo escaped\ space
cp "/quoted file" "/copy file"
cat "/copy file"
echo > "/middle redirect" "after redirect"
cat "/middle redirect"
echo "unfinished
echo survived
set GREETING "hello | world"
sh -e /apps/environment
echo "$GREETING" > /parent-value
echo '$GREETING' > /literal-variable
missing-program
echo $? > /last-status
unset GREETING
echo "$GREETING" > /unset-value
exit
'''
    output, tree = do._guest_run(image, script, "shell-quoting")
    for text in ["two words", "literal | < > &", "escaped space", "after redirect", "unfinished quote or escape", "survived"]:
        assert text in output, output
    import mkimage
    for name, expected in [("quoted file", "two words\n"), ("copy file", "two words\n"), ("middle redirect", "after redirect\n"),
                           ("inherited", "hello | world\n"), ("parent-value", "hello | world\n"),
                           ("child-value", "child\n"), ("literal-variable", "$GREETING\n"),
                           ("last-status", "1\n"), ("unset-value", "\n")]:
        data = tree[name][1]
        actual = "".join(chr(mkimage._word_at(data, i)) for i in range(len(data)//6))
        assert actual == expected, (name, actual)
    print("ok: shell quoting, redirection and spaced paths")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
