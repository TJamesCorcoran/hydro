# Hydro

Run a 72-hour [Advanced Terrestrial Simulator](https://github.com/amanzi/ats) experiment on a synthetic slope beside a drainage trench. Compare one inch of rain over six hours with a matched rain-free control for dry, wet, frozen and partially thawed soil. The synthetic runs need no farm files.

## Install

Use x86-64 Linux with Bash, Git, curl, GNU tar, Python 3.11 with venv and pip, and either PRoot or dpkg-deb and libtalloc2. Tested on Ubuntu 22.04. Allow 10 GB free disk and about 2 GB of downloads. Run as a regular user. No Docker daemon, paid software or system-wide Python packages are required.

1. Run `./install.sh` from the checkout. This creates `_CODEX/venv`, fetches the pinned ATS example revision and verifies the SHA-256 digest of the image manifest and each layer. It uses system PRoot when available or unpacks a verified Ubuntu PRoot package locally. The installer recompiles the ATS executable against the image's libraries. Rerun after interrupted downloads.
2. Run `./rerun.sh`. This runs the infiltration, snow and tile-drain checks, then the eight simulations. It replaces generated results. Keep Python assertions enabled. If a run fails, see the reported case's `solver.log`.
3. Open `_CODEX/runtime/results.pdf` or read `summary.csv`, `hourly.csv` and `checks.log` in that directory. The solver fields are in `storm/<case>/` as HDF5.

## Optional terrain profile

The terrain analysis runs separately from the synthetic slope. To include it, put a private `farm.kml` export with placemarks named `farm boundary`, `drainage basin` and `drain 2` in `_CODEX/runtime/`. Place the following USGS NH Coastal 2019 point clouds beside it, then run `./rerun.sh` again.

| Local filename | USGS tile |
| --- | --- |
| `96002150.laz` | [Download 96002150](https://rockyweb.usgs.gov/vdelivery/Datasets/Staged/Elevation/LPC/Projects/NH_Coastal_2019_B19/NH_Coastal_2_2019/LAZ/USGS_LPC_NH_Coastal_2019_B19_96002150.laz) |
| `96002175.laz` | [Download 96002175](https://rockyweb.usgs.gov/vdelivery/Datasets/Staged/Elevation/LPC/Projects/NH_Coastal_2019_B19/NH_Coastal_2_2019/LAZ/USGS_LPC_NH_Coastal_2019_B19_96002175.laz) |

Keep private inputs, upstream packages, and generated products under the ignored `_CODEX/` directory. PRoot provides path translation and does not provide a security sandbox.

## Test scope

One bank of a freely draining synthetic trench. Hillslope 120 ft by 6 ft, uniform 1% gradient **toward** the bank, one cell across, twenty horizontally, 46 vertically to 3 m. The first fourteen layers span 24 inches. An atmospheric seepage boundary covers those fourteen faces. The top edge permits surface runoff. Closed bottom and remaining sides for water, fixed 5 C basal temperature. No longitudinal ditch routing, outlet backwater, neighboring inflow, snowpack or vegetation. No claim of field calibration. Model classes named peat and mineral in the source example are used as upper loam and till respectively with replaced properties. Upper and lower intrinsic permeability 1.02e-12 and 1.02e-13 m² use nominal water viscosity 0.001 Pa s and approximate Skerry Ksat 10 and 1 micrometer/s. Actual viscosity varies with temperature. Dense till starts at 0.64 m. Porosities 0.43 and 0.32, retention and thermal parameters are assumptions. See plot.py for full input changes.

Initial pressure profiles correspond to water tables 1.50 m down (dry) or 0.50 m down (wet, frozen, thaw). The first two start at 5 C. Frozen profile starts near -2 C at the surface and warms with depth. Thaw begins with about 13 cm thawed over a frozen layer. Profiles are imposed, not seasonal spin-ups. Same air temperature 5 C, shortwave 60 W/m², vapor pressure 820 Pa, wind 1.5 m/s. One inch over six hours with one-second linear ramps and required step breaks. Matched zero rain for each condition. Simulation ends at 72 hours.

hourly.csv gives US gallons per preceding hour and cumulative change from initial storage. Separate controls. Net evaporation may be negative from condensation. summary.csv subtracts control from rain, including pre-existing seepage. No tracer, so incremental flow is not necessarily new water. Conversion uses 55,500 mol/m³. Residual tolerance 0.1% of storm. Dry bank flow below numerical noise has no peak. See checks.log. CSV results use the full 720 square foot strip. Do not multiply by drainage basin area.

## Software and checks

The metsi/ats image is pinned by digest in fetch.py. Verified layer digests, user-local runtime via PRoot. Recompiled main.cc and relinked ATS against supplied build objects and libraries with bash rebuild, not a fresh build of all dependencies. ATS commit 7837da0f2f5fdaf1ad2d2e7dc6e9295c9a75a2bc. Examples from amanzi/ats-demos 978d90338416978bb1cd6147de031a6fa944ce3f. The solver uses the locally linked executable. The standalone frozen column demo includes snow and melt. ATS 1d_dist_tiles regression is a different formulation from Yu et al.

Yu et al. https://www.sciencedirect.com/science/article/pii/S0022169426018482 sections 2.4 and 2.5. tiles.py implements equation 5 using illustrative unit connectivity and equation 6 for a 4 inch pipe and 10 cm layer. Reproduces table 1 porosity 0.0405 at 2 m. At 3 inch horizontal pitch the equivalent volume cannot fit in one 10 cm thick cell. Use multiple cells or another representation. A DZM field run would also require modified retention, permeability and outlet. Illinois data DOI 10.13012/B2IDB-0012535_V1 returned HTTP 403, so field calibration and results were not replicated.

## Terrain

terrain6ft.tif, EPSG 6525, covers the farm bounding box plus a small margin. Band 1 NAVD88 US survey ft pre-excavation ground, band 2 horizontal distance to nearest usable ground return in ft. IDW of eight class 2 non-withheld points. This is an exploratory surface, not hydroconditioned. profile.csv samples the historical ground at center and 5 ft offsets, relative to heading south. The error estimate for the hand-drawn alignment is not a bounded survey uncertainty. Do not subtract a fixed depth to infer present channel grade.
