"""Write a synthetic perforated plate for checking 4.11 solid contours. No solver run."""

import argparse
from pathlib import Path

import numpy as np
from lasso.dyna import D3plot


def create_plate(destination):
    # The d3plot writer may remove existing result families. Only use a fresh folder.
    destination = Path(destination).resolve()
    destination.mkdir(parents=True, exist_ok=False)
    radial, sectors, layers = 26, 180, 2
    angle = np.arange(sectors) * (2 * np.pi / sectors)
    dx, dy = np.cos(angle), np.sin(angle)
    wall = np.minimum(45 / np.maximum(abs(dx), 1e-10), 30 / np.maximum(abs(dy), 1e-10))
    radius = 10 + (wall - 10) * np.linspace(0, 1, radial + 1)[:, None] ** 1.25
    face = np.column_stack([(radius * dx).ravel(), (radius * dy).ravel()])
    nodes = np.vstack([np.column_stack([face, np.full(len(face), z)]) for z in np.linspace(-4, 4, layers+1)])
    cells = []
    for k in range(layers):
        for i in range(radial):
            for j in range(sectors):
                start = k * len(face) + i * sectors
                a, b = start + j, start + (j + 1) % sectors
                bottom = [a, a + sectors, b + sectors, b]
                cells.append(bottom + [p + len(face) for p in bottom])
    cells = np.array(cells, dtype=np.int32)
    x, y, z = nodes[cells].mean(axis=1).T
    # Prescribed uniaxial values for a visual and numeric test only.
    r = np.hypot(x, y)
    field = 85 + np.exp(-(r - 10) / 11) * (300 * (y / r)**2 - 65) + 1.5 * z
    stress = np.zeros((3, len(cells), 1, 6), dtype=np.float32)
    stress[:, :, 0, 0] = np.array([0.25, 0.5, 1])[:, None] * field
    db = D3plot()
    db.arrays.update(node_coordinates=nodes.astype(np.float32), node_ids=np.arange(1, len(nodes)+1, dtype=np.int32),
                     part_ids=np.array([11], dtype=np.int32), element_solid_node_indexes=cells,
                     element_solid_ids=np.arange(101, len(cells)+101, dtype=np.int32),
                     element_solid_part_indexes=np.zeros(len(cells), dtype=np.int32),
                     timesteps=np.array([0., .5, 1.], dtype=np.float32),
                     node_displacement=np.tile(nodes.astype(np.float32), (3, 1, 1)),
                     element_solid_stress=stress)
    path = destination / "d3plot"
    db.write_d3plot(str(path))
    reopened = D3plot(str(path))
    for name, value in db.arrays.items():
        np.testing.assert_array_equal(reopened.arrays[name], value, err_msg=name)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="A new directory inside your configured workspace")
    print(create_plate(parser.parse_args().destination))
