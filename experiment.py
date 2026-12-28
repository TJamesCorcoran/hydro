"""Static depression analysis and storm driver. Binary arrays use SI in route.cpp."""

import csv
import ctypes as ct
import json
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import shapely as sh
from pyproj.enums import TransformDirection
from rasterio.features import rasterize, shapes
from rasterio.transform import from_origin
from scipy import ndimage as ndi

from front import OUT, STEP, TR

FT = 0.3048
GAL = 264.172052
m = np.load(OUT / "mesh.npz")
z, x, y, station, ground, grade, channel, along, basin, front = (
    m[k]
    for k in [
        "z",
        "x",
        "y",
        "station",
        "ground",
        "grade",
        "channel",
        "along",
        "basin",
        "front",
    ]
)
paths = json.loads((OUT / "paths.json").read_text())
h, w = z.shape
P = np.ctypeslib.ndpointer(dtype=np.float64, flags="C_CONTIGUOUS")
F = np.ctypeslib.ndpointer(dtype=np.float32, flags="C_CONTIGUOUS")
lib = ct.CDLL(str((OUT / "route.so").resolve()))
lib.spill.argtypes = [ct.c_int, ct.c_int, P, P]
lib.spill.restype = None
lib.run.argtypes = [ct.c_int] * 6 + [P, P, P, P, ct.c_double, F, P]
lib.run.restype = ct.c_int
gate = np.full_like(z, -1.0)
gate[channel] = along
tile = rasterize(
    [(sh.LineString(p), 1) for p in paths["drains"][1:3]],
    out_shape=z.shape,
    transform=from_origin(-0.5, -0.5, 1, -1),
).astype(float)
rr, cc = np.indices(z.shape)
pond = sh.contains_xy(sh.Polygon(paths["pond"]), cc, rr)
outlet = int(np.argmin(np.where(pond, z, np.inf)))
if not pond.any() or not tile.any():
    raise ValueError("Missing tile or pond geometry")


def escape(terrain):
    filled = np.empty_like(terrain)
    lib.spill(*terrain.shape, terrain, filled)
    return filled


def excavate(cap, extra=None):
    terrain = z.copy()
    limit = np.full_like(along, float(cap))
    if extra is not None:
        lo, hi = extra
        limit[(along >= lo) & (along < hi)] = 5
    terrain[channel] -= np.clip(z[channel] - np.interp(along, station, grade), 0, limit)
    return terrain


original = escape(z)
# Anchor every comparison to the same low cell in the inlet depression.
cx, cy = paths["drains"][0][0]
seed = np.unravel_index(
    np.argmin(np.where((cc - cx) ** 2 + (rr - cy) ** 2 < 25**2, z, np.inf)), z.shape
)


def pool(terrain):
    f = escape(terrain)
    labels, _n = ndi.label(f > terrain + 1e-8)
    inside = (labels == labels[seed]) & (labels > 0)
    depth = np.where(inside, f - terrain, 0)
    return f[seed], depth


ref = pool(z)[1] > 0
if ref.sum() < 30:
    raise ValueError("Inlet pool not found")
fields = [
    "rain",
    "surface",
    "soil_delta",
    "evaporation",
    "boundary",
    "deep",
    "drain2_hour",
    "tiles_hour",
    "balance_error",
]


