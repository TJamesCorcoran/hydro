"""Serialize the solver-neutral hourly fields and time series into an offline viewer."""

import base64
import json
import xml.etree.ElementTree as ET
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import contourpy
import numpy as np
import shapely as sh

from front import OUT, STEP, TR

# Alternate rain-only and matched melt to preserve the original 0/1 IDs.
WEATHER = [
    {"rain": n, "snow": n if thaw else 0} for n in (1, 2, 3) for thaw in (False, True)
]
STRIDE = 8
DEPTH_SCALE = 24


def pack(a, level=2):
    return base64.b64encode(zlib.compress(a.tobytes(), level)).decode()


def numbers(name):
    return (
        np.loadtxt(OUT / (name + ".csv"), delimiter=",", skiprows=1).round(5).tolist()
    )


def frames(key, reference):
    data = np.load(OUT / (key + ".npy"), mmap_mode="r")
    if len(data) != (169 if key == "run-3-0-60" else 73):
        raise ValueError("Incomplete run " + key)
    result = []
    ref = np.load(OUT / (reference + ".npy"), mmap_mode="r")

    def encode(frame):
        # Depth in hundredths of a square-root inch would overrun a byte.
        surface, *soil = frame
        depth = np.rint(DEPTH_SCALE * np.sqrt(surface / 0.0254))
        if depth.max() > 255:
            raise ValueError("Depth exceeds display range")
        depth[surface < 0.0254 * 0.025] = 0
        blocks = [depth.astype("u1").ravel()]
        for a in soil:
            b = a.reshape(a.shape[0] // 2, 2, a.shape[1] // 2, 2).mean(axis=(1, 3))
            blocks.append(np.rint(b * 100).astype("u1").ravel())
        return np.concatenate(blocks)

    previous = None
    for i, frame in enumerate(data):
        coded = encode(frame)
        if key != reference and i < len(ref):
            coded ^= encode(ref[i])
            result.append(pack(coded))
        else:
            # Periodic full maps bound seek cost. Other frames use byte deltas.
            result.append(
                pack(
                    coded if previous is None or i % STRIDE == 0 else coded - previous,
                    5,
                )
            )
            previous = coded
    return result


def map_layers(mesh):
    marks = {
        p.findtext("{*}name"): p
        for p in ET.parse("_CODEX/current.kml").findall(".//{*}Placemark")
    }

    def pixels(name):
        coords = marks[name].findtext(".//{*}coordinates")
        xy = np.array(
            [TR.transform(*map(float, p.split(",")[:2])) for p in coords.split()]
        )
        return np.round((xy - [mesh["x"][0], mesh["y"][0]]) / [STEP, -STEP], 2).tolist()

    # Approximate roof outlines traced on the 2019 above-ground return raster.
    # These are display features only, separate from future construction.
    roofs = {
        "House": [
            [156, 200],
            [179, 197],
            [207, 197],
            [209, 215],
            [195, 216],
            [194, 211],
            [181, 212],
            [181, 217],
            [174, 217],
            [174, 214],
            [168, 215],
            [168, 222],
            [159, 223],
            [156, 200],
        ],
        "Barn": [[240, 174], [262, 172], [264, 190], [242, 193], [240, 174]],
    }
    buildings = []
    for name, ring in roofs.items():
        polygon = sh.Polygon(ring)
        if not polygon.is_valid:
            raise ValueError("Invalid building outline " + name)
        buildings.append([name, ring, list(polygon.centroid.coords[0])])
    return {
        "driveway": [pixels("driveway"), pixels("driveway 2")],
        "buildings": buildings,
    }


def isolines(terrain):
    generator = contourpy.contour_generator(z=terrain)
    lines = []
    for level in range(int(np.ceil(terrain.min() / 2)) * 2, int(terrain.max()) + 1, 2):
        for pts in generator.lines(level):
            line = sh.simplify(sh.LineString(pts), 0.25)
            if line.length > 1:
                lines.append([level, np.round(np.asarray(line.coords), 2).tolist()])
    return lines


def save_viewer(text):
    version_file = Path("VERSION")
    version = int(version_file.read_text()) + 1
    if text.count("{{VERSION}}") != 1 or version < 1:
        raise ValueError("Invalid viewer version or missing version placeholder")
    temp = OUT / "index.html.tmp"
    temp.write_text(text.replace("{{VERSION}}", str(version)))
    temp.replace(OUT / "index.html")
    version_file.write_text(f"{version}\n")
    print(f"Offline viewer v{version}", (OUT / "index.html").stat().st_size, "bytes")


def publish():
    from proposals import prepare

    data = json.loads((OUT / "paths.json").read_text())
    data["plans"] = prepare()
    mesh = np.load(OUT / "mesh.npz")
    z = mesh["z"]
    data.update(map_layers(mesh))
    data.update(
        h=len(z),
        w=z.shape[1],
        ft=STEP,
        capacity=numbers("capacity"),
        profile=mesh["ground"].round(3).tolist(),
        length=float(mesh["station"][-1]),
        x0=float(mesh["x"][0]),
        y0=float(mesh["y"][0]),
        sensitivity=numbers("sensitivity"),
        weather=WEATHER,
        stride=STRIDE,
        depthScale=DEPTH_SCALE,
        cases={},
    )
    for row in data["capacity"]:
        k = int(row[0])
        dem = np.load(OUT / f"cut{k}.npz")
        terrain = np.rint((dem["terrain"] - 700) * 100).astype("<u2")
        depth = np.rint(dem["depth"] * 120).astype("<u2")
        data["cases"][k] = {
            "dem": pack(terrain),
            "depth": pack(depth),
            "contours": isolines(dem["terrain"]),
            "runs": [],
        }

    def add(pair):
        k, t = pair
        key = f"run-{k}-{t}-60"
        budget = numbers(key)
        count = 169 if (k, t) == (3, 0) else 73
        if (
            np.shape(budget) != (count, 14)
            or not np.isfinite(budget).all()
            or min(min(r[11:]) for r in budget) < 0
            or max(abs(r[9]) for r in budget) > 0.1
        ):
            raise ValueError("Invalid budget " + key)
        gallons = z.size * (STEP * 0.3048) ** 2 * 0.0254 * 264.172052
        for hour, row in enumerate(budget):
            expected = WEATHER[t]["rain"] * gallons * min(1, hour / 6)
            melt = WEATHER[t]["snow"] * gallons * min(1, hour / 24)
            if (
                row[0] != hour
                or abs(row[1] - expected) > 0.1
                or abs(row[1] + melt - sum(row[2:7])) > 0.1
            ):
                raise ValueError(
                    f"Weather or liquid budget mismatch in {key}, hour {hour}"
                )
        # Same hourly diagnostics as the live worker, before display quantization.
        fields = np.load(OUT / f"{key}.npy", mmap_mode="r").reshape(count, 4, -1)
        raw = fields[:, 0]
        nw = raw[:, data["plans"]["nw"]].astype(float)
        ne = raw[:, data["plans"]["ne"]].astype(float)
        north = raw[:, data["plans"]["ditch"]].astype(float)
        factor = 0.6096**2 * 264.172052

        def mobile(region):
            layers = fields[:, 2:, data["plans"][region]].astype(float)
            return (
                np.maximum(layers - 0.85, 0).sum(axis=2)
                @ np.array([0.4572 * 0.41, 0.6096 * 0.32])
            ) * factor

        north_volume = (
            raw[:, data["plans"]["northPond"]].astype(float).sum(axis=1) * factor
        )
        junction = data["plans"]["lines"][3]["outlet"]
        for row, v, u, w, sw, se in zip(
            budget, ne, north, nw, mobile("nw"), mobile("ne")
        ):
            row.extend(
                [0] * 4
                + [
                    v.sum() * factor,
                    v.max() / 0.0254,
                    u.sum() * factor,
                    u.max() / 0.0254,
                    0,
                    0,
                    0,
                    0,
                    0,
                    0,
                    w.sum() * factor,
                    sw,
                    se,
                    float(raw[int(row[0]), junction]) / 0.3048,
                    0,
                    north_volume[int(row[0])],
                    0,
                ]
            )
        data["cases"][k]["runs"].append(
            {"b": budget, "frames": frames(key, f"run-0-{t}-60")}
        )

    with ThreadPoolExecutor(4) as workers:
        for t in range(len(WEATHER)):
            print("Encoding", WEATHER[t], flush=True)
            list(workers.map(add, [(k, t) for k in data["cases"]]))
    text = (
        Path("viewer.html")
        .read_text()
        .replace("/* GEOMETRY */", Path("collectors.js").read_text())
        .replace(
            "/* WORKER */",
            Path("collectors.js").read_text()
            + "\n"
            + Path("drain_worker.js").read_text(),
        )
        .replace(
            "null; // MODEL_DATA",
            json.dumps(data, separators=(",", ":"), allow_nan=False) + ";",
        )
    )
    save_viewer(text)


if __name__ == "__main__":
    publish()
