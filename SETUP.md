# Setup instructions (for an agent such as zWork)

Windows only. You are setting up tools that click and type in Varian Eclipse, so follow this exactly.

1. Check `python --version` is 3.10 or newer. If Python is missing or an install is blocked, stop and tell the user. Do not work around it.
2. If this repo is not on the computer yet: `git clone https://github.com/Ryz3nPlayZ/eclipse-ui-mcp` (without git, download the ZIP from that page and unzip it).
3. In the repo folder run `python install.py`. If it fails, show the user the error.
4. Ask the user to restart zWork. The `eclipse-ui` server should then be listed under Custom servers as connected.

## First run

Use test patients only. Ask the user to confirm the open patient is a test patient before you take any screenshot.

1. Only call `read_screen`. Check the text matches what the user sees.
2. Fill in the `TODO` entries in `tasks.json` with the real on-screen labels, and confirm the `TODO-CHECK` ones.
3. Try one export of a test plan, telling the user each step before you do it.

If a tool returns `needs_human`, stop and tell the user. Never get around it.
