# eclipse-ui-mcp

A small program that lets an LLM click and type through Varian Eclipse on a Windows laptop, to find patients and export plans.

It runs entirely on the laptop. It looks at the Eclipse window (including Eclipse inside Citrix, since it only needs the pixels), reads the text on screen with the OCR built into Windows, and clicks or types where it needs to. Nothing is installed on, or run on, the hospital servers.

It is an **MCP server**, so any LLM harness that supports MCP can use it as a set of tools (Claude Desktop, Claude Code, and others).

## How it finds things

- **By text (most things):** `click_text("Export")` reads the screen and clicks the word wherever it currently is. This handles buttons and menu items that move around.
- **Empty boxes next to a label:** `click_text("Patient ID", dx=150)` clicks 150 px to the right of the label.
- **Things with no text (icons, empty search bars):** save a small picture of it once with `save_anchor`, then `click_image("search_bar")` finds it again anywhere on screen.
- **Typing:** click the field, then `type_text("...")`.

## Tools it gives the LLM

| Tool | What it does |
|---|---|
| `open_patient(patient_id)` | Fixed sequence: search for the patient and open them |
| `export_plan(plan_id, preset)` | Fixed sequence: right-click the plan, Export, pick the destination |
| `run_task(name, params)` / `list_tasks()` | Run any sequence defined in `tasks.json` |
| `read_screen()` | All text on screen with positions (cheap, no image) |
| `screenshot()` | Image of the Eclipse window only |
| `find_text(text)` | Where a word is on screen |
| `click_text(text, button, clicks, nth, dx, dy)` | Click a word, or a spot next to it |
| `hover_text(text)` / `scroll(x, y, direction)` | Open a submenu / move through a long list |
| `click_image(name)` / `save_anchor(...)` / `list_anchors()` | Click a saved picture / save one / list them |
| `click_at(x, y)` | Click a point (last resort) |
| `type_text(text)` / `press_key(keys)` | Type / press keys like `enter`, `tab`, `ctrl+a` |
| `wait_for_text(text, timeout)` | Wait for something to appear or disappear |

The fixed sequences report back either `ok` or exactly which step stopped and why (`failed`, `needs_human`, or `not_configured`), so the LLM can look at the screen and fix just that step.

## Setup

Quickest: tell your agent (for example zWork) to clone this repo and follow [SETUP.md](SETUP.md). Or run `python install.py` in this folder, which does the zWork setup.

By hand:

1. Install Python 3.10+ (python.org, or whatever IT provides).
2. In this folder: `pip install -r requirements.txt`
3. Add it to your LLM harness:
   - **Claude Code:** `claude mcp add eclipse-ui -- python "C:\path\to\eclipse-ui-mcp\run_server.py"`
   - **Claude Desktop:** add this to `claude_desktop_config.json`:
     ```json
     { "mcpServers": { "eclipse-ui": { "command": "python",
         "args": ["C:\\path\\to\\eclipse-ui-mcp\\run_server.py"] } } }
     ```

## First-time configuration (needs one look at the real screens)

`tasks.json` has the step sequences. The export sequence is already filled in. The patient-search steps have `TODO` markers because we don't have the exact on-screen text yet. Until they are filled in, `open_patient` stops at that step with `not_configured` and does nothing.

To fill them in: open Eclipse / User Home, have the LLM call `read_screen()` (or look yourself), and replace each `TODO` with the real label or button text. For an empty search box with no label, save a picture of it with `save_anchor` and change that step to `{"do": "click_image", "name": "<the name>"}`.

`config.json` holds the window titles (`"eclipse": "External Beam Planning"`, `"user_home": "^User Home$"`) and the safety settings below.

## Safety

- It only acts on the configured windows. Each title pattern must match exactly one open window.
- It refuses to click anything whose text contains words like "authoriz", "approve", or "delete", and stops if an "Authorization for export" box appears. A person has to handle those. (Edit `needs_human_words`, `stop_if_visible` and `allowed_clicks` in `config.json`.)
- It never types when a password or sign-in prompt is on screen.
- Every action is logged to `logs/actions-<date>.jsonl`.
- `"dry_run": true` in `config.json` logs what it would do without touching the mouse or keyboard.
- To stop it instantly, push the mouse hard into a corner of the screen.

## Things to know

- **The Eclipse/Citrix window has to be the focused window while it runs.** Citrix only shows the app as active when its window has focus on the laptop. If it isn't focused, the tool tries to bring it forward and otherwise stops with a clear message.
- You can't use the mouse yourself while it is working.
- OCR can misread very small or unusual text. Matching tolerates small misreads, and `nth` picks between repeats.
- Saved pictures and screenshots can show patient information. Keep pictures generic (empty boxes, icons), and don't commit them.
- Get IT's go-ahead before running this against production Eclipse.

## Tests

`python -m pytest` runs the OCR, picture matching, task runner and server checks. None of them touch the screen.
