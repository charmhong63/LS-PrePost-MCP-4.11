"""Executed inside LS-PrePost's embedded interpreter. Standard library only."""

import csv
import json
import math
import os


def apply_field(root):
    import DataCenter as dc
    import LsPrePost as lp

    with open(os.path.join(root, "display.json"), encoding="utf8") as stream:
        request = json.load(stream)
    state = request["state"]
    directory = str(dc.get_data("model_directory"))
    if not os.path.samefile(directory, request["directory"]):
        raise RuntimeError("Different active d3plot directory")
    if int(dc.get_data("current_state")) != state:
        raise RuntimeError("Incorrect active result state")
    time = float(list(dc.get_data("state_times"))[state - 1])
    if not math.isclose(time, request["time"], rel_tol=2e-7):
        raise RuntimeError("Native state time differs from d3plot")
    domain = dc.Type.SHELL if request["entity_type"] == "shell" else dc.Type.SOLID
    shown = {int(pid) for pid in dc.get_data("validpart_ids") if lp.check_if_part_is_active_u(int(pid))}
    if shown != set(request["part_ids"]):
        raise RuntimeError("Displayed parts differ from the requested part set")
    native_ids = [int(i) for i in dc.get_data("element_ids", type=domain)]
    with open(os.path.join(root, "field.csv"), newline="", encoding="utf8") as stream:
        values = {int(row["entity_id"]): float(row["von_mises"]) for row in csv.DictReader(stream)}
    if (len(values) != request["count"] or len(native_ids) != request["total"]
            or len(set(native_ids)) != len(native_ids) or not values.keys() <= set(native_ids)):
        raise RuntimeError("Native element IDs do not match the saved results")
    visible = {i for i in native_ids if lp.check_if_element_is_active_u(i, domain)}
    if visible != values.keys():
        raise RuntimeError("Visible and requested element IDs differ by %d" % len(visible ^ values.keys()))
    ordered = [values.get(i, 0.0) for i in native_ids]
    lp.fringe_dc_to_model(domain, 0, len(ordered), ordered, state, "Von Mises stress")
    return dict(state=state, time=time, count=len(values), pid=os.getpid(), directory=directory)


def render(root):
    try:
        receipt = apply_field(root)
    except Exception as exc:
        receipt = dict(error=str(exc))
    with open(os.path.join(root, "display-result.json"), "w", encoding="utf8") as stream:
        json.dump(receipt, stream, allow_nan=False)
