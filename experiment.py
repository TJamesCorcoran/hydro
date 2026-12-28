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
lib.run.argtypes = [ct.c_int] * 7 + [
    P,
    P,
    P,
    P,
    P,
    P,
    ct.c_int,
    ct.c_double,
    ct.c_double,
    F,
    P,
]
lib.run.restype = ct.c_int
soilK = np.load(OUT / "conduct.npy")
assert soilK.shape == (3, h, w) and (soilK > 0).all()
gate = np.full_like(z, -1.0)
gate[channel] = along
tile = rasterize(
    [(sh.LineString(p), 1) for p in paths["drains"][1:3]],
    out_shape=z.shape,
    transform=from_origin(-0.5, -0.5, 1, -1),
).astype(float)
sheep_x, sheep_y = map(round, paths["drains"][2][0])
tile[sheep_y, sheep_x] = 8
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


# Apply the measured depth relative to the lowest surrounding spill route.
# Use sloping banks (2 horizontal to 1 vertical) and a level floor.
south = sh.contains_xy(sh.Polygon(paths["south"]), cc, rr)
line = sh.LineString(paths["drains"][3])
if not south.any() or line.distance(sh.Polygon(paths["south"])) > 0.1:
    raise ValueError("Orchard line must meet the south pond")
sy, sx = np.rint(line.coords[0][::-1]).astype(int)
oy, ox = np.rint(line.coords[-1][::-1]).astype(int)
orchard_out = int(np.ravel_multi_index((oy, ox), z.shape))
intake = z[sy, sx] - 1.5
slope = (intake - (z[oy, ox] - 1.5)) / (line.length * STEP)
if slope <= 0:
    raise ValueError("Check orchard tile direction and grade")
orchard = (
    rasterize(
        [(line, 1)], out_shape=z.shape, transform=from_origin(-0.5, -0.5, 1, -1)
    ).astype(bool)
    & ~south
)
if not orchard.any() or tile[orchard].any():
    raise ValueError("Check orchard tile geometry")
tile[orchard] = 2
tile[south] = 3
trial = z.copy()
trial[south] = z.min() - 5
rim = escape(trial)[south].min()
intake = rim - 1.0  # lower lip of north-facing grate
z[south] = rim - np.minimum(2.5, ndi.distance_transform_edt(south)[south] * STEP / 2)
original = escape(z)
southDepth = (original - z)[south]
if abs(southDepth.max() - 2.5) > 1e-6:
    raise ValueError("South pond depth mismatch")
print(
    "South pond",
    south.sum() * 4,
    "sq ft",
    rim,
    "spill",
    southDepth.sum() * 4 * FT**3 * GAL,
    "gal",
    intake,
    "intake ft",
    slope,
    "tile slope",
)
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
# Same buffered footprint even with all proposals off. Reuse for mesh refinement.
routes = [
    sh.LineString(line)
    for name, line in zip(paths["names"], paths["drains"])
    if any(k in name.lower() for k in ("nw", "ne -", "north segment"))
]
if len(routes) != 3:
    raise ValueError("Missing northern drainage network")
north = next(
    line
    for name, line in zip(paths["names"], paths["drains"])
    if "north segment" in name.lower()
)
routes.append(sh.LineString([north[-1], paths["drains"][0][0]]))
network = rasterize(
    [(g, 1) for g in routes],
    out_shape=z.shape,
    transform=from_origin(-0.5, -0.5, 1, -1),
)
fine = (
    ndi.distance_transform_edt(~(ref | channel | (network > 0))) * STEP <= 48
).astype(float)
if fine[0].any() or fine[-1].any() or fine[:, [0, -1]].any():
    raise ValueError("Refinement too close to computational boundary")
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
    "south_intake_hour",
    "orchard_soil_hour",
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
            display_depth = depth.copy()
            display_depth[south] = southDepth
            np.savez(OUT / f"cut{k}.npz", terrain=terrain, depth=display_depth)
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
        end = int(np.ceil(station[-1]))
        for lo, hi in [(i, min(i + 10, end)) for i in range(0, end, 10)] + [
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
    hours = 168 if (k, weather, dt) == (3, 0, 60) else 72
    frames = np.empty((hours + 1, 4, h, w), np.float32)
    budget = np.zeros((hours + 1, len(fields)))
    terrain = excavate(k)
    status = lib.run(
        h,
        w,
        hours,
        dt,
        weather,
        outlet,
        orchard_out,
        terrain * FT,
        tile,
        gate if k else np.full_like(gate, -1),
        ref.astype(float),
        soilK,
        fine,
        15,
        intake * FT,
        slope,
        frames,
        budget,
    )
    if status:
        raise RuntimeError(f"{key} invalid water budget at hour {status}")
    budget *= GAL
    volume = (frames[:, 0, ref].astype(float) * ((FT * STEP) ** 2 * GAL)).sum(axis=1)
    south_volume = frames[:, 0, south].astype(float).sum(axis=1) * (
        (FT * STEP) ** 2 * GAL
    )
    if not (budget[:, 10].sum() > 0 and np.all(budget[:, 9:] >= 0)):
        raise RuntimeError(f"{key}: invalid orchard flow")
    np.savetxt(
        OUT / f"{key}.csv",
        np.column_stack(
            (np.arange(hours + 1), budget[:, :9], volume, budget[:, 9:], south_volume)
        ),
        delimiter=",",
        fmt="%.7f",
        header=",".join(
            ["hour"]
            + fields[:9]
            + ["inlet_footprint_gal"]
            + fields[9:]
            + ["south_pond_gal"]
        ),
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
        abs(budget[:, fields.index("balance_error")]).max(),
        flush=True,
    )
    if dt == 60:
        np.save(OUT / f"{key}.npy", frames)


if __name__ == "__main__":
    static()
    if "static" not in sys.argv:
        with ThreadPoolExecutor(6) as executor:
            list(
                executor.map(
                    run,
                    [(k, t, 60) for t in range(6) for k in (0, 2, 3, 4, 5)]
                    + [(3, 0, 30)],
                )
            )
