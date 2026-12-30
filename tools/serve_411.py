"""Dedicated Windows LS-PrePost 4.11 stdio entrypoint. One installation per process."""

import inspect
import json
import re
import sys
import time
from contextlib import contextmanager
from dataclasses import replace
from functools import wraps
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from ls_prepost_mcp import sessions
from ls_prepost_mcp.compact_server import CompactTools
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.jobs import Jobs, atomic_json
from ls_prepost_mcp.knowledge_mcp import reference_tool
from ls_prepost_mcp.native import versions
from ls_prepost_mcp.result_validity import reject_adaptive_family
from ls_prepost_mcp.service import Service
from ls_prepost_mcp.sessions import Sessions

if __package__:
    from .stress_411 import render_mises
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from stress_411 import render_mises

FAMILY = "4.11"
MISES_NOTE = (
    "4.11 snapshot code 9 uses the maximum von Mises stress across stored points per element "
    "and filters deleted elements when an element mask exists. Native tables can use different sampling."
)


class SessionPath(type(Path())):
    """Retry transient Windows sharing errors on a published file, never the operation."""

    def read_text(self, *args, **kwargs):
        for attempt in range(6):
            try:
                return super().read_text(*args, **kwargs)
            except PermissionError as exc:
                if getattr(exc, "winerror", None) not in (5, 32, 33) or attempt == 5:
                    raise
                time.sleep(0.01 * 2**attempt)


class SessionJob411(sessions.SessionJob):
    def __post_init__(self):
        super().__post_init__()
        object.__setattr__(self, "directory", SessionPath(self.directory))


def validate_executable(executable: Path | None):
    if not executable or not executable.is_file():
        raise ValueError("LSPP_EXECUTABLE must point to an installed LS-PrePost 4.11 executable")
    detected = versions.profile(executable)
    # The upstream profile gives 4.11 priority even in the fixed numeric field.
    # Require both version strings independently. Ansys v242 has stale fixed 4.9.0.1.
    if (detected["version_source"] != "file_version_resource" or not detected["product_name"]
            or not all(re.fullmatch(r"4\.11(?:\.\d+)*", detected[key] or "")
                       for key in ("file_version", "product_version"))):
        raise ValueError("Expected Windows LS-PrePost 4.11 file and product version strings")


@contextmanager
def batch_profile(executable: Path | None):
    """Bind the upstream policy and resource reader for this dedicated process only."""
    validate_executable(executable)
    pinned = executable.resolve(strict=True)
    identity = pinned.stat()
    reader = versions.read_version_resource
    resource = dict(reader(pinned) or {})

    def read_pinned(path):
        # All upstream installation and batch checks consult this reader. Never
        # fall back to a filename hint or allow another executable in this process.
        target = Path(path).resolve(strict=True)
        stat = target.stat()
        if (target != pinned or (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns) !=
                (identity.st_dev, identity.st_ino, identity.st_size, identity.st_mtime_ns)):
            raise ValueError("LS-PrePost executable changed. Restart the 4.11 server.")
        current = reader(target)
        if not current or current != resource:
            raise ValueError("LS-PrePost version resource changed. Restart the 4.11 server.")
        return current

    original = versions.CAPABILITIES[FAMILY]
    original_job = sessions.SessionJob
    sessions.SessionJob = SessionJob411
    versions.read_version_resource = read_pinned
    versions.CAPABILITIES[FAMILY] = {
        "policy": "regression_subset", "batch": True, "queue_model_identity": False,
        "win32_gui": True,
        "evidence": "Windows 4.11.3 (file 4.11.0.1): batch and owned Win32 GUI subset. Other builds unverified.",
    }
    try:
        validate_executable(pinned)
        versions.require_installation(executable, version=FAMILY)
        yield
    finally:
        sessions.SessionJob = original_job
        versions.read_version_resource = reader
        versions.CAPABILITIES[FAMILY] = original


class Jobs411(Jobs):
    def create(self, action, parameters):
        directory, manifest = super().create(action, parameters)
        if action == "native_postprocess_case":
            manifest["warnings"].append(MISES_NOTE)
            atomic_json(directory / "job.json", manifest)
        return directory, manifest


class Sessions411(Sessions):
    def __init__(self, settings):
        super().__init__(settings)
        self.root = settings.workspace / "sessions411"

    def directory(self, ident):
        return SessionPath(super().directory(ident))

    def start(self, *, transport="win32"):
        if transport != "win32":
            raise ValueError("4.11 sessions require the interactive Windows desktop")
        versions.require_installation(self.settings.native_executable(), version=FAMILY)
        return super().start(transport=transport)

    def save(self, ident, data):
        if data["state"] == "starting" and not data.get("adapter411"):
            # 4.11 returns the process directory for an absolute slash-separated
            # keyword path. Change only the bridge staged in this new session.
            with (self.directory(ident) / "native_commands.py").open("a", encoding="utf8") as stream:
                stream.write("""
_open_model = open_model
def open_model(path, kind="keyword", openc=False, style="posix"):
    if kind == "keyword" and os.path.isabs(path):
        path, style = os.path.normpath(path), "native"
    return _open_model(path, kind, openc, style)
""")
            data["adapter411"] = 1
        super().save(ident, data)

    def read(self, ident):
        data = super().read(ident)
        directory = self.directory(ident)
        if (data.get("adapter411") != 1 or data["session_id"] != ident or data["engine_transport"] != "win32"
                or Path(data["directory"]).resolve() != directory
                or Path(data["process"]["exe"]).resolve() != self.settings.native_executable().resolve()):
            raise ValueError("Not an owned 4.11 session")
        if data["process_alive"]:
            ready = json.loads((directory / "ready.json").read_text("utf8"))
            if ready.get("session_id") != ident or ready.get("pid") != data["process"]["pid"]:
                raise ValueError("4.11 session bootstrap mismatch")
        return data

    def stage_input(self, ident, path, file_type):
        if file_type == "d3plot":
            reject_adaptive_family(self.settings.input_path(path))
        return super().stage_input(ident, path, file_type)


