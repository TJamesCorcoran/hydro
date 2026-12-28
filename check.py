from pathlib import Path
import numpy as np, h5py, csv


def load(p):
    with open(p) as f:
        header = next(l for l in f if l.startswith('"'))
        a = np.loadtxt(f, delimiter=",")
    assert np.isfinite(a).all(), p
    return a


snow = load(next(Path("demos").glob("06*/*/observation_column_all.dat")))
assert (
    snow[-1, 0] == 365
    and snow[:, 3].max() > 0
    and snow[:, 10].max() > 0
    and snow[:, 11].min() < 273 < snow[:, 11].max()
)
print(
    "Snow demo days, snow melt peak, surface K range",
    snow[-1, 0],
    snow[:, 10].max(),
    snow[:, 11].min(),
    snow[:, 11].max(),
)
inf = load(next(Path("demos").glob("04*/*/surface_outlet_flux.dat")))
assert inf[-1, 0] >= 16980 and inf[:, 1].max() > 0
print("Infiltration demo", inf.shape)
gal = 264.172052
rain = 720 * 0.3048**2 * 0.0254 * gal


def results(n):
    p = Path("storm") / n
    assert "Beginning finalize stage" in (p / "solver.log").read_text(), n
    a = load(p / "observation.dat")
    assert a.shape == (73, 9) and np.allclose(a[:, 0] * 24, np.arange(73)), n
    with h5py.File(p / "ats_vis_data.h5") as f:
        ice = f["saturation_ice"]["0"][:].max()
        assert (ice > 0.2) == n.startswith(("thaw", "frozen")), n
    runoff, bank = a[:, [2, 5]].T * gal / 55500
    storage = (a[:, 6:].sum(1) - a[0, 6:].sum()) * gal / 55500
    evap = a[:, 1] * gal
    target = 0 if "control" in n else rain
    err = (runoff + bank + evap).sum() + storage[-1] - target
    print(n, "residual US gal", round(err, 4))
    assert abs(err) < rain * 0.001, n
    return np.array([runoff, bank, evap, storage]).T


states = ["dry", "wet", "frozen", "thaw"]
with open("hourly.csv", "w") as file, open("summary.csv", "w") as summaries:
    w = csv.writer(file)
    s = csv.writer(summaries)
    w.writerow(
        [
            "state",
            "end_hour",
            "surface_gal",
            "bank_gal",
            "net_evap_gal",
            "storage_change_gal",
            "control_surface_gal",
            "control_bank_gal",
            "control_net_evap_gal",
            "control_storage_change_gal",
        ]
    )
    s.writerow(
        [
            "state",
            "rain_gal",
            "extra_surface_gal",
            "extra_bank_gal",
            "extra_net_evap_gal",
            "extra_storage_gal",
            "residual_gal",
            "peak_bank_hour_end",
            "extra_bank_after_rain_gal",
        ]
    )
    for n in states:
        a = results(n)
        b = results(n + "_control")
        v = a - b
        for i, (x, y) in enumerate(zip(a, b)):
            w.writerow([n, i, *x, *y])
        q = [*v[:, :3].sum(0), v[-1, 3]]
        row = [
            rain,
            *q,
            rain - sum(q),
            np.argmax(v[:, 1]) if v[:, 1].max() > 1e-6 else "",
            sum(v[7:, 1]),
        ]
        s.writerow([n, *row])
        print(n, row)
