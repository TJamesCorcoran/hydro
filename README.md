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

## Front parcel experiment and offline viewer

Start with `_CODEX/front/index.html` after the run. Open it directly in a recent browser with DecompressionStream support. The HTML contains private geography and runs without a server. The tracked viewer.html is the template. The front model is an independent, approximate surface and layered soil solver. The ATS tests above remain separate. No field calibration has been performed.

### Reproduce

1. Use the installed Python environment from above, or create it with `python3.11 -m venv _CODEX/venv` and `_CODEX/venv/bin/pip install -r requirements.txt`. Also install g++ with C++17 support. Allow 6 GB disk and 4 GB available memory for this experiment alone.
2. Supply the two named LAZ files under `_CODEX/runtime/`, a current farm map KML at `_CODEX/current.kml`, and the Weare assessment parcel FeatureCollection at `_CODEX/weare.geojson` (longitude/latitude, string pid). The latter comes from the local nh_property_assessment project under data/weare/assessment-parcels.geojson. The map needs the farm boundary, drainage basin, drainage pond, drain - driveway, drain sheep and drain (South - open) or its earlier name drain 2. Other drain lines are proposals. Recheck these assumptions if names or installations change.
3. Run `./run_front.sh` from the checkout. It regenerates the local mesh, checks a synthetic spill, runs alignment tests, compares the uncut surface and four cuts for wet and thaw events, and repeats one case at half the surface timestep. An unsuccessful build or model step exits with an error. Keep Python assertions enabled.
4. To iterate only on the viewer after a successful run, run `_CODEX/venv/bin/python export_front.py`. The export adapter consumes geometry, static rasters, hourly arrays and budgets independently of the numerical method. Keep template and exporter together. Recheck site-specific labels, highs and lows when changing the model.

### How to read the experiment

- Front parcels 404-85 and 404-86 are clipped to the corrected farm outline. Their interiors must be disjoint. A two-foot horizontal mesh covers their bounding rectangle plus 100 feet on each side. No blocking walls at parcel lines. Rain falls on this **whole rectangle**. Free perimeter outflow and no external inflow are assumptions. Static heights use the same 2019 eight-return interpolator as terrain.py. A cell size does not imply comparable measurement accuracy.
- The virtual trench has a nominal 3 ft width and straight target grade through historical endpoint heights. Excavate only above grade, limiting each cell's cut. Never add fill. No-cut excludes Drain 2 but keeps both existing tiles for comparison. The 5 ft limit allows a maximum cut of about 4.15 ft on this raster. A four-neighbor priority flood computes minimum spill to any open edge. Report only the connected depression at a fixed low cell within 50 ft of the inlet. The static pool can shrink or split. An alternative path may spill below the trench sill. target.csv tests individual reaches graded from the 3 ft case and sensitivity.csv holds endpoint heights fixed while shifting the line east/west or widening it.
- Initial soil wetness is an assumed function of elevation. Soil layers are 0–6, 6–24 and 24–48 inches, with porosities 0.41, 0.41 and 0.32. Every five minutes apply precipitation, capacity-limited infiltration, vertical drainage, evaporation, shallow lateral exchange and supply-limited tile collection. The two perforated 6-inch tiles at nominal 24-inch depth drain the middle layer into the mapped pond's low cell. Six-hour collection timescale, no pipe backwater or pipe capacity calculation. Local water is conserved during transfers. The resulting saturation and inferred lateral directions are exploratory. No solved regional groundwater table.
- Each case starts with empty surface storage. Apply one inch in six hours. Thaw adds one inch of initial snow water melting over 24 hours and relaxes an imposed frost restriction over 36 hours. There is no energy balance. The snow and frost displays show uniform prescribed forcing. No attribution to individual water molecules.
- Neighbor surface exchanges use a velocity proxy capped at equal stage, sweeping in alternating directions every minute. Rapid mixing within the original inlet footprint uses its current volume and bed elevations. The controlling sill is the lowest connected route through the cut to low terrain near the terminus. A 3 ft wide weir approximation (SI coefficient 1.6) transfers water to those receiver cells with a tailwater check. Direct bed exchange at station 180 ft is closed when this link is active. The plotted flow is this internal transfer, not total basin runoff. Unresolved surface roughness, culverts, channel width, slow grid spreading and the assumed level pool can materially change timing and pond extent. A small balance error measures conservation only.
- Under `_CODEX/front/`, front.tif bands contain NAVD88 ground, nearest-return distance in feet, front mask and basin mask. pool_limits.geojson gives alternative inundation footprints in WGS84. capacity.csv measures connected spill capacity. run-K-T-D.csv reports hour, cumulative rain, current surface storage, soil change, cumulative evaporation, boundary export, deep drainage, hourly trench and tile transfers, residual and current water over the fixed historical pool footprint. Values are US gallons. K is the cut cap, T is 0 wet or 1 thaw, D is the surface step in seconds. Add snowmelt separately to the liquid budget. The .npy arrays are [hour, field, row, column] with surface meters and three saturation fractions. The display compresses depth, hides films below about 0.025 inches and averages soil to 4 ft for display. Calculations use full-resolution fields.
