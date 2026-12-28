"""Stress test the putative sill against alignment and channel-width assumptions."""

import csv

import numpy as np
import shapely as sh
from rasterio.features import rasterize
from rasterio.transform import from_origin

from experiment import (
    FT,
    GAL,
    OUT,
    channel,
    escape,
    excavate,
    grade,
    intake,
    m,
    orchard,
    orchard_out,
    pond,
    pool,
    rim,
    south,
    tile,
    x,
    y,
    z,
)


def test():
    bowl = np.full((5, 5), 10.0)
    bowl[1:4, 1:4] = 2
    bowl[0, 2] = 6
    assert (escape(bowl)[1:4, 1:4] == 6).all()
    bowl[0, 2] = 2
    assert np.array_equal(escape(bowl), bowl)
    # An excavated south pond and an independently routed perforated line.
    assert np.isclose(rim - z[south].min(), 2.5)
    assert z[south].min() < intake < rim
    assert np.all(tile[south] == 3) and np.all(tile[orchard] == 2)
    assert not (south & pond).any()
    assert not south.flat[orchard_out] and z.flat[orchard_out] < intake
    prev = z
    for k in (0, 2, 3, 4, 5):
        s = excavate(k)
        assert np.all(s <= prev + 1e-10) and np.all(z - s <= k + 1e-10)
        assert np.array_equal(s[~channel], z[~channel])
        assert np.all(escape(s) <= escape(prev) + 1e-9)
        prev = s
    with open(OUT / "sensitivity.csv", "w") as out:
        w = csv.writer(out)
        w.writerow(
            [
                "east_shift_ft",
                "width_ft",
                "limit_ft",
                "spill_ft",
                "capacity_gal",
                "crest_ft",
            ]
        )
        for shift in (-5, 0, 5):
            line = sh.LineString(m["vertices"] + [shift, 0])
            for width in (3, 5):
                ch = rasterize(
                    [(line.buffer(width / 2), 1)],
                    out_shape=z.shape,
                    transform=from_origin(x[0] - 1, y[0] + 1, 2, 2),
                ).astype(bool)
                # Hold the desired entrance and outlet elevations fixed across shifts.
                row, col = np.where(ch)
                loc = sh.line_locate_point(line, sh.points(x[col], y[row]))
                target = grade[0] + loc / line.length * (grade[-1] - grade[0])
                if shift == 0 and width == 3:
                    assert np.array_equal(channel, ch)
                for k in (2, 3, 4, 5):
                    tz = z.copy()
                    tz[ch] -= np.clip(z[ch] - target, 0, k)
                    level, depth = pool(tz)
                    w.writerow(
                        [
                            shift,
                            width,
                            k,
                            level,
                            depth.sum() * 4 * FT**3 * GAL,
                            loc[np.argmax(z[ch] - target)],
                        ]
                    )


if __name__ == "__main__":
    test()
