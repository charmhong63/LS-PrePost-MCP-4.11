"""Local 4.11 adapter contracts. No LS-PrePost installation needed."""

import json
import subprocess
import tomllib
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from ls_prepost_mcp.compact_server import CompactTools
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.native import versions
from tools.serve_411 import MISES_NOTE, Jobs411, Service411, SessionJob411, batch_profile, build_server
from tools.setup_411 import check_interpreters, private_preferences, setup
from tools.stress_411 import stress_rows


@pytest.fixture
def installation(tmp_path, monkeypatch):
    exe = tmp_path / "renamed.exe"
    exe.touch()
    resource = dict(file_version="4.11.0.1", product_version="4.11.0.1",
                    fixed_file_version="4.9.0.1", product_name="LS-PrePost")
    monkeypatch.setattr(versions, "read_version_resource", lambda _: resource)
    return exe, resource


def test_411_registration_scoped_to_server_and_batch(installation, tmp_path):
    exe, _ = installation
    original = versions.CAPABILITIES["4.11"]
    with batch_profile(exe):
        profile = versions.require_capability(exe, "batch")
        assert profile["version"] == "4.11" and profile["resource_conflict"]
        assert not profile["resource_string_conflict"] and not profile["runtime_verified"]
        with pytest.raises(ValueError, match="unavailable"):
            versions.require_capability(exe, "queue_model_identity")
        with pytest.raises(ValueError, match="axial_force"):
            versions.require_beam_axial_history(exe)
        with pytest.raises(ValueError, match="SPCFORC"):
            versions.require_spcforc_ascii_curves(exe)
        with pytest.raises(ValueError, match="label conflicts"):
            versions.require_installation(exe, version="4.13")
        with pytest.raises(ValueError, match="only the configured"):
            build_server(Settings(tmp_path, exe, profiles={"4.11": tmp_path / "other.exe"}))
        assert build_server(Settings(tmp_path, exe)).name == "LS-PrePost-4.11"
    assert versions.CAPABILITIES["4.11"] is original
    with pytest.raises(ValueError, match="excluded"):
        versions.require_installation(exe)


@pytest.mark.parametrize("changes", [
    {"file_version": None}, {"product_version": "4.10.0.1"}, {"file_version": "4.110.0.1"},
    {"file_version": "4.13.0.1", "product_version": "4.13.0.1", "fixed_file_version": "4.11.0.1"},
    {"product_name": "Python"}, {"product_name": ""},
])
def test_rejects_mismatched_or_incomplete_metadata(installation, changes):
    exe, resource = installation
    resource.update(changes)
    with pytest.raises(ValueError), batch_profile(exe):
        pytest.fail("must not start")
    assert versions.CAPABILITIES["4.11"]["policy"] == "excluded"


def test_config_generation_preserves_preferences_and_existing_files(tmp_path, installation, monkeypatch):
    monkeypatch.setattr("tools.setup_411.check_interpreters", lambda *_: None)
    exe, _ = installation
    home = tmp_path / "Python 310"
    (home / "Lib/encodings").mkdir(parents=True)
    for name in ("python.exe", "python310.dll", "Lib/encodings/__init__.py"):
        (home / name).touch()
    original = tmp_path / "original"
    source = b"\x90\xff\r\npythonhome = \r\nother = 1\r\n"
    original.write_bytes(source)
    setup(tmp_path, exe, home, original)
    setup(tmp_path, exe, home, original)
    path = tmp_path / "config.local.411.json"
    client = json.loads(path.read_text("utf8"))["mcpServers"]["lspp411"]
    toml = tomllib.loads((tmp_path / "config.local.411.toml").read_text("utf8"))
    assert toml["mcp_servers"]["lspp411"] == client
    assert Path(client["args"][-1]).name == "serve_411.py"
    assert client["env"]["LSPP_ALLOWED_ROOTS"] == ""
    assert Path(client["env"]["LSPP_CONFIG_SOURCE"]).read_bytes() == source.replace(
        b"pythonhome = ", b"pythonhome = " + home.resolve().as_posix().encode("ascii"))
    assert original.read_bytes() == source
    path.write_text("custom", encoding="utf8")
    with pytest.raises(FileExistsError):
        setup(tmp_path, exe, home, original)
    assert path.read_text("utf8") == "custom"


