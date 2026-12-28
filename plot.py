"""Generate one 6 ft wide strip on one bank of a straight, freely draining ditch."""

import numpy as np, netCDF4 as nc, h5py, shutil, xml.etree.ElementTree as E, copy, json
from pathlib import Path

ft = 0.3048
out = Path("storm")
out.mkdir(exist_ok=True)
shutil.copyfile("demos/06_arctic_hydrology/data/hillslope.exo", out / "bank.exo")
depth = np.r_[np.linspace(0, 2 * ft, 15), np.linspace(0.64, 3, 32)]
with nc.Dataset(out / "bank.exo", "r+") as f:
    x = f["coordx"][:].data
    z = f["coordz"][:].data
    for v in np.unique(x):
        ix = np.where(x == v)[0]
        z[ix] = (
            v / 20 * 6 * ft * 0.01 - depth[np.unique(-z[ix], return_inverse=True)[1]]
        )
    f["coordz"][:] = z
    f["coordx"][:] = x / 20 * 6 * ft
    f["coordy"][:] = f["coordy"][:] / 40 * 6 * ft
    assert len(z) == 21 * 2 * 47


def node(p, n):
    return p.find('.//*[@name="' + n + '"]')


def val(p, n, v):
    node(p, n).set("value", str(v))


def add(p, n):
    return E.SubElement(p, "ParameterList", name=n, type="ParameterList")


def param(p, n, t, v):
    E.SubElement(p, "Parameter", name=n, type=t, value=str(v))


for state in ["wet", "dry", "frozen", "thaw"]:
    for storm in [True, False]:
        folder = out / (state if storm else state + "_control")
        folder.mkdir(exist_ok=True)
        z = np.linspace(0, 3, 601)
        temp = np.full_like(z, 278.15)
        if state in ["frozen", "thaw"]:
            temp = np.interp(
                z,
                [0, 0.105, 0.16, 0.35, 0.52, 1.5, 3],
                [
                    275 if state == "thaw" else 271,
                    274 if state == "thaw" else 271,
                    271.65,
                    272,
                    274,
                    277,
                    278.15,
                ],
            )
        with h5py.File(folder / "initial.h5", "w") as f:
            f["z"] = z
            f["pressure"] = 101325 + 9806.65 * (z - (1.5 if state == "dry" else 0.50))
            f["temperature"] = temp
        t = np.array([0.0, 1.0, 21599.0, 21600.0, 86400.0 * 8])
        rain = np.array([0.0, 1.0, 1.0, 0.0, 0.0]) * 0.0254 / 21599 * storm
        assert abs(np.trapezoid(rain, t) - 0.0254 * storm) < 1e-10
        with h5py.File(folder / "weather.h5", "w") as f:
            f["time [s]"] = t
            f["precipitation rain [m s^-1]"] = rain
            for field, v in {
                "precipitation snow [m SWE s^-1]": 0,
                "air temperature [K]": 278.15,
                "incoming shortwave radiation [W m^-2]": 60,
                "vapor pressure air [Pa]": 820,
                "wind speed [m s^-1]": 1.5,
            }.items():
                f[field] = np.full_like(t, v)
        xml = (
            Path(
                "demos/06_arctic_hydrology/hillslope_wrm_vangenuchten-krel_sutraice.xml"
            )
            .read_text()
            .replace("../data/hillslope.exo", "../bank.exo")
            .replace("../data/real_daymet_for_hillslope.h5", "weather.h5")
            .replace("../data/freezeup_initial_for_hillslope.h5", "initial.h5")
        )
        root = E.fromstring(xml)
        for p in root.iter("Parameter"):
            v = p.get("value")
            if p.get("name") == "times start period stop":
                p.set(
                    "value",
                    (
                        "{0., 0.041666666666666664, -1.}"
                        if "1.0," in v
                        else "{0., 0.25, -1.}"
                    ),
                )
            elif p.get("name") == "latitude [degrees]":
                p.set("value", "43.097")
            elif v in [
                "0.52",
                "0.07",
                "0.88",
                "0.457",
                "1.29e-10",
                "1.82e-13",
                "263.15",
                "0.000778",
            ]:
                p.set(
                    "value",
                    {
                        "0.52": "1.34",
                        "0.07": "0.23",
                        "0.88": "0.43",
                        "0.457": "0.32",
                        "1.29e-10": "1.02e-12",
                        "1.82e-13": "1.02e-13",
                        "263.15": "278.15",
                        "0.000778": "0.00035",
                    }[v],
                )
        val(root, "end time", 3)
        val(root, "initial timestep [s]", 60)
        param(
            node(root, "required times"), "times", "Array(double)", "{1.,21599.,21600.}"
        )
        param(node(root, "required times"), "times units", "string", "s")
        region = add(add(node(root, "regions"), "trench"), "region: box")
        param(region, "low coordinate", "Array(double)", "{-0.001,-1.,-0.610}")
        param(region, "high coordinate", "Array(double)", "{0.001,1.,0.001}")
        pk = node(node(root, "PKs"), "subsurface flow")
        wall = add(
            add(node(pk, "boundary conditions"), "seepage face pressure"), "bank"
        )
        param(wall, "regions", "Array(string)", "{trench}")
        param(
            add(add(wall, "boundary pressure"), "function-constant"),
            "value",
            "double",
            "101325.",
        )
        obs = node(root, "observed quantities")
        q = copy.deepcopy(node(obs, "discharge cumulation [mol/d]"))
        q.set("name", "bank discharge [mol per interval]")
        val(q, "variable", "water_flux")
        val(q, "region", "trench")
        obs.append(q)
        for key, reg in [
            ("water_content", "domain"),
            ("surface-water_content", "surface domain"),
            ("snow-water_content", "surface domain"),
        ]:
            a = add(obs, key + " [mol]")
            for n, v in [
                ("variable", key),
                ("region", reg),
                ("functional", "extensive integral"),
                ("location name", "cell"),
            ]:
                param(a, n, "string", v)
        val(root, "write interval", 1)
        val(root, "delimiter", ",")
        val(node(root, "initial head"), "value", 0.0)
        val(node(root, "density_rock"), "value", 2650.0)
        E.indent(root)
        E.ElementTree(root).write(folder / "run.xml")