class Service411(Service):
    def __init__(self, settings):
        super().__init__(settings)
        self.jobs = Jobs411(settings.workspace)

    def _session_manager(self):
        return Sessions411(self.settings)

    def render_snapshot(self, model: str, file_type: str = "keyword", view: str = "isometric",
                        state: int | None = None, fringe_code: int | None = None, averaging: str | None = None,
                        entity_type: str | None = None, integration_point: str = "max") -> dict:
        """Render native PNG. For 4.11 d3plot code 9 use an explicit state and optionally shell/solid, max or a 1-based stored point. CSV retains unaveraged values."""
        if fringe_code == 9:
            if file_type != "d3plot":
                raise ValueError("Mises rendering requires d3plot")
            return render_mises(self, model=model, state=state, view=view, averaging="none" if averaging is None else averaging,
                                entity_type=entity_type, integration_point=integration_point)
        if entity_type is not None or integration_point != "max":
            raise ValueError("Point selection requires fringe_code=9")
        return super().render_snapshot(model, file_type, view, state, fringe_code, "minmax" if averaging is None else averaging)

    @wraps(Service.gui_session_action)
    def gui_session_action(self, session_id, action, parameters):
        if action == "render_snapshot" and isinstance(parameters, dict) and parameters.get("fringe_code") == 9:
            options = dict(parameters)
            if set(options) - {"state", "view", "averaging", "entity_type", "integration_point", "fringe_code"}:
                raise ValueError("Use open_in_gui_session to change the input model")
            options.pop("fringe_code")
            if options.get("averaging") is None:
                options["averaging"] = "none"
            options.setdefault("state", None)
            return render_mises(self, session_id=session_id, **options)
        return super().gui_session_action(session_id, action, parameters)

    def render_gui_field(self, session_id: str, entity_type: str, field: str, state: int, units: str,
                         integration_point: str | None = None, part_ids: list[int] | None = None,
                         color_range: list[float] | None = None, averaging: str | None = None,
                         validity_policy: str = "auto") -> dict:
        """For von_mises use max (default) or a one-based stored slot. Isolate selected parts, reset element blanking, fit isometric view. Auto uses available deletion flags. Other fields use the upstream native reader."""
        if field == "von_mises":
            return render_mises(self, session_id=session_id, action="render_gui_field", entity_type=entity_type,
                                state=state, units=units, integration_point="max" if integration_point is None else integration_point,
                                part_ids=part_ids, color_range=color_range, averaging="none" if averaging is None else averaging,
                                validity_policy=validity_policy)
        return super().render_gui_field(session_id, entity_type, field, state, units,
                                        "mid" if integration_point is None else integration_point,
                                        part_ids, color_range, "minmax" if averaging is None else averaging,
                                        "raw" if validity_policy == "auto" else validity_policy)

    @wraps(Service.set_gui_display)
    def set_gui_display(self, *args, **kwargs):
        options = inspect.signature(Service.set_gui_display).bind(self, *args, **kwargs).arguments
        if options.get("fringe_code") == 9:
            supported = {"self", "session_id", "state", "view", "averaging", "fringe_code", "center", "capture"}
            if not options.get("capture", True) or any(v is not None for k, v in options.items() if k not in supported):
                raise ValueError("4.11 code 9 captures a fitted snapshot. Apply other display changes separately.")
            return render_mises(self, session_id=options["session_id"], state=options.get("state"),
                                view=options.get("view") or "isometric", averaging=options.get("averaging") or "none",
                                action="set_gui_display")
        return super().set_gui_display(*args, **kwargs)

    @wraps(Service.run_on_version)
    def run_on_version(self, version, action, parameters):
        # Keep the 4.11 renderer for direct and nested image jobs. The upstream
        # version selector would construct a new base Service.
        if version == FAMILY and action in ("render_snapshot", "native_postprocess_case"):
            versions.require_installation(self.settings.native_executable(), version=version)
            result = getattr(self, action)(**parameters)
            result["installation_profile"] = version
            atomic_json(Path(result["job_directory"]) / "job.json", result)
            return result
        return super().run_on_version(version, action, parameters)


def build_server(settings: Settings) -> FastMCP:
    validate_executable(settings.executable)
    versions.require_installation(settings.executable, version=FAMILY)
    if any(name != FAMILY or path != settings.executable for name, path in settings.profiles.items()):
        raise ValueError("The dedicated 4.11 server accepts only the configured 4.11 installation")
    settings = replace(settings, profiles={FAMILY: settings.native_executable()})
    compact = CompactTools(Service411(settings))
    server = FastMCP("LS-PrePost-4.11", instructions=(
        "Use direct for batch and start_gui_session. Use gui with session_id for in-memory operations. "
        "Requires interactive Windows for GUI. Only a subset of the catalog is tested. " + MISES_NOTE
    ))
    server.tool()(compact.lspp_find_operations)
    server.tool()(compact.lspp_describe_operation)
    server.tool()(reference_tool(compact.lspp_run_operation))
    return server


def main():
    settings = Settings.from_env()
    with batch_profile(settings.executable):
        build_server(settings).run(transport="stdio")


if __name__ == "__main__":
    main()
