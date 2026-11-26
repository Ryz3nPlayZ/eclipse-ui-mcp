"""Task runner logic against a fake screen: placeholders, checks, stop conditions."""
from eclipse_ui import tasks
from eclipse_ui.ops import NeedsHuman, UIError


class FakeOps:
    def __init__(self, screen_text=(), fail_on=None, needs_human_on=None):
        self.screen = set(screen_text)
        self.calls = []
        self.fail_on, self.needs_human_on = fail_on, needs_human_on
        self.window = None

    def use_window(self, name): self.window = name
    def lines(self, fresh=True): return []
    def _guard_screen(self):
        if "Authorization for export" in self.screen:
            raise NeedsHuman("authorization dialog on screen")
    def click_text(self, text, *a):
        self.calls.append(("click", text, a))
        if text == self.fail_on:
            raise UIError(f"'{text}' not found")
        if text == self.needs_human_on:
            raise NeedsHuman("needs a person")
        if text == "Export":
            self.screen.add(r"C:\Export on local computer...")
    def type_text(self, text, clear=False): self.calls.append(("type", text))
    def press_key(self, keys, repeat=1): self.calls.append(("key", keys))
    def wait_for_text(self, text, timeout=10, gone=False):
        if text not in self.screen and not any(text in s for s in self.screen):
            raise UIError(f"timed out waiting for '{text}'")
    def click_image(self, *a): self.calls.append(("image", a))


EXPORT = {"params": ["plan_id", "preset"], "steps": [
    {"do": "click_text", "text": "{plan_id}", "button": "right"},
    {"do": "click_text", "text": "Export", "expect": "{preset}"},
    {"do": "click_text", "text": "{preset}"},
]}


def test_fills_placeholders_and_runs_in_order():
    ops = FakeOps()
    r = tasks.run(ops, "export_plan", EXPORT, {"plan_id": "xtest", "preset": r"C:\Export on local computer"})
    assert r["status"] == "ok", r
    assert [c[1] for c in ops.calls] == ["xtest", "Export", r"C:\Export on local computer"]
    assert ops.calls[0][2][0] == "right"


def test_missing_param():
    assert tasks.run(FakeOps(), "export_plan", EXPORT, {"plan_id": "xtest"})["status"] == "failed"


def test_reports_the_failing_step():
    r = tasks.run(FakeOps(fail_on="Export"), "export_plan", EXPORT, {"plan_id": "x", "preset": "p"})
    assert r["status"] == "failed" and r["step"] == 1 and "not found" in r["reason"]


def test_expect_check_catches_wrong_screen():
    steps = {"params": [], "steps": [{"do": "click_text", "text": "Open...", "expect": "Patient loaded"}]}
    r = tasks.run(FakeOps(), "t", steps, {})
    assert r["status"] == "failed" and "Patient loaded" in r["reason"]


def test_stops_for_a_human_when_authorization_shows_up():
    ops = FakeOps(screen_text={"Authorization for export"})
    r = tasks.run(ops, "export_plan", EXPORT, {"plan_id": "x", "preset": "p"})
    assert r["status"] == "needs_human" and ops.calls == []


def test_todo_steps_are_not_run():
    steps = {"params": [], "steps": [{"do": "click_text", "text": "TODO: fill me"}]}
    ops = FakeOps()
    r = tasks.run(ops, "t", steps, {})
    assert r["status"] == "not_configured" and ops.calls == []


def test_optional_step_failure_is_skipped():
    steps = {"params": [], "steps": [{"do": "wait_text", "text": "Done", "optional": True},
                                     {"do": "key", "keys": "enter"}]}
    r = tasks.run(FakeOps(), "t", steps, {})
    assert r["status"] == "ok" and "skipped" in r["done"][0]
