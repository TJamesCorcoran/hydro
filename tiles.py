"""Yu et al., J Hydrol 136751, equations 5–6 and Table 1. Component tests only."""

import math, re, numpy as np
from pathlib import Path


def sink(p, kr=1.0, f=1.0, k=5.70e-13, r=0.0508, dx=2.0, d=0.1, mu=0.001, n=55500.0):
    return f * 4 * math.pi * r / (dx * d * d) * k * n / mu * kr * max(0, p - 101325.0)


def dzm(dx, d, r=0.0508):
    return math.pi * r**2 / (dx * d)


assert sink(101325) == sink(100000) == 0
assert np.isclose(sink(103325), 2 * sink(102325))
assert np.isclose(sink(102325, 0.5), sink(102325, f=0.5))
assert round(dzm(2, 0.1), 4) == 0.0405
print("Eq 5 unit connectivity +1 kPa mol/m3/s", sink(102325))
for dx in [2, 1, 0.3048, 0.1524, 0.0762]:
    phi = dzm(dx, 0.1)
    print(
        "DZM width m, pore fraction, liters per meter", dx, phi, 1000 * phi * dx * 0.1
    )
    assert math.isclose(phi * dx * 0.1, math.pi * 0.0508**2)


def values(f):
    return np.array(
        [
            [float(x) for x in re.findall(r"-?\d\.\d+e[+-]\d{2}", l)]
            for l in f.read_text().splitlines()
            if l[0].isdigit()
        ]
    )


gold = Path(
    "root/home/amanzi_user/amanzi/src/physics/ats/testing/ats-regression-tests/12_engineered_water/1d_dist_tiles.regression.gold"
)
for n in ["domain_tile_sink.dat", "surface_tile_src.dat"]:
    a, b = values(gold / n), values(Path("tile/test") / n)
    assert a.shape == b.shape == (11, 2) and np.allclose(a, b, rtol=1e-6, atol=1e-12), n
    print("ATS distributed tiles", n, "max absolute difference", abs(a - b).max())