@pytest.mark.parametrize("source", [b"no key", b"pythonhome = a\npythonhome = b"])
def test_private_config_requires_one_existing_setting(source):
    with pytest.raises(ValueError):
        private_preferences(source, Path("Python310"))


@pytest.mark.parametrize("action,fringe,warn", [
    ("render_snapshot", 9, False), ("render_snapshot", None, False),
    ("native_postprocess_case", None, True), ("inspect_model", None, False),
])
def test_warning_persisted_in_manifest(tmp_path, action, fringe, warn):
    jobs = Jobs411(tmp_path)
    _, job = jobs.create(action, {"fringe_code": fringe})
    expected = [MISES_NOTE] if warn else []
    assert job["warnings"] == expected == jobs.get(job["job_id"])["warnings"]


def test_scope_revalidates_resource_and_path(installation, tmp_path):
    exe, resource = installation
    other = tmp_path / "lsprepost4.11.exe"
    other.touch()
    with batch_profile(exe):
        with pytest.raises(ValueError, match="executable changed"):
            versions.require_capability(other, "batch")
        resource.update(file_version="4.13.0.1", product_version="4.13.0.1", fixed_file_version="4.11.0.1")
        with pytest.raises(ValueError, match="resource changed"):
            versions.require_capability(exe, "batch")
    with pytest.raises(ValueError, match="version strings"):
        build_server(Settings(tmp_path, exe))


def test_gui_registration_and_scope(installation, tmp_path, monkeypatch):
    exe, _ = installation
    with batch_profile(exe):
        service = Service411(Settings(tmp_path, exe))
        tools = CompactTools(service)
        assert "start_gui_session" in tools.functions
        assert tools.lspp_describe_operation("render_snapshot", "gui", "a")["route"] == "session_native"
        manager = service._session_manager()
        with pytest.raises(ValueError, match="interactive"):
            manager.start(transport="queue")
        ident = "a" * 32
        directory = manager.directory(ident)
        assert directory.parent == tmp_path / "sessions411"
        directory.mkdir(parents=True)
        (directory / "native_commands.py").touch()
        monkeypatch.setattr("ls_prepost_mcp.sessions.alive", lambda _: True)
        data = dict(process={"pid": 123, "exe": str(exe)}, engine_transport="win32", directory=str(directory),
                    state="starting", session_id=ident)
        manager.save(ident, data)
        (directory / "ready.json").write_text(json.dumps(dict(pid=123, session_id=ident)))
        data["state"] = "ready"
        manager.save(ident, data)
        assert manager.read(ident)["process_alive"]
        (directory / "ready.json").write_text(json.dumps(dict(pid=456, session_id=ident)))
        with pytest.raises(ValueError, match="bootstrap"):
            manager.read(ident)
        data["process"]["exe"] = str(tmp_path / "other.exe")
        manager.save(ident, data)
        with pytest.raises(ValueError, match="owned"):
            manager.read(ident)


def test_retry_only_completed_file(tmp_path, monkeypatch):
    from ls_prepost_mcp.engine import SessionEngine

    original = Path.read_text
    submitted, reads = [], []

    def submit():
        submitted.append(1)
        (tmp_path / "complete.json").write_text(json.dumps(dict(job_id=tmp_path.name, ok=True)))

    def read(path, *args, **kwargs):
        reads.append(path.name)
        if len(reads) == 1:
            exc = PermissionError()
            exc.winerror = 32
            raise exc
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read)
    result = SessionEngine().run(SessionJob411("inspect_model", tmp_path, 2, submit, lambda: True))
    assert result.error is None and reads == ["complete.json"] * 2 and submitted == [1]


