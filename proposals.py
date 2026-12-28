"""Pack site-specific inputs for the on-demand browser solver."""

import base64
import zlib

import numpy as np
import shapely as sh
from rasterio.features import rasterize
from rasterio.transform import from_origin
from scipy.ndimage import map_coordinates

import experiment as e


def prepare():
    paths = e.paths
    specs = [
        ("SE drain", "far south", 3),
        ("West drain", "west", 3),
        ("NW drain", "nw", 2),
        ("NE drain", "ne -", 2),
        ("North drain", "north segment", 3),
    ]
    lines = []
    for label, key, depth in specs:
        matches = [
            i
            for i, name in enumerate(paths["names"])
            if i >= paths["installed"]
            and key in name.lower().replace("tractor pond tile", "far south")
        ]
        if len(matches) != 1:
            raise ValueError(f"Check mapped proposal {label}: {matches}")
        lines.append(dict(label=label, index=matches[0], depth=depth))

    def points(line):
        return paths["drains"][line["index"]]

    def cells(line, width=0):
        geom = sh.LineString(line)
        if width:
            geom = geom.buffer(width / (2 * e.STEP))
        mask = rasterize(
            [(geom, 1)], out_shape=e.z.shape, transform=from_origin(-0.5, -0.5, 1, -1)
        )
        ids = np.flatnonzero(mask)
        if not ids.size or e.tile.flat[ids].any():
            raise ValueError("Empty proposal or overlap with existing tile")
        return ids.tolist()

    (willow_index,) = [
        i
        for i, name in enumerate(paths["names"])
        if name.lower().startswith("willow park drain")
    ]
    willow_route = paths["drains"][willow_index]
    willow = sh.LineString(willow_route)
    willow_cells = cells(willow_route)
    willow_cells.sort(key=lambda i: willow.project(sh.Point(i % e.w, i // e.w)))
    if not e.pond.flat[willow_cells[0]] or e.pond.flat[willow_cells[-1]]:
        raise ValueError("Check Willow Park pond inlet and outlet")
    north = points(lines[-1])
    connector = [north[-1], paths["drains"][0][0]]
    ditch, link = cells(north, 3), cells(connector, 3)
    for j, line in enumerate(lines[:-1]):
        route = points(line).copy()
        if j >= 2:
            gap = sh.Point(route[-1]).distance(sh.Point(north[0])) * e.STEP
            if gap > 5:
                raise ValueError(f"Check {line['label']} connection, gap {gap} ft")
            if gap:
                route.append(north[0])
        height = map_coordinates(e.z, np.array(route).T[::-1], order=1)
        length = sh.LineString(route).length * e.STEP
        fall = float(height[0] - height[-1])
        slope = max(0.0025, fall / length)
        x, y = map(round, route[-1])
        line.update(
            route=route,
            length=length,
            start=float(height[0]),
            end=float(height[-1]),
            cells=cells(route),
            outlet=y * e.w + x,
            slope=slope,
            extra=slope * length - fall,
        )

    def ids(mask):
        return np.flatnonzero(mask).tolist()

    def packed(data):
        return base64.b64encode(zlib.compress(data)).decode()

    tx, ty = paths["drains"][0][-1]
    receiver = ((e.rr - ty) ** 2 + (e.cc - tx) ** 2 <= 25) & (e.z < 806.2)
    # Fixed NE depression mask, independent of experimental ditch cuts.
    from scipy.ndimage import label

    terrain = e.excavate(3)
    depressions, _ = label(e.escape(terrain) > terrain + 1e-8)
    nx, ny = map(round, points(lines[3])[0])
    key = depressions[ny, nx]
    if not key:
        raise ValueError("NE inlet outside a depression")
    ne = ids(depressions == key)
    if len(ne) < 10:
        raise ValueError("Check NE inlet and depression footprint")
    # NW starts outside a depression. Track the largest one crossed by the pipe.
    crossed = np.unique(depressions.ravel()[lines[2]["cells"]])
    sizes = np.bincount(depressions.ravel())
    nw_key = max((i for i in crossed if i), key=lambda i: sizes[i], default=0)
    if not nw_key or sizes[nw_key] < 10 or nw_key == key:
        raise ValueError("Check NW depression footprint against NE and the NW line")
    # Sample the mapped path at roughly one point per grid cell.
    from scipy.spatial import cKDTree

    profile = []
    distance = 0
    breaks = []
    for path, footprint in [
        (north, ditch),
        (connector, link),
        (paths["drains"][0], ids(e.channel)),
    ]:
        segment = sh.LineString(path)
        tree = cKDTree(np.column_stack(np.unravel_index(footprint, e.z.shape))[:, ::-1])
        stations = np.linspace(0, segment.length, round(segment.length) + 1)
        xy = sh.get_coordinates(sh.line_interpolate_point(segment, stations))
        error, nearby = tree.query(xy)
        if error.max() > 1.6:
            raise ValueError("Profile misses channel")
        for station, j in zip(stations, nearby):
            i = footprint[j]
            if profile and profile[-1][1] == i:
                continue
            profile.append(
                [round(distance + station * e.STEP, 2), i, round(e.z.flat[i], 3)]
            )
        distance += segment.length * e.STEP
        breaks.append(round(distance, 2))
    if profile[0][1] != lines[3]["outlet"] or lines[2]["outlet"] != lines[3]["outlet"]:
        raise ValueError("Check NW/NE junction")
    info = dict(
        willow=dict(
            index=willow_index,
            cells=willow_cells,
            stations=[
                willow.project(sh.Point(i % e.w, i // e.w)) * e.STEP
                for i in willow_cells
            ],
            label="Willow Park drain",
            depth=4,
        ),
        northPond=ids(e.pond),
        reach=profile,
        breaks=breaks,
        fine=ids(e.fine),
        nw=ids(depressions == nw_key),
        ne=ne,
        soil=packed(e.soilK.tobytes()),
        sheep=ids(e.tile == 8)[0],
        lines=lines,
        connector=connector,
        ditch=ditch,
        link=link,
        terrain=packed(e.z.tobytes()),
        wasm=packed((e.OUT / "route.wasm").read_bytes()),
        gates=ids(e.channel),
        stations=e.along.tolist(),
        tiles=[ids(e.tile == i) for i in (1, 2, 3)],
        outlet=e.outlet,
        orchard=e.orchard_out,
        intake=float(e.intake),
        slope=float(e.slope),
        lake=ids(e.ref),
        tail=ids(receiver),
        beds={},
        pools={},
    )
    for k in [0, 2, 3, 4, 5]:
        z = e.excavate(k)
        info["beds"][k] = z[e.channel].tolist()
        for ft in [0, 2, 3, 4]:
            for inches in [0, 8, 10, 12]:
                if not (ft or inches):
                    continue
                bed = z.copy()
                bed.flat[ditch] = e.z.flat[ditch] - ft
                bed.flat[link] = np.minimum(
                    bed.flat[link], e.z.flat[link] - inches / 12
                )
                level, depth = e.pool(bed)
                # Keep the same historical pool footprint for storm comparisons.
                indices = ids(depth > 0)
                info["pools"][f"{k}-{ft}-{inches}"] = [
                    float(level),
                    len(indices) * 4,
                    float(depth.max()),
                    float(depth.sum() * 4 * e.FT**3 * e.GAL),
                    indices,
                    np.rint(depth.flat[indices] * 120).astype(int).tolist(),
                ]
    return info