def static():
    print(
        "Inlet reference", seed, z[seed], "pond depression", (original - z)[pond].max()
    )
    boundaries = []
    with open(OUT / "capacity.csv", "w") as out:
        writer = csv.writer(out)
        writer.writerow(
            [
                "limit_ft",
                "spill_ft",
                "area_ft2",
                "max_depth_ft",
                "capacity_gal",
                "cut_yd3",
                "max_cut_ft",
            ]
        )
        for k in [0, 2, 3, 4, 5]:
            terrain = excavate(k)
            level, depth = pool(terrain)
            row = [
                k,
                level,
                np.count_nonzero(depth) * 4,
                depth.max(),
                depth.sum() * 4 * FT**3 * GAL,
                (z - terrain).sum() * 4 / 27,
                (z - terrain).max(),
            ]
            writer.writerow(row)
            print("Storage", np.round(row, 3))
            np.savez(OUT / f"cut{k}.npz", terrain=terrain, depth=depth)
            # These are overlapping alternative water surfaces, never property parcels.
            for geom, val in shapes(
                (depth > 0).astype("u1"),
                mask=depth > 0,
                transform=from_origin(x[0] - 1, y[0] + 1, 2, 2),
            ):
                if val != 1:
                    raise ValueError("Invalid pond mask")
                poly = sh.make_valid(sh.geometry.shape(geom))
                geo = sh.transform(
                    poly,
                    lambda a, b: TR.transform(
                        a, b, direction=TransformDirection.INVERSE
                    ),
                    interleaved=False,
                )
                boundaries.append(
                    {
                        "type": "Feature",
                        "geometry": sh.geometry.mapping(geo),
                        "properties": {
                            "limit_ft": k,
                            "spill_ft": float(level),
                            "gallons": float(row[4]),
                        },
                    }
                )
    (OUT / "pool_limits.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": boundaries})
    )
    # Restore target grade in one reach at a time and then progressively expand.
    with open(OUT / "target.csv", "w") as out:
        writer = csv.writer(out)
        writer.writerow(["from_ft", "to_ft", "spill_ft", "capacity_gal", "extra_yd3"])
        base = excavate(3)
        for lo, hi in [(i, i + 10) for i in range(0, 260, 10)] + [
            (260, 265),
            (140, 180),
            (120, 180),
            (100, 180),
            (90, 200),
        ]:
            terrain = excavate(3, (lo, hi))
            level, depth = pool(terrain)
            writer.writerow(
                [
                    lo,
                    hi,
                    level,
                    depth.sum() * 4 * FT**3 * GAL,
                    (base - terrain).sum() * 4 / 27,
                ]
            )


def run(case):
    k, weather, dt = case
    key = f"run-{k}-{weather}-{dt}"
    frames = np.empty((73, 4, h, w), np.float32)
    budget = np.zeros((73, len(fields)))
    terrain = excavate(k)
    # Minimum connected spill to the end of Drain 2. Close all other edges.
    tx, ty = paths["drains"][0][-1]
    receiver = ((rr - ty) ** 2 + (cc - tx) ** 2 <= 25) & (terrain < 806.2)
    corridor = channel | ref | receiver
    # Find first accessible level by binary search over corridor elevations.
    levels = np.unique(terrain[corridor])
    lo, hi = 0, len(levels) - 1

    def reached(i):
        lab, _ = ndi.label(corridor & (terrain <= levels[i]))
        return lab[seed] and np.any(lab[receiver] == lab[seed])

    if not reached(hi):
        raise ValueError("Channel is disconnected")
    while lo < hi:
        mid = (lo + hi) // 2
        if reached(mid):
            hi = mid
        else:
            lo = mid + 1
    sill = levels[lo] if k else np.inf
    print("Outlet sill", k, sill, flush=True)
    pools = ref.astype(float) - receiver.astype(float)
    status = lib.run(
        h,
        w,
        72,
        dt,
        weather,
        outlet,
        terrain * FT,
        tile,
        gate if k else np.full_like(gate, -1),
        pools,
        sill * FT,
        frames,
        budget,
    )
    if status:
        raise RuntimeError(f"{key} invalid water budget at hour {status}")
    budget *= GAL
    volume = (frames[:, 0, ref].astype(float) * ((FT * STEP) ** 2 * GAL)).sum(axis=1)
    np.savetxt(
        OUT / f"{key}.csv",
        np.column_stack((np.arange(73), budget, volume)),
        delimiter=",",
        fmt="%.7f",
        header=",".join(["hour"] + fields + ["inlet_footprint_gal"]),
        comments="",
    )
    print(
        key,
        "peak/end",
        volume.max(),
        volume[-1],
        "gate",
        budget[:, 6].sum(),
        "residual",
        abs(budget[:, -1]).max(),
        flush=True,
    )
    if dt == 60:
        np.save(OUT / f"{key}.npy", frames)


if __name__ == "__main__":
    static()
    if "static" not in sys.argv:
        with ThreadPoolExecutor(5) as executor:
            list(
                executor.map(
                    run,
                    [(k, t, 60) for t in range(6) for k in (0, 2, 3, 4, 5)]
                    + [(3, 0, 30)],
                )
            )
