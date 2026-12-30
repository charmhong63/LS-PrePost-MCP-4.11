"""Launch a managed GUI independently of any one MCP client's lifetime."""

import json
import os
import sys
from pathlib import Path

from ls_prepost_mcp.config import Settings

if __package__:
    from .serve_411 import Service411, batch_profile
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from serve_411 import Service411, batch_profile


def main():
    config = Path(__file__).resolve().parents[1] / "config.local.411.json"
    if not config.is_file():
        raise SystemExit("Run tools/setup_411.py before starting a GUI.")
    env = json.loads(config.read_text(encoding="utf8"))["mcpServers"]["lspp411"]["env"]
    for key in ("LSPP_WORKSPACE", "LSPP_EXECUTABLE", "LSPP_EXECUTABLES", "LSPP_CONFIG_SOURCE", "LSPP_ALLOWED_ROOTS"):
        os.environ[key] = env[key]
    settings = Settings.from_env()
    with batch_profile(settings.executable):
        meta = Service411(settings).start_gui_session()
        print(meta["session_id"], flush=True)


if __name__ == "__main__":
    main()
