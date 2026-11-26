"""Start the MCP server from anywhere: python C:\\path\\to\\eclipse-ui-mcp\\run_server.py"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ.setdefault("ECLIPSE_UI_HOME", str(HERE))

from eclipse_ui.server import main  # noqa: E402

main()
