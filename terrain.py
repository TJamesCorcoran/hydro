import laspy, numpy as np, shapely as sh, xml.etree.ElementTree as et
from pyproj import Transformer
from scipy.spatial import cKDTree
import rasterio
from rasterio.transform import from_origin

tr = Transformer.from_crs(4326, 6525, always_xy=True)


def geom(n):
    p = next(
        p
        for p in et.parse("farm.kml").findall(".//{*}Placemark")
        if p.findtext("{*}name") == n
        or (n == "drain 2" and p.findtext("{*}name") == "drain (South - open)")
    )
    return (sh.LineString if n.startswith("drain ") else sh.Polygon)(
        [
            tr.transform(*map(float, x.split(",")[:2]))
            for x in p.find(".//{*}coordinates").text.split()
        ]
    )


farm, b, d = map(geom, ["farm boundary", "drainage basin", "drain 2"])
assert farm.is_valid and b.is_valid and b.contains(d)
ground = []
for n in ["96002150", "96002175"]:
    f = laspy.read(n + ".laz")
    assert f.header.parse_crs().sub_crs_list[0].to_epsg() == 6525
    g = (f.classification == 2) & (f.withheld == 0)
    print(n, len(f.points), g.sum())
    ground.append(f.xyz[g])
    del f
p = np.vstack(ground)
tree = cKDTree(p[:, :2])


def elev(xy):
    dist, idx = tree.query(xy, 8)
    w = 1 / np.maximum(0.03, dist) ** 2
    return (p[idx, 2] * w).sum(1) / w.sum(1), dist[:, 0]


for label, poly in [("farm", farm), ("basin", b)]:
    inside = sh.contains_xy(poly, *p[:, :2].T)
    print(
        label,
        poly.area / 43560,
        inside.sum(),
        inside.sum() / poly.area * 10.7639,
        np.percentile(p[inside, 2], [0, 50, 100]),
    )
xmin, ymin, xmax, ymax = farm.bounds
x = np.arange(np.floor(xmin) - 30, np.ceil(xmax) + 30, 6)
y = np.arange(np.ceil(ymax) + 30, np.floor(ymin) - 30, -6)
xy = np.column_stack([v.ravel() for v in np.meshgrid(x, y)])
z, gap = elev(xy)
print(
    "6ft center nearest ground offset ft",
    np.percentile(gap[sh.contains_xy(b, *xy.T)], [50, 95, 100]),
)
with rasterio.open(
    "terrain6ft.tif",
    "w",
    driver="GTiff",
    width=len(x),
    height=len(y),
    count=2,
    dtype="float32",
    crs="EPSG:6525",
    transform=from_origin(x[0] - 3, y[0] + 3, 6, 6),
) as dst:
    for j, (u, name) in enumerate(
        [(z, "2019 NAVD88 ftUS IDW8"), (gap, "nearest ground return ftUS")], 1
    ):
        dst.write(u.reshape(len(y), len(x)).astype("float32"), j)
        dst.set_band_description(j, name)
t = np.linspace(0, d.length, 61)
a = np.array([d.interpolate(i).coords[0] for i in t])
v = np.gradient(a, axis=0)
normal = v[:, ::-1] * [-1, 1] / np.linalg.norm(v, axis=1)[:, None]
low, mid, high = [elev(a + k * normal)[0] for k in (-5, 0, 5)]
np.savetxt(
    "profile.csv",
    np.column_stack([t, a, low, mid, high]),
    delimiter=",",
    header="distance_ft,easting_ft,northing_ft,right5_ft,center_ft,left5_ft",
    comments="",
    fmt="%.3f",
)
print("elevations", mid[::10], "drops", [u[0] - u[-1] for u in [low, mid, high]])
