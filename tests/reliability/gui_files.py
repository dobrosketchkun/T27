from run import guest_test
if __name__ == "__main__":
    raise SystemExit(guest_test("sw/app/files", "main.t27", "gui_files", "GUI file workflow checks passed", programs=("archive",)))
