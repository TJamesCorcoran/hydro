"""Build a local USDA SSURGO conductivity raster. No private coordinates in Git."""

import json
import numpy as np
import requests
import shapely as sh
from rasterio.features import rasterize
from rasterio.transform import from_origin
from front import OUT, STEP, TR


def query(sql):
    r = requests.post(
        "https://sdmdataaccess.sc.egov.usda.gov/Tabular/post.rest",
        json={"query": sql, "format": "JSON"},
        timeout=60,
    )
    r.raise_for_status()
    return r.json()["Table"]


def build():
    mesh = np.load(OUT / "mesh.npz")
    x, y = mesh["x"], mesh["y"]
    box = sh.box(x.min() - 50, y.min() - 50, x.max() + 50, y.max() + 50)
    wkt = sh.transform(
        box, lambda a, b: TR.transform(a, b, direction="INVERSE"), interleaved=False
    ).wkt
    cache = OUT / "ssurgo.json"
    if not cache.exists() or json.loads(cache.read_text())["bounds"] != wkt:
        ids = query(
            f"select * from SDA_Get_Mupolygonkey_from_intersection_with_WktWgs84('{wkt}')"
        )
        keys = ",".join(str(int(r[0])) for r in ids)
        shapes = query(
            f"select mukey,mupolygongeo.STAsText() from mupolygon where mupolygonkey in ({keys})"
        )
        if len(shapes) != len(ids):
            raise ValueError("Incomplete SSURGO polygons")
        keys = ",".join(str(int(r[0])) for r in shapes)
        profiles = query(
            f"""select c.mukey,c.compname,c.comppct_r,h.hzdept_r,h.hzdepb_r,h.ksat_r
        from component c join chorizon h on c.cokey=h.cokey
        where c.mukey in ({keys}) and c.majcompflag='Yes' order by c.comppct_r desc,h.hzdept_r"""
        )
        cache.write_text(json.dumps(dict(bounds=wkt, shapes=shapes, profiles=profiles)))
    data = json.loads(cache.read_text())
    polygons = [
        (sh.transform(sh.from_wkt(wkt), TR.transform, interleaved=False), int(k))
        for k, wkt in data["shapes"]
    ]
    units = rasterize(
        polygons,
        out_shape=(len(y), len(x)),
        transform=from_origin(x[0] - STEP / 2, y[0] + STEP / 2, STEP, STEP),
    )
    conduct = np.zeros((3, *units.shape))
    for k in np.unique(units):
        rows = [r for r in data["profiles"] if int(r[0]) == k]
        if not rows:
            raise ValueError(f"No SSURGO component for {k}")
        soils = [tuple(map(float, r[3:])) for r in rows if r[1] == rows[0][1]]
        # Thickness-weighted harmonic K. Extend deepest reported horizon to 48 in.
        for j, (lo, hi) in enumerate([(0, 15.24), (15.24, 60.96), (60.96, 121.92)]):
            resistance = 0
            for top, bottom, ks in soils:
                if bottom == soils[-1][1]:
                    bottom = max(bottom, hi)
                resistance += max(0, min(bottom, hi) - max(top, lo)) / max(0.001, ks)
            conduct[j, units == k] = (hi - lo) / resistance * 1e-6
        print(k, rows[0][1], (units == k).sum(), conduct[:, units == k][:, 0])
    if not np.all(np.isfinite(conduct) & (conduct > 0)):
        raise ValueError("Invalid K")
    np.save(OUT / "conduct.npy", conduct)


if __name__ == "__main__":
    build()