def test_mises_routes_and_no_model_override(installation, tmp_path, monkeypatch):
    service = Service411(Settings(tmp_path, installation[0]))
    monkeypatch.setattr("tools.serve_411.render_mises", lambda service, **kw: kw)
    opts = dict(state=2, fringe_code=9)
    direct = service.render_snapshot("d3plot", "d3plot", **opts)
    gui = service.gui_session_action("id", "render_snapshot", opts)
    display = service.set_gui_display("id", **opts)
    assert direct["model"] == "d3plot" and gui["session_id"] == display["session_id"] == "id"
    assert gui["state"] == display["state"] == direct["state"] == 2
    assert gui["averaging"] == direct["averaging"] == "none"
    with pytest.raises(ValueError, match="open_in_gui_session"):
        service.gui_session_action("id", "render_snapshot", dict(opts, model="other"))


def test_mises_deleted_nan_sparse_ids_and_rigid_shell():
    stress = np.zeros((1, 3, 3, 6))
    stress[0, 0, :, 0] = [10, 90, 30]
    stress[0, 1] = np.nan
    stress[0, 2, :, 3] = [1, 2, 3]
    arrays = dict(timesteps=np.array([.5]), element_shell_stress=stress,
                  element_shell_ids=np.array([101, 38, 305, 9001]), element_shell_part_indexes=np.array([0, 1, 0, 2]),
                  part_ids=np.array([7, 23, 42]), part_material_type=np.array([1, 20, 1]),
                  element_shell_is_alive=np.array([[1, 1, 0, 2]]))
    db = SimpleNamespace(arrays=arrays, header=SimpleNamespace(has_element_deletion_data=True, n_adapted_element_pairs=0))
    data, _, values = stress_rows(db, {2: 0}, 2, None, "max", None, "auto")
    assert values == pytest.approx({101: 90, 9001: 3 * np.sqrt(3)})
    assert data["validity_policy"] == "alive" and data["maximum"] == 90
    assert stress_rows(db, {2: 0}, 2, "shell", "3", [7], "alive")[2] == {101: 30}
    with pytest.raises(ValueError, match="stored integration"):
        stress_rows(db, {2: 0}, 2, "shell", "4", None, "auto")
    with pytest.raises(ValueError, match="Non-finite"):
        stress_rows(db, {2: 0}, 2, None, "1", None, "raw")


def test_mises_solid_hydrostatic_and_shear_no_mask():
    arrays = dict(timesteps=np.array([0.]), element_solid_stress=np.array([[[3, 3, 3, 0, 0, 0], [0, 0, 0, 4, 0, 0]]]),
                  element_solid_ids=np.array([111, 827]), element_solid_part_indexes=np.array([0, 0]),
                  part_ids=np.array([11]))
    db = SimpleNamespace(arrays=arrays, header=SimpleNamespace(has_element_deletion_data=False, n_adapted_element_pairs=0))
    data, _, values = stress_rows(db, {1: 0}, 1, None, "max", None, "auto")
    assert values == pytest.approx({111: 0, 827: 4 * np.sqrt(3)})
    assert data["validity_policy"] == "raw"
    with pytest.raises(ValueError, match="mask unavailable"):
        stress_rows(db, {1: 0}, 1, "solid", "1", None, "alive")
    arrays["element_shell_stress"] = arrays["element_solid_stress"]
    with pytest.raises(ValueError, match="Select one"):
        stress_rows(db, {1: 0}, 1, None, "max", None, "auto")


@pytest.mark.parametrize("info", [b"cpython 3 10 31", b"cpython 3 12 63"])
def test_rejects_wrong_python_home_before_writing(tmp_path, monkeypatch, info):
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess([], 0, stdout=info))
    with pytest.raises(ValueError, match="64-bit"):
        check_interpreters(tmp_path, tmp_path)
