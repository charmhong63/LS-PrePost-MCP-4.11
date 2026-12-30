"""Build local stdio client settings for Windows LS-PrePost 4.11 (Ansys 2024 R2)."""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

if __package__:
    from .serve_411 import batch_profile
else:
    from serve_411 import batch_profile

ROOT = Path(__file__).resolve().parents[1]
NAME = "lspp411"


def check_interpreters(root: Path, home: Path):
    """Test each trusted interpreter in isolation before emitting any client files."""
    probe = subprocess.run(
        [str(home / "python.exe"), "-I", "-S", "-B", "-c",
         "import sys; print(sys.implementation.name, *sys.version_info[:2], sys.maxsize.bit_length())"],
        capture_output=True, timeout=20, check=True)
    if probe.stdout.strip() != b"cpython 3 10 63":
        raise ValueError("The LS-PrePost Python home must be 64-bit CPython 3.10")
    subprocess.run(
        [sys.executable, "-I", "-X", "utf8", "-c", "import runpy,sys; runpy.run_path(sys.argv[1])",
         str(root / "tools" / "serve_411.py")], check=True, timeout=30)


def private_preferences(content: bytes, home: Path) -> bytes:
    """Change only pythonhome, preserving the original encoding and all other settings."""
    value = home.as_posix()
    if not value.isascii() or any(c in value for c in '\n\r\x00"'):
        raise ValueError("Use an ASCII Python 3.10 home with no quotes or control characters")
    line = b"pythonhome = " + value.encode("ascii")
    result, count = re.subn(rb"(?im)^[ \t]*pythonhome[ \t]*=[^\r\n]*", lambda _: line, content)
    if count != 1:
        raise ValueError("Expected one pythonhome setting in an initialized 4.11 lsppconf")
    return result


def client_files(root: Path, exe: Path, config: Path) -> dict[str, str]:
    env = {
        "LSPP_EXECUTABLE": str(exe),
        "LSPP_EXECUTABLES": json.dumps({"4.11": str(exe)}),
        "LSPP_CONFIG_SOURCE": str(config),
        "LSPP_WORKSPACE": str(root / "workspace"),
        "LSPP_ALLOWED_ROOTS": "",
    }
    cmd = sys.executable
    args = ["-I", "-X", "utf8", str(root / "tools" / "serve_411.py")]
    server = {"command": cmd, "args": args, "env": env}
    toml = [
        f"[mcp_servers.{NAME}]",
        f"command = {json.dumps(cmd, ensure_ascii=False)}",
        f"args = {json.dumps(args, ensure_ascii=False)}",
        f"[mcp_servers.{NAME}.env]",
        *(f"{k} = {json.dumps(v, ensure_ascii=False)}" for k, v in env.items()),
    ]
    return {
        "config.local.411.json": json.dumps({"mcpServers": {NAME: server}}, indent=2, ensure_ascii=False) + "\n",
        "config.local.411.toml": "\n".join(toml) + "\n",
    }


def setup(root: Path, exe: Path, home: Path, source: Path) -> None:
    exe = exe.resolve(strict=True)
    home = home.resolve(strict=True)
    for rel in ("python.exe", "python310.dll", "Lib/encodings/__init__.py"):
        if not (home / rel).is_file():
            raise ValueError(f"Missing {rel} under {home}. Specify --python-home for 64-bit CPython 3.10.")
    if not source.is_file():
        raise ValueError("Initialize LS-PrePost 4.11 first or specify --config-source for an existing lsppconf")
    private = root / ".runtime" / NAME / "lsppconf"
    workspace = root / "workspace"
    with batch_profile(exe):
        check_interpreters(root, home)
        files = client_files(root, exe, private)
    outputs = {private: private_preferences(source.read_bytes(), home)}
    outputs.update({root / name: text.encode("utf-8") for name, text in files.items()})
    for path, data in outputs.items():
        if path.exists() and path.read_bytes() != data:
            raise FileExistsError(f"Move the previous generated file aside before regenerating it: {path}")
    workspace.mkdir(exist_ok=True)
    private.parent.mkdir(parents=True, exist_ok=True)
    for path, data in outputs.items():
        if not path.exists():
            with path.open("xb") as stream:
                stream.write(data)
        print(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--executable", type=Path)
    parser.add_argument("--python-home", type=Path)
    parser.add_argument("--config-source", type=Path)
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("This setup is for Windows")
    ansys = os.environ.get("AWP_ROOT242")
    if not ansys and not (args.executable and args.python_home):
        parser.error("Set AWP_ROOT242 or specify both --executable and --python-home")
    base = Path(ansys or ".")
    setup(
        ROOT,
        args.executable or base / "ansys/bin/winx64/lsprepost411/lsprepost4.11.exe",
        args.python_home or base / "commonfiles/CPython/3_10/winx64/Release/python",
        args.config_source or Path(os.environ["APPDATA"]) / "LSTC/LS-PrePost4.11/lsppconf",
    )


if __name__ == "__main__":
    main()
