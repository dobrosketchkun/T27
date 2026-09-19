from run import guest_test
if __name__ == "__main__":
    raise SystemExit(guest_test("sw/app/browse", "c_main.t27", "gui_reading", "GUI reading checks passed") or guest_test("sw/app/view", "view.t27", "gui_view", "GUI viewer checks passed"))
