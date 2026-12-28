"""Serialize the solver-neutral hourly fields and time series into an offline viewer."""

import base64
import json
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from front import OUT, STEP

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
    if len(data) != 73:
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
        if key != reference:
            coded ^= encode(ref[i])
            result.append(pack(coded))
        else:
            # Periodic full maps bound seek cost. Other frames use byte deltas.
            result.append(pack(coded if i % STRIDE == 0 else coded - previous, 5))
            previous = coded
    return result


def publish():
    data = json.loads((OUT / "paths.json").read_text())
    mesh = np.load(OUT / "mesh.npz")
    z = mesh["z"]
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
        data["cases"][k] = {"dem": pack(terrain), "depth": pack(depth), "runs": []}

    def add(pair):
        k, t = pair
        key = f"run-{k}-{t}-60"
        budget = numbers(key)
        if (
            np.shape(budget) != (73, 14)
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
        .replace(
            "null; // MODEL_DATA",
            json.dumps(data, separators=(",", ":"), allow_nan=False) + ";",
        )
    )
    (OUT / "index.html").write_text(text)
    print("Offline viewer", len(text), "bytes")


if __name__ == "__main__":
    publish()
