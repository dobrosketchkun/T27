"""Fill the remaining image with a single directory of empty files."""
from run import guest_test


def fill(mkimage, tree):
    files = {}
    tree["wide"] = ("dir", files)
    # Measure actual system overhead, including this guest's executable.
    disk = mkimage._Disk()
    mkimage._write_dir(disk, tree, mkimage.isa.FIRST_DATA_SECTOR)
    # Each empty file needs its own chain and a directory entry.
    assert mkimage.isa.DIR_ENTRIES_PER_SECTOR == 1
    count = (disk.logical_end - disk.next_free) // 2
    print(f"Testing {count} files, spare sectors = {disk.logical_end - disk.next_free - count * 2}", flush=True)
    for index in range(count - 1):
        files[f"item-{index:05}"] = ("file", b"", False)
    files["zz-last"] = ("file", b"", False)


if __name__ == "__main__":
    raise SystemExit(guest_test("sw/app/files", "main.t27", "files_capacity",
        "capacity checks passed", populate=fill, timeout=600, max_steps=8000000000))
