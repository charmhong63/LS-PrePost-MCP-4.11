"""Use real synthetic d3plot families. No Windows desktop or solver required."""

import csv
import json

import numpy as np
import pytest
from lasso.dyna import D3plot

from tools.demo_411 import create_plate
from tools.stress_411 import prepare
from tools.synthetic_shell_result import create_fixture


def field(tmp_path, source, state, point="max"):
    job = tmp_path / f"state-{state}-{point}"
    job.mkdir()
    data, csv_artifact, commands = prepare(
        job, source, state, "isometric", "none", "model units", None, point, None, None, "auto"
    )
    assert json.loads((job / "display.json").read_text("utf8")) == data
    assert csv_artifact["validated"] and csv_artifact["row_count"] == data["count"]
    assert "fringe 9" not in commands
    assert any("apply.py" in command for command in commands)
    compile((job / "apply.py").read_text("utf8"), "apply.py", "exec")
    with (job / "field.csv").open(encoding="utf8", newline="") as stream:
        return data, {int(r["entity_id"]): float(r["von_mises"]) for r in csv.DictReader(stream)}


def test_shell_deletion_and_point_selection(tmp_path):
    source, _ = create_fixture(tmp_path / "shell")
    assert field(tmp_path, source, 3)[1] == {9001: 90}
    assert field(tmp_path, source, 1)[1] == {101: 30, 305: 3000, 9001: 90}
    data, values = field(tmp_path, source, 2, "2")
    assert data["validity_policy"] == "alive" and values == {101: 20, 9001: 60}


def test_all_plate_elements_match_uniaxial_oracle(tmp_path):
    source = create_plate(tmp_path / "plate")
    with pytest.raises(FileExistsError):
        create_plate(source.parent)
    data, results = field(tmp_path, source, 3)
    raw = D3plot(str(source)).arrays
    assert data["validity_policy"] == "raw" and len(results) == 9360
    assert data["minimum"] == pytest.approx(18.818283)
    assert data["maximum"] == pytest.approx(319.3302)
    assert np.count_nonzero(raw["element_solid_stress"][2, :, 0, 1:]) == 0
    np.testing.assert_allclose(
        [results[int(uid)] for uid in raw["element_solid_ids"]],
        abs(raw["element_solid_stress"][2, :, 0, 0]), rtol=1e-12,
    )
