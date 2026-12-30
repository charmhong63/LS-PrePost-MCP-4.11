"""Exercise the generated compact MCP settings over stdio using only fresh test jobs."""

import argparse
import asyncio
import csv
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


async def invoke(session, operation, context=None, **arguments):
    envelope = dict(operation=operation, arguments=arguments, execution="gui" if context else "direct")
    if context:
        envelope["session_id"] = context
    reply = await session.call_tool("lspp_run_operation", envelope)
    check(not reply.isError, f"{operation}: {reply.content!r}")
    result = json.loads(reply.content[0].text)
    if "status" in result:
        check(result["status"] == "succeeded", f"{operation}: {result.get('error')}")
    print(operation, result.get("job_id", result.get("session_id", "")), flush=True)
    return result


async def run(session, operation, **arguments):
    result = await invoke(session, operation, **arguments)
    if operation != "list_installations":
        check(result.get("status") == "succeeded", f"{operation}: {result.get('error')}")
        check(result["process"]["capabilities"]["version"] == "4.11", "Unexpected executable")
        check(result["process"]["configuration"]["source_modified"] is False, "Config changed")
    return result


def artifact(result, name):
    row = next(item for item in result["artifacts"] if Path(item["path"]).name == name)
    path = Path(row["path"])
    check(row["validated"] and path.is_file() and path.stat().st_size > 0, f"Invalid {name}")
    return path


async def check_history(session, workspace):
    from lasso.dyna import D3plot
    if __package__:
        from .synthetic_shell_result import create_fixture
    else:
        from synthetic_shell_result import create_fixture

    # The fixture is synthetic. Modify only a fresh copy, with known nonzero motion.
    directory = Path(tempfile.mkdtemp(prefix="motion-", dir=workspace))
    source, _ = create_fixture(directory / "original")
    db = D3plot(str(source))
    db.arrays["node_displacement"][1, :, 2] += 0.125
    db.arrays["node_displacement"][2, :, 2] += 0.25
    db.arrays["node_displacement"][2, 7, 0] += 0.75
    path = directory / "d3plot"
    db.write_d3plot(str(path))
    history = await run(session, "extract_node_history", d3plot=str(path), node_ids=[11, 79],
                        quantity="displacement", states=[1, 2, 3], units="mm-ms-N")
    with artifact(history, "nodal.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    expected = {(state, node): ((state - 1) / 2, 0.75 if (state, node) == (3, 79) else 0, 0,
                                (state - 1) / 8) for state in (1, 2, 3) for node in (11, 79)}
    actual = {(int(row["state"]), int(row["node_id"])): tuple(float(row[k]) for k in ("time", "x", "y", "z"))
              for row in rows}
    check(len(rows) == 6 and actual == expected, f"Unexpected displacement history: {actual}")
    print(artifact(history, "nodal.csv"))
    return path


