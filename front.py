"""Front parcels, historical ground and Drain 2 scenarios. Run from the hydro checkout."""

import json
import xml.etree.ElementTree as ET
from pathlib import Path

import laspy
import numpy as np
import rasterio
import shapely as sh
from pyproj import Transformer
from rasterio.features import rasterize
from rasterio.transform import from_origin
from scipy.spatial import cKDTree

OUT = Path("_CODEX/front")
STEP = 2
TR = Transformer.from_crs(4326, 6525, always_xy=True)
DRAINS = [
    "drain (South - open)",
    "drain - driveway",
    "drain sheep",
    "drain - cider orchard",
]


def build():
    OUT.mkdir(exist_ok=True)
    marks = {
        p.findtext("{*}name"): p
        for p in ET.parse("_CODEX/current.kml").findall(".//{*}Placemark")
    }

    def get(name):
        m = marks[name]
        kind = sh.Polygon if m.find(".//{*}Polygon") is not None else sh.LineString
        return kind(
            [
                TR.transform(*map(float, pt.split(",")[:2]))
                for pt in m.find(".//{*}coordinates").text.split()
            ]
        )

    farm, basin = get("farm boundary"), get("drainage basin")
    names = [DRAINS[0] if DRAINS[0] in marks else "drain 2", *DRAINS[1:]]
    names += [
        name
        for name in marks
        if (
            name.lower().startswith("drain ")
            or name.lower().startswith("willow park drain")
        )
        and name not in names
        and marks[name].find(".//{*}LineString") is not None
    ]
    lines = list(map(get, names))
    print([(name, round(g.length, 1)) for name, g in zip(names, lines)])
    d = lines[0]
    ids = ["000404000085000000", "000404000086000000"]
    parcels = {
        f["properties"]["pid"]: sh.transform(
            sh.geometry.shape(f["geometry"]), TR.transform, interleaved=False
        )
        for f in json.loads(Path("_CODEX/weare.geojson").read_text())["features"]
        if f["properties"]["pid"] in ids
    }
    a, b = (parcels[i].intersection(farm) for i in ids)
    if not (
        a.area
        and b.area
        and a.intersection(b).area < 1e-6
        and b.contains(d)
        and basin.contains(d)
    ):
        raise ValueError("Check front parcel topology and Drain 2 alignment")
    front = a.union(b)
    if not front.covers(basin):
        raise ValueError("Basin extends outside the selected parcels")
    print("Acres", front.area / 43560, "basin", basin.area / 43560)
    left, bottom, right, top = front.buffer(100).bounds
    x = np.arange(np.floor(left), right, STEP)
    y = np.arange(np.ceil(top), bottom, -STEP)
    X, Y = np.meshgrid(x, y)
    affine = from_origin(x[0] - STEP / 2, y[0] + STEP / 2, STEP, STEP)
    pts = []
    for tile in ["96002150", "96002175"]:
        f = laspy.read(f"_CODEX/runtime/{tile}.laz")
        if f.header.parse_crs().sub_crs_list[0].to_epsg() != 6525:
            raise ValueError("Unexpected CRS " + tile)
        pts.append(f.xyz[(f.classification == 2) & (f.withheld == 0)])
    pts = np.vstack(pts)
    tree = cKDTree(pts[:, :2])

    def elev(xy):
        ds, idx = tree.query(xy, 8, workers=4)
        w = 1 / np.maximum(ds, 0.03) ** 2
        return (pts[idx, 2] * w).sum(-1) / w.sum(-1), ds[..., 0]

    z, gap = elev(np.stack((X, Y), axis=-1))
    if gap.max() > 60:
        raise ValueError("Incomplete LiDAR coverage")
    print("Grid", z.shape, "range", z.min(), z.max(), "max gap", gap.max())
    station = np.linspace(0, d.length, round(d.length * 2) + 1)
    coords = sh.get_coordinates(sh.line_interpolate_point(d, station))
    ground = elev(coords)[0]
    grade = np.linspace(ground[0], ground[-1], len(station))
    print(
        "Profile",
        ground[0],
        ground[-1],
        ground.max(),
        max(ground - grade),
        station[np.argmax(ground - grade)],
    )
    channel = rasterize(
        [(d.buffer(1.5), 1)], out_shape=z.shape, transform=affine
    ).astype(bool)
    along = sh.line_locate_point(d, sh.points(X[channel], Y[channel]))

    def pixel(g):
        return np.round(
            (sh.get_coordinates(g) - [x[0], y[0]]) / [STEP, -STEP], 2
        ).tolist()

    paths = {
        "names": names,
        "basin": pixel(basin),
        "front": [pixel(p.exterior) for p in sh.get_parts(front) if p.area > 1],
        "drains": list(map(pixel, lines)),
        "pond": pixel(get("drainage pond north")),
        "south": pixel(get("drainage pond south")),
        "installed": len(DRAINS),
    }
    (OUT / "paths.json").write_text(json.dumps(paths))
    mask = sh.contains_xy(front, X, Y)
    catch = sh.contains_xy(basin, X, Y)
    if mask.shape[0] % 2 or mask.shape[1] % 2:
        raise ValueError("Viewer requires even grid dimensions")
    np.savez(
        OUT / "mesh.npz",
        z=z,
        gap=gap,
        front=mask,
        basin=catch,
        station=station,
        ground=ground,
        grade=grade,
        x=x,
        y=y,
        channel=channel,
        along=along,
        vertices=sh.get_coordinates(d),
    )
    with rasterio.open(
        OUT / "front.tif",
        "w",
        driver="GTiff",
        crs="EPSG:6525",
        transform=affine,
        width=len(x),
        height=len(y),
        count=4,
        dtype="float32",
        compress="deflate",
    ) as ds:
        for i, (label, data) in enumerate(
            zip(
                [
                    "2019 NAVD88 ftUS",
                    "Nearest return ft",
                    "Front parcels",
                    "Drawn basin",
                ],
                [z, gap, mask, catch],
            ),
            1,
        ):
            ds.write(data.astype("f4"), i)
            ds.set_band_description(i, label)


if __name__ == "__main__":
    build()
