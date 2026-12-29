"""MCP server: exposes the Eclipse UI automation layer as tools any MCP-capable LLM harness can call.

Run:  python -m eclipse_ui.server            (stdio transport, which is what desktop harnesses use)
"""
import json
import os
from pathlib import Path

from mcp.server.mcpserver import Image, MCPServer

from . import tasks as task_runner
from .ops import NeedsHuman, Ops, UIError

BASE = Path(os.environ.get("ECLIPSE_UI_HOME", Path(__file__).resolve().parents[1]))
CONFIG = json.loads((BASE / "config.json").read_text(encoding="utf-8"))
TASKS_FILE = BASE / "tasks.json"

INSTRUCTIONS = """Controls the Varian Eclipse windows on this computer by looking at the screen (OCR) and clicking/typing.
How to use it:
1. Prefer the task tools first: open_patient, export_plan (or run_task). They run a fixed, checked sequence and
   tell you exactly which step stopped and why.
2. If a task stops, look with read_screen (text + positions, cheap) or screenshot (image), fix just that step
   with click_text / hover_text / scroll / click_image / type_text / press_key, then continue.
   If a plan is not in the list, scroll the list and read the screen again until it shows or the list stops changing.
   Every action replies with a "screen" code. If it is the same after an action as before, nothing changed.
   To move several rows or fields at once, use press_key with repeat.
3. Find things by their visible text with click_text. For empty boxes, click next to their label using dx/dy,
   or use a saved picture with click_image.
4. Coordinates in every tool are pixels of the screenshot this server returns.
5. If a tool reports needs_human, stop and tell the user what is on screen. Never try to get around it."""

mcp = MCPServer("eclipse-ui", instructions=INSTRUCTIONS)
ops = Ops(CONFIG, BASE)


def _do(fn, window=None):
    try:
        ops.use_window(window)
        r = fn()
        return {"ok": True, **r} if isinstance(r, dict) else {"ok": True, "result": r}
    except NeedsHuman as e:
        return {"ok": False, "needs_human": True, "reason": str(e)}
    except UIError as e:
        return {"ok": False, "reason": str(e)}


def _tasks():
    return json.loads(TASKS_FILE.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- looking
@mcp.tool()
def screenshot(window: str | None = None) -> Image:
    """Screenshot of the target window only. window: a name from config.json (default: the current one)."""
    ops.use_window(window)
    return Image(data=ops.screenshot_png(), format="png")


@mcp.tool()
def read_screen(window: str | None = None) -> dict:
    """All text currently visible in the window, line by line, with [left, top, right, bottom] boxes. Cheaper than a screenshot."""
    return _do(lambda: {"lines": ops.read_screen()}, window)


@mcp.tool()
def find_text(text: str, window: str | None = None) -> dict:
    """Where a word or phrase is on screen. Exact matches first, then close OCR misreads."""
    return _do(lambda: {"matches": ops.find_text(text)}, window)


@mcp.tool()
def wait_for_text(text: str, timeout: float = 30, gone: bool = False, window: str | None = None) -> dict:
    """Wait until text appears (or disappears, with gone=true)."""
    return _do(lambda: ops.wait_for_text(text, timeout, gone), window)


# ---------------------------------------------------------------- acting
@mcp.tool()
def click_text(text: str, button: str = "left", clicks: int = 1, nth: int = 1, dx: int = 0, dy: int = 0,
               window: str | None = None) -> dict:
    """Click visible text wherever it currently is. button: left|right. clicks: 2 for double-click.
    nth: which match when the text appears more than once (1 = first, menu items rank first).
    dx/dy: click this many screenshot pixels away from the text, e.g. dx=150 to hit the empty box right of a label."""
    return _do(lambda: ops.click_text(text, button, clicks, nth, dx, dy), window)


@mcp.tool()
def click_at(x: int, y: int, button: str = "left", clicks: int = 1, window: str | None = None) -> dict:
    """Click a point given in screenshot pixels. Use when the target has no text and no saved picture."""
    return _do(lambda: ops.click_at(x, y, button, clicks), window)


@mcp.tool()
def click_image(name: str, button: str = "left", clicks: int = 1, dx: int = 0, dy: int = 0,
                window: str | None = None) -> dict:
    """Click a saved picture (anchor), e.g. an empty search box or an icon-only button. See list_anchors."""
    return _do(lambda: ops.click_image(name, button, clicks, dx, dy), window)


@mcp.tool()
def hover_text(text: str, nth: int = 1, window: str | None = None) -> dict:
    """Move the mouse onto visible text without clicking, e.g. to open the Export submenu."""
    return _do(lambda: ops.hover_text(text, nth), window)


@mcp.tool()
def scroll(x: int, y: int, direction: str = "down", notches: int = 3, window: str | None = None) -> dict:
    """Scroll the mouse wheel over a point in screenshot pixels, e.g. a long plan list. direction: up|down.
    Read the screen again afterwards."""
    return _do(lambda: ops.scroll(x, y, direction, notches), window)


@mcp.tool()
def save_anchor(name: str, left: int, top: int, right: int, bottom: int, window: str | None = None) -> dict:
    """Save part of the current screenshot (box in screenshot pixels) as a picture click_image can find later.
    Include an edge or border: a box of one flat color cannot be found."""
    return _do(lambda: ops.save_anchor(name, left, top, right, bottom), window)


@mcp.tool()
def list_anchors() -> dict:
    """Names of saved pictures usable with click_image."""
    return {"ok": True, "anchors": ops.list_anchors()}


@mcp.tool()
def type_text(text: str, clear_first: bool = False, window: str | None = None) -> dict:
    """Type into whatever field has focus (click it first). Refuses on sign-in or password screens."""
    return _do(lambda: ops.type_text(text, clear_first), window)


@mcp.tool()
def press_key(keys: str, repeat: int = 1, window: str | None = None) -> dict:
    """Press a key or combination: 'enter', 'tab', 'esc', 'ctrl+a', 'down'."""
    return _do(lambda: ops.press_key(keys, repeat), window)


# ---------------------------------------------------------------- tasks
@mcp.tool()
def list_tasks() -> dict:
    """The fixed task sequences in tasks.json and the parameters each one needs."""
    return {"ok": True, "tasks": {k: {"params": v.get("params", []), "description": v.get("description", "")}
                                  for k, v in _tasks().items()}}


@mcp.tool()
def run_task(name: str, params: dict) -> dict:
    """Run a task from tasks.json, e.g. run_task('export_plan', {'plan_id': 'xtest', 'preset': 'C:\\\\Export on local computer'})."""
    t = _tasks()
    if name not in t:
        return {"ok": False, "reason": f"unknown task '{name}'. Tasks: {list(t)}"}
    r = task_runner.run(ops, name, t[name], params)
    return {"ok": r["status"] == "ok", **r}


@mcp.tool()
def open_patient(patient_id: str) -> dict:
    """Search for a patient by ID and open them."""
    return run_task("open_patient", {"patient_id": patient_id})


@mcp.tool()
def export_plan(plan_id: str, preset: str) -> dict:
    """Export a plan of the open patient: right-click the plan, Export, then the named destination preset."""
    return run_task("export_plan", {"plan_id": plan_id, "preset": preset})


def main():
    mcp.run("stdio")


if __name__ == "__main__":
    main()
