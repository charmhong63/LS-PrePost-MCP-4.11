"""LS-PrePost 4.11 element contours from the tensors stored in one d3plot state."""

import json
from contextlib import nullcontext
from pathlib import Path

from ls_prepost_mcp.gui_fringe import field_range
from ls_prepost_mcp.gui_visibility import CODES, transitions
from ls_prepost_mcp.jobs import atomic_json, check_artifact, fingerprint, now
from ls_prepost_mcp.native import commands as nc
from ls_prepost_mcp.native_results import stage
from ls_prepost_mcp.post_backend import ids, result_ids, selected_database, write_csv
from ls_prepost_mcp.result_validity import mask_from_database, reject_adaptive_family
from ls_prepost_mcp.runner import record_batch_result, run_batch

DOMAINS = ("shell", "solid")


def stress_rows(db, mapping, state, entity_type, integration_point, part_ids, validity_policy):
    import numpy as np

    from ls_prepost_mcp.domain.results.invariants import invariants

    arrays = db.arrays
    available = [kind for kind in DOMAINS if "element_" + kind + "_stress" in arrays]
    if entity_type is None and len(available) == 1:
        entity_type = available[0]
    if entity_type not in available:
        raise ValueError(f"Select one entity_type with stored stresses. Available domains = {available}")
    key = "element_" + entity_type
    tensor = arrays[key + "_stress"][mapping[state]]
    if tensor.ndim == 2:
        tensor = tensor[:, None, :]
    if tensor.ndim != 3 or tensor.shape[2] != 6 or not tensor.shape[1]:
        raise ValueError("Expected six stress components per stored integration point")
    points = tensor.shape[1]
    if integration_point != "max":
        if integration_point not in {str(i + 1) for i in range(points)}:
            raise ValueError(f"Use max or a stored integration point number 1..{points}")
        index = int(integration_point) - 1
        tensor = tensor[:, index:index + 1, :]
    all_ids = arrays[key + "_ids"]
    stress_ids = result_ids(arrays, entity_type, len(tensor))
    parts = arrays[key + "_part_indexes"]
    if parts.shape != all_ids.shape or np.any(parts < 0) or np.any(parts >= len(arrays["part_ids"])):
        raise ValueError("Invalid part registry")
    if len(all_ids) > 1_000_000:
        raise ValueError("Native fringe buffer exceeds one million elements")
    by_id = dict(zip(map(int, all_ids), map(int, arrays["part_ids"][parts]), strict=True))
    if any(uid <= 0 or part <= 0 for uid, part in by_id.items()):
        raise ValueError("Expected positive native element and part IDs")
    chosen = set(ids(part_ids, "part_ids", 1000)) if part_ids is not None else set(by_id.values())
    if not chosen <= set(by_id.values()):
        raise ValueError("Requested part does not contain the chosen element type")
    if len(chosen) > 1000:
        raise ValueError("Select at most 1000 parts with render_gui_field")
    if validity_policy not in ("auto", "alive", "raw"):
        raise ValueError("Use auto, alive or raw validity_policy")
    mask = None
    if validity_policy == "alive" or (validity_policy == "auto" and db.header.has_element_deletion_data):
        mask = mask_from_database(db, mapping, entity_type)
    keep = [i for i, uid in enumerate(stress_ids)
            if by_id[uid] in chosen and (mask is None or mask.alive(state, uid))]
    if not keep:
        raise ValueError("No stress results remain at this state for the selected parts")
    values = {}
    batch = max(1, 65536 // tensor.shape[1])
    for start in range(0, len(keep), batch):
        indices = keep[start:start + batch]
        block = tensor[indices]
        if not np.isfinite(block).all():
            raise ValueError("Non-finite retained stress tensor")
        vm = invariants(block.reshape(-1, 6))["von_mises"].reshape(len(block), -1)
        values.update(zip(map(int, stress_ids[indices]), map(float, vm.max(axis=1)), strict=True))
    data = dict(state=state, time=float(arrays["timesteps"][mapping[state]]), entity_type=entity_type,
                field="von_mises", integration_point=integration_point, stored_points=points,
                count=len(values), total=len(by_id), minimum=min(values.values()), maximum=max(values.values()),
                part_ids=sorted(chosen), validity_policy="alive" if mask else "raw")
    return data, by_id, values


def prepare(directory, path, state, view, averaging, units, entity_type, integration_point,
            part_ids, color_range, validity_policy):
    if not isinstance(units, str) or not units.strip() or view not in nc.VIEWS:
        raise ValueError("Supply units and a valid native view")
    nc.averaging(averaging)
    fields = [f"element_{kind}_{key}" for kind in DOMAINS for key in ("stress", "is_alive")]
    db, mapping = selected_database(path, [state], fields)
    data, parts, values = stress_rows(db, mapping, state, entity_type, integration_point, part_ids, validity_policy)
    if color_range is None and data["minimum"] == data["maximum"]:
        color_range = [0.0, data["maximum"] * 1.05 or 1.0]
    bounds = field_range(values.values(), color_range)
    if data["maximum"] > 3e38:
        raise ValueError("Stress magnitude exceeds native range")
    data.update(color_range=bounds, units=units, averaging=averaging, view=view, directory=str(path.parent))
    artifact = write_csv(directory / "field.csv", ["state", "time", "entity_id", "part_id", "von_mises"],
                         ((state, data["time"], uid, parts[uid], value) for uid, value in values.items()))
    atomic_json(directory / "display.json", data)
    script = directory / "apply.py"
    script.write_text(Path(__file__).with_name("fringe_411.py").read_text("utf8")
                      + "\nrender(" + repr(str(directory)) + ")\n", encoding="utf8")
    kind = data["entity_type"]
    desired = {(kind, uid): uid in values for uid in parts}
    visibility = transitions(kind, dict.fromkeys(desired, True), desired)
    # Bound command length even with ten-digit user IDs.
    show = [("m " if i == 0 else "+m ") + ",".join(map(str, data["part_ids"][i:i + 40]))
            for i in range(0, len(data["part_ids"]), 40)]
    commands = [nc.animation("stop"), nc.state(state), *show,
                "unblank all %d" % CODES[kind], *visibility, nc.run_script(script),
                nc.averaging(averaging), nc.reverse_signs(False), nc.fringe_bounds(*bounds),
                "showlegend 1", "timestamp 1", nc.VIEWS[view], "ac", nc.print_png(directory / "snapshot.png")]
    return data, artifact, commands


def render_mises(service, *, state, model=None, session_id=None, view="isometric", averaging="none",
                 units="model units", entity_type=None, integration_point="max", part_ids=None,
                 color_range=None, validity_policy="auto", action="render_snapshot"):
    if type(state) is not int or state < 1:
        raise ValueError("Specify a one-based d3plot state")
    manager = service._session_manager() if session_id else None
    parameters = dict(state=state, view=view, averaging=averaging, units=units, entity_type=entity_type,
                      integration_point=integration_point, part_ids=part_ids, color_range=color_range,
                      validity_policy=validity_policy)
    with manager.lock(session_id) if manager else nullcontext():
        if manager:
            meta = manager.read(session_id)
            if (not meta["process_alive"] or meta["state"] != "ready" or meta.get("active_request")
                    or meta["model_kind"] != "d3plot"):
                raise ValueError("Open a d3plot in a ready 4.11 GUI session")
            path = Path(meta["staged_model"]).resolve(strict=True)
            if not path.is_relative_to(manager.directory(session_id)) or path.name != "d3plot":
                raise ValueError("Expected the owned staged result family")
            before = manager.dispatch(session_id, "inspect_model", {})
            if (before["status"] != "succeeded"
                    or Path(before["data"]["model_directory"]).resolve() != path.parent):
                raise ValueError("Active model changed. Reopen the d3plot in this session.")
        else:
            source = service.settings.input_path(model)
            reject_adaptive_family(source)
        directory, job = service.jobs.create(action, dict(parameters, fringe_code=9, session_id=session_id))
        job.update(job_directory=str(directory), started_at=now(), backend="lasso-python + lsprepost",
                   native_channel="fringe_dc_to_model", executable=fingerprint(service.settings.native_executable()))
        try:
            if manager:
                job.update(session_id=session_id, process=meta["process"])
                sources = [path, *sorted(p for p in path.parent.glob("d3plot*") if p.name[6:].isdigit())]
                job["inputs"] = [fingerprint(p) for p in sources]
            else:
                sources, job["inputs"] = stage(service.settings, source, directory, family=True)
                path = directory / "d3plot"
            data, table, commands = prepare(directory, path, **parameters)
            if data["validity_policy"] == "raw":
                job["warnings"].append("Raw stored results. No physical deletion filter applied.")
            if manager:
                current = manager.read(session_id)
                storage = current.setdefault("fringe_storage", {})
                domain = data["entity_type"]
                storage[domain] = sorted(set(storage.get(domain, [])) | {state})
                counts = before["data"]["counts"]
                if sum(counts["nodes" if k == "node" else "elements"] * len(v)
                       for k, v in storage.items()) > 1_000_000:
                    raise ValueError("Reopen the model to release retained native fringe buffers")
                current.update(managed_fringe=None, entity_visibility_last=None, selection_buffers={})
                manager.save(session_id, current)
                reply = manager.dispatch(session_id, "inspect_model", {}, native_commands=commands)
                job["request_id"] = reply["request_id"]
                if reply["status"] != "succeeded" or reply["data"]["current_state"] != state:
                    raise ValueError(f"Native display failed or state changed: {reply.get('error')}")
            else:
                cfile = directory / "commands.cfile"
                nc.write_cfile(cfile, [nc.open_model(path, "d3plot", True, "native"), *commands, "exit"])
                execution = run_batch(service.settings.native_executable(), cfile, directory,
                                      timeout=service.settings.timeout, graphics=True, operation=action)
                record_batch_result(execution, job, directory)
            receipt = json.loads((directory / "display-result.json").read_text("utf8"))
            if receipt.get("error"):
                raise ValueError(receipt["error"])
            if (receipt["state"] != state or receipt["count"] != data["count"]
                    or receipt["pid"] != job["process"]["pid"]):
                raise ValueError("Display receipt mismatch")
            if [fingerprint(p) for p in sources] != job["inputs"]:
                raise ValueError("Result family changed while rendering")
            data["native_receipt"] = receipt
            job.update(status="succeeded", data=data, artifacts=[check_artifact(directory / "snapshot.png", "png"), table])
        except Exception as exc:
            job.update(status="failed", error=dict(type=type(exc).__name__, message=str(exc)))
        job.update(finished_at=now(), logs=[str(p) for p in directory.glob("*.log")])
        atomic_json(directory / "job.json", job)
        return job
