import sys
import matplotlib.pyplot as p, numpy as np, csv
from matplotlib.backends.backend_pdf import PdfPages

p.rcParams.update(
    {
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.spines.left": False,
        "axes.edgecolor": "#b2bebe",
        "text.color": "#123941",
        "axes.labelcolor": "#123941",
        "xtick.color": "#36545b",
        "ytick.color": "#36545b",
        "font.size": 11,
    }
)


def page(tag, title, sub):
    f = p.figure(figsize=(11, 8.5))
    f.text(0.08, 0.938, tag, color="#137468", weight="bold")
    f.text(0.08, 0.88, title, fontsize=22, weight="bold")
    f.text(0.08, 0.83, sub, fontsize=12)
    return f


def panel(f, y, title):
    a = f.add_axes([0.09, y, 0.85, 0.23])
    a.set_title(title, loc="left", weight="bold", pad=11)
    a.grid(axis="y", color="#dae3e5")
    return a


with PdfPages("results.pdf") as pdf:
    f = page(
        "LIBERTY FARM    /    ATS PILOT                                         01     WATER MOVEMENT",
        "One inch of rain on a 120 × 6 ft strip",
        "Each line shows the storm run minus its no-rain control. The shaded interval is the six-hour rain.",
    )
    a = panel(f, 0.486, "Cumulative surface runoff to the trench  (US gallons)")
    b = panel(
        f, 0.156, "Additional flow through the trench wall  (US gallons per hour)"
    )
    rows = list(csv.DictReader(open("hourly.csv")))
    for n, label, c in zip(
        ["frozen", "thaw", "wet", "dry"],
        ["Frozen surface", "Thawed over frost", "Wet", "Dry"],
        ["#2168bd", "#c05213", "#087969", "#57526e"],
    ):
        z = np.array(
            [
                [
                    float(row[k + "_gal"]) - float(row["control_" + k + "_gal"])
                    for k in ["surface", "bank"]
                ]
                for row in rows
                if row["state"] == n
            ]
        )
        a.plot(
            z[:, 0].cumsum(),
            color=c,
            lw=2.2,
            label=label,
            ls="--" if n == "dry" else "-",
        )
        b.stairs(
            z[1:, 1], np.arange(73), color=c, lw=1.9, ls="--" if n == "dry" else "-"
        )
    for ax in (a, b):
        ax.set_xlim(0, 72)
        ax.set_xticks(np.arange(0, 73, 6))
        ax.axvspan(0, 6, color="#e9f0f3", zorder=-5)
    a.set_ylim(-12, 370)
    a.legend(ncol=2, loc="center right", frameon=False)
    b.set_xlabel("Hours since rain began")
    f.text(
        0.08,
        0.04,
        "Synthetic one-bank experiment. Results exclude flow from the far bank and routing along the ditch.",
        fontsize=10,
    )
    pdf.savefig(f)
    f.savefig("storm.png", dpi=135)
    p.close(f)
    if "--terrain" not in sys.argv:
        sys.exit(0)
    f = page(
        "LIBERTY FARM    /    USGS LIDAR                                   02     HISTORICAL TERRAIN",
        "Ground rises along the northern part of the route",
        "2019 bare earth along the mapped alignment. These are ground elevations before excavation.",
    )
    a = f.add_axes([0.10, 0.31, 0.827, 0.42])
    q = np.loadtxt("profile.csv", skiprows=1, delimiter=",")
    for j, n, c in [
        (3, "5 ft right", "#bf6524"),
        (5, "5 ft left", "#368d7d"),
        (4, "Mapped line", "#15384b"),
    ]:
        a.plot(q[:, 0], q[:, j], label=n, color=c, lw=2.6 if j == 4 else 1.6)
    a.legend(frameon=False, ncol=3, loc="upper right")
    a.grid(axis="y", color="#dae3e5")
    a.set_xlim(0, 360)
    a.set_ylim(802, 814)
    a.set_ylabel("NAVD88 elevation (US survey ft)")
    a.set_xlabel("Distance from north end (ft)")
    a.set_xticks(range(0, 361, 30))
    f.text(
        0.10,
        0.19,
        "The centerline ends 3.15 ft lower than it starts, but reaches about 810 ft near station 162 ft.",
        fontsize=12,
        weight="bold",
    )
    f.text(
        0.10,
        0.13,
        "Left and right are relative to travel south. The offsets test line placement only. They are not error bounds.\nA current trench-bottom survey would establish the actual grade and any local high points.",
        linespacing=1.5,
    )
    f.text(
        0.10,
        0.047,
        "USGS NH Coastal 2019   /   96002150 and 96002175   /   Class 2 returns, eight-neighbor inverse-distance weighting",
        fontsize=9,
    )
    pdf.savefig(f)
    f.savefig("profile.png", dpi=135)
