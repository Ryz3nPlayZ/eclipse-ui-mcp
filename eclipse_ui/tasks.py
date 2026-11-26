"""Runs a fixed sequence of steps from tasks.json, filling in {placeholders} like {patient_id}.

Each step is checked: after it runs, its "expect" text must show up, and before every step the
screen is checked for anything in stop_if_visible (authorization prompts, sign-in, ...).
The result always says exactly where it stopped and why, so a calling LLM can take over from there.
"""
import time

from .ops import NeedsHuman, UIError

STEP_KINDS = {"window", "click_text", "click_image", "type", "key", "wait_text", "sleep"}


def _fill(value, params):
    if isinstance(value, str):
        try:
            return value.format(**params)
        except KeyError as e:
            raise UIError(f"missing parameter {e} for this task")
    return value


def _has_todo(step):
    return any(isinstance(v, str) and "TODO" in v for v in step.values())


def run(ops, task_name, task, params):
    missing = [p for p in task.get("params", []) if not params.get(p)]
    if missing:
        return {"status": "failed", "reason": f"missing parameters: {missing}"}
    done = []
    for i, raw in enumerate(task["steps"]):
        desc = raw.get("note") or f"{raw.get('do')} {raw.get('text') or raw.get('name') or raw.get('keys') or ''}".strip()
        if _has_todo(raw):
            return {"status": "not_configured", "step": i, "step_description": desc, "done": done,
                    "reason": f"step {i} of '{task_name}' still has a TODO in tasks.json; fill in the real on-screen text"}
        step = {k: _fill(v, params) for k, v in raw.items()}
        kind = step.get("do")
        if kind not in STEP_KINDS:
            return {"status": "failed", "step": i, "reason": f"unknown step type '{kind}'", "done": done}
        try:
            if kind == "window":
                ops.use_window(step["name"])
            else:
                ops.lines()            # fresh look at the screen
                ops._guard_screen()
            if kind == "click_text":
                ops.click_text(step["text"], step.get("button", "left"), step.get("clicks", 1),
                               step.get("nth", 1), step.get("dx", 0), step.get("dy", 0))
            elif kind == "click_image":
                ops.click_image(step["name"], step.get("button", "left"), step.get("clicks", 1),
                                step.get("dx", 0), step.get("dy", 0))
            elif kind == "type":
                ops.type_text(step["text"], step.get("clear", False))
            elif kind == "key":
                ops.press_key(step["keys"], step.get("repeat", 1))
            elif kind == "wait_text":
                ops.wait_for_text(step["text"], step.get("timeout", 30), step.get("gone", False))
            elif kind == "sleep":
                time.sleep(float(step.get("seconds", 1)))
            if step.get("expect"):
                ops.wait_for_text(step["expect"], step.get("timeout", 10))
        except NeedsHuman as e:
            return {"status": "needs_human", "step": i, "step_description": desc, "reason": str(e), "done": done}
        except UIError as e:
            if step.get("optional"):
                done.append(f"{i}: {desc} (skipped: {e})")
                continue
            return {"status": "failed", "step": i, "step_description": desc, "reason": str(e), "done": done}
        done.append(f"{i}: {desc}")
    return {"status": "ok", "done": done}
