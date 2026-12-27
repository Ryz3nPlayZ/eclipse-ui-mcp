import asyncio


def test_server_exposes_the_tools():
    from eclipse_ui.server import mcp
    names = {t.name for t in asyncio.run(mcp.list_tools())}
    assert {"screenshot", "read_screen", "find_text", "click_text", "click_at", "click_image", "save_anchor",
            "type_text", "press_key", "wait_for_text", "list_tasks", "run_task", "open_patient",
            "export_plan",
            "hover_text", "scroll"} <= names


def test_tasks_file_is_valid():
    from eclipse_ui.server import list_tasks
    t = list_tasks()["tasks"]
    assert t["export_plan"]["params"] == ["plan_id", "preset"]
    assert t["open_patient"]["params"] == ["patient_id"]