def check_contour(result, expected):
    with artifact(result, "field.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    values = {int(row["entity_id"]): float(row["von_mises"]) for row in rows}
    check(len(rows) == len(expected) and values == expected, f"Incorrect element stresses {values}")
    data = result["data"]
    check(data["validity_policy"] == "alive" and data["native_receipt"]["count"] == len(rows),
          "Native element count mismatch")
    check((data["minimum"], data["maximum"]) == (min(values.values()), max(values.values())), "Bad extrema")
    print(artifact(result, "snapshot.png"), flush=True)


async def check_gui(session, settings, model, result_path):
    meta = await invoke(session, "start_gui_session")
    sid = meta["session_id"]
    try:
        check(meta["state"] == "ready" and meta["process_alive"], "No live owned process")
        await invoke(session, "open_in_gui_session", session_id=sid, path=model)
        info = await invoke(session, "inspect_model", context=sid)
        check(info["data"]["counts"]["nodes"] == 105, "GUI keyword model mismatch")
        await invoke(session, "set_gui_display", context=sid, center=True, view="isometric", capture=False)
        artifact(await invoke(session, "render_snapshot", context=sid), "snapshot.png")
        await invoke(session, "checkpoint_gui_session", session_id=sid)
        await invoke(session, "open_in_gui_session", session_id=sid, path=str(result_path), file_type="d3plot")
        check_contour(await invoke(session, "set_gui_display", context=sid, state=3, fringe_code=9), {9001: 90})
        # Connect from a separate MCP process with only the persisted ID.
        async with stdio_client(settings) as streams, ClientSession(*streams) as other:
            await other.initialize()
            resumed = await invoke(other, "inspect_gui_session", session_id=sid)
            check(resumed["process"] == meta["process"], "GUI process changed")
            result = await invoke(other, "render_snapshot", context=sid, state=1, fringe_code=9)
            check_contour(result, {101: 30, 305: 3000, 9001: 90})
            check(result["data"]["native_receipt"]["pid"] == meta["process"]["pid"], "Wrong render PID")
        result = await invoke(session, "render_gui_field", context=sid, state=2, field="von_mises",
                              entity_type="shell", integration_point="2", units="Pa", validity_policy="alive")
        check_contour(result, {101: 20, 9001: 60})
        result = await invoke(session, "render_gui_field", context=sid, state=1, field="von_mises",
                              entity_type="shell", integration_point="3", units="Pa", part_ids=[7])
        check_contour(result, {101: 30, 305: 3000})
    finally:
        closed = await invoke(session, "close_gui_session", session_id=sid, save_checkpoint=False)
        check(closed["state"] == "closed" and not closed["process_alive"], "GUI did not close")


async def check_reconnect(settings, path):
    # Some Windows clients close all child processes on stdio disconnect.
    # Give this GUI its own lifetime, as the double-click launcher does.
    launcher = [sys.executable, "-I", "-X", "utf8", str(ROOT / "tools/gui_411.py")]
    sid = subprocess.check_output(launcher, text=True).strip()
    check(len(sid) == 32, "Expected a session ID from the independent launcher")
    try:
        async with stdio_client(settings) as streams, ClientSession(*streams) as first:
            await first.initialize()
            meta = await invoke(first, "inspect_gui_session", session_id=sid)
            await invoke(first, "open_in_gui_session", session_id=sid, path=str(path), file_type="d3plot")
        async with stdio_client(settings) as streams, ClientSession(*streams) as second:
            await second.initialize()
            resumed = await invoke(second, "inspect_gui_session", session_id=sid)
            check(resumed["process_alive"] and resumed["process"] == meta["process"], "Lost independent GUI")
            result = await invoke(second, "render_snapshot", context=sid, state=2, fringe_code=9)
            check_contour(result, {101: 30, 9001: 90})
    finally:
        async with stdio_client(settings) as streams, ClientSession(*streams) as last:
            await last.initialize()
            closed = await invoke(last, "close_gui_session", session_id=sid, save_checkpoint=False)
            check(closed["state"] == "closed" and not closed["process_alive"], "Independent GUI did not close")


async def smoke(render, results, gui=False, check_only=False):
    config = json.loads((ROOT / "config.local.411.json").read_text(encoding="utf8"))["mcpServers"]["lspp411"]
    settings = StdioServerParameters(**config)
    async with stdio_client(settings) as streams, ClientSession(*streams) as session:
        hello = await session.initialize()
        check(hello.serverInfo.name == "LS-PrePost-4.11", "Expected the dedicated server")
        names = {tool.name for tool in (await session.list_tools()).tools}
        check({"lspp_find_operations", "lspp_describe_operation", "lspp_run_operation"} <= names,
              "Expected compact MCP tools")
        for tool, args in (("lspp_find_operations", {"query": "inspect_model"}),
                           ("lspp_describe_operation", {"operation": "inspect_model"})):
            reply = await session.call_tool(tool, args)
            check(not reply.isError and "inspect_model" in reply.content[0].text, f"Failed {tool}")
        listing = await run(session, "list_installations")
        profile = next(item for item in listing["profiles"] if item["version"] == "4.11")
        check(profile["exists"] and profile["capabilities"]["batch"], "Missing 4.11 batch installation")
        if check_only:
            check(profile["capabilities"]["win32_gui"], "Missing Win32 profile")
            print("PASS: 4.11 MCP stdio and executable metadata. No native process launched.")
            return
        probe = await run(session, "run_on_version", version="4.11", action="probe_environment", parameters={})
        check(probe["data"]["python_version"].startswith("3.10."), "Expected embedded Python 3.10")
        mesh = await run(session, "create_solid_box", divisions=[6, 4, 2], size=[60, 40, 20], units="mm-ms-N")
        model = str(artifact(mesh, "model.k"))
        print(model)
        info = await run(session, "inspect_model", model=model)
        counts = info["data"]["counts"]
        check((counts["nodes"], counts["elements"]) == (105, 48), f"Unexpected model counts: {counts}")
        scl = await run(session, "probe_scl", model=model)
        check(scl["data"]["scl_nodes"] == 105, "SCL node count mismatch")
        if render:
            print(artifact(await run(session, "render_snapshot", model=model), "snapshot.png"))
        if results or gui:
            path = await check_history(session, Path(config["env"]["LSPP_WORKSPACE"]))
            if render:
                result = await run(session, "render_snapshot", model=str(path), file_type="d3plot",
                                   state=1, fringe_code=9)
                check_contour(result, {101: 30, 305: 3000, 9001: 90})
            if gui:
                await check_gui(session, settings, model, path)
                await check_reconnect(settings, path)
    print("PASS: 4.11 MCP stdio")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check MCP and installation only, without launching LS-PrePost")
    parser.add_argument("--render", action="store_true", help="Also run a graphics batch for a mesh PNG")
    parser.add_argument("--results", action="store_true", help="Check synthetic d3plot motion")
    parser.add_argument("--gui", action="store_true", help="Test an owned interactive 4.11 session and contours")
    args = parser.parse_args()
    if args.check and (args.render or args.results or args.gui):
        parser.error("Use --check alone for the non-native check")
    asyncio.run(smoke(args.render, args.results, args.gui, args.check))
