// SI units throughout. Build as shared library. See README for screening
// assumptions.
#include <algorithm>
#include <cmath>
#include <queue>
#include <utility>
#include <vector>
using namespace std;
using V = vector<double>;
constexpr double dx = .6096, area = dx * dx;
constexpr double capacity[] = {.1524 * .41, .4572 * .41, .6096 * .32};

extern "C" void spill(int h, int w, const double *z, double *filled) {
  // Flood inward from open edges. First visit fixes the minimum escape height.
  using Node = pair<double, int>;
  priority_queue<Node, vector<Node>, greater<Node>> q;
  fill(filled, filled + h * w, INFINITY);
  auto visit = [&](int i, double height) {
    if (isinf(filled[i])) {
      filled[i] = max(height, z[i]);
      q.emplace(filled[i], i);
    }
  };
  for (int i = 0; i < h * w; i++)
    if (i < w || i >= (h - 1) * w || i % w == 0 || i % w == w - 1)
      visit(i, z[i]);
  while (!q.empty()) {
    auto [e, i] = q.top();
    q.pop();
    if (i >= w)
      visit(i - w, e);
    if (i < (h - 1) * w)
      visit(i + w, e);
    if (i % w)
      visit(i - 1, e);
    if (i % w < w - 1)
      visit(i + 1, e);
  }
}

#ifdef __wasm__
// Browser worker streams one hour at a time instead of allocating 73 grids.
extern "C" __attribute__((import_module("env"), import_name("hour")))
void hour(float *, double *);
struct Plan {
  double depth, diameter, slope, outlet, flow;
};
static Plan plans[4];
extern "C" Plan *settings() { return plans; }
#endif

extern "C" int run(int h, int w, int hours, int dt, int weather, int outlet,
                   int orchardOut, const double *z, const double *tile,
                   const double *gate, const double *pool, double sill,
                   double intake, double grade, float *frames, double *budget) {
  const int n = h * w;
  if (weather < 0 || weather >= 6)
    return -3;
  const bool thaw = weather % 2;
  const double storm = .0254 * (1 + weather / 2);
  V water(n), a(n), b(n), c(n), change(n), kx(n), ky(n);
  vector<int> edges, drains, lake, tail, orchard, south;
#ifdef __wasm__
  vector<int> lines[4];
#endif
  double initial = 0, rain = 0, loss = 0, exported = 0, deep = 0,
         snow = thaw ? storm : 0;
  for (int i = 0; i < n; i++) {
    if (i < w || i >= n - w || i % w == 0 || i % w == w - 1)
      edges.push_back(i);
#ifdef __wasm__
    if (tile[i] >= 4 && tile[i] < 8)
      lines[int(tile[i]) - 4].push_back(i);
#endif
    if (tile[i] == 1)
      drains.push_back(i);
    if (tile[i] == 2)
      orchard.push_back(i);
    if (tile[i] == 3)
      south.push_back(i);
    if (pool[i] > 0)
      lake.push_back(i);
    if (pool[i] < 0)
      tail.push_back(i);
    // Wetter initial valley soils, slight moisture deficit on ridges.
    double deficit = clamp(.04 + .003 * (z[i] - 246.), .02, .10);
    a[i] = capacity[0] * (1 - deficit * 1.35);
    b[i] = capacity[1] * (1 - deficit * .60);
    c[i] = capacity[2] * (1 - deficit * .65);
    initial += a[i] + b[i] + c[i] + snow;
    // Track signed flow across the bed at a downstream section.
    auto section = [&](int j) {
      if (gate[i] < 0 || gate[j] < 0)
        return 0.;
      return double((gate[j] >= 180) - (gate[i] >= 180));
    };
    if (i % w < w - 1)
      kx[i] = section(i + 1);
    if (i < n - w)
      ky[i] = section(i + w);
  }
  double through = 0, piped = 0, pondFlow = 0, collected = 0;
  if (orchardOut < 0 || orchardOut >= n || south.empty() || orchard.empty() ||
      grade <= 0)
    return -4;
  sort(south.begin(), south.end(), [&](int i, int j) { return z[i] < z[j]; });
  // Supply-limited perforations plus direct pond intake, sharing a single
  // full-pipe Manning ceiling. All volume transfers here use cell depths.
  constexpr double diameter = .1016, nPipe = .024;
  const double pipeLimit = M_PI * diameter * diameter / 4 *
                           pow(diameter / 4, 2. / 3) * sqrt(grade) / nPipe *
                           300 / area;
  auto route_orchard = [&](double frozen) {
    double volume = 0, retained = 0;
    for (int i : south) {
      volume += water[i];
      retained += max(0., intake - z[i]);
    }
    // Only the upper 12 of 18 inches of the middle layer supply the
    // gravel trench above the 18-inch invert. Assume the same response
    // time as the northern perforated lines in the absence of field data.
    double factor = (12. / 18) * (1 - .99 * frozen) * 300 / 21600;
    double supply = 0;
    for (int i : orchard)
      supply += max(0., b[i] - .85 * capacity[1]) * factor;
    double available = max(0., volume - retained);
    double fraction = min(1., pipeLimit / max(1e-15, supply + available));
    double intercepted = supply * fraction, removed = available * fraction;
    for (int i : orchard)
      b[i] -= max(0., b[i] - .85 * capacity[1]) * factor * fraction;
    double stage = z[south[0]];
    int count = 0;
    for (int i : south) {
      if (count && z[i] > stage)
        break;
      stage = count ? stage + (z[i] - stage) / (count + 1)
                    : z[i] + volume - removed;
      ++count;
    }
    for (int i : south)
      water[i] = max(0., stage - z[i]);
    water[orchardOut] += removed + intercepted;
    pondFlow += removed;
    collected += intercepted;
  };
  if (lake.empty() || tail.empty() || dt <= 0 || 300 % dt)
    return -2;
  sort(lake.begin(), lake.end(), [&](int i, int j) { return z[i] < z[j]; });
  // Rapid mixing in the historical inlet pool. Route over the controlling
  // bed elevation to the drawn-line terminus, retaining water in the mesh.
  auto route_pool = [&]() {
    double volume = 0, tailstage = 0;
    for (int i : lake)
      volume += water[i];
    for (int i : tail)
      tailstage += z[i] + water[i];
    tailstage /= tail.size();
    auto stage = [&](double v) {
      double height = z[lake[0]];
      int count = 0;
      for (int i : lake) {
        if (count && z[i] > height)
          break;
        height = count ? height + (z[i] - height) / (count + 1) : z[i] + v;
        ++count;
      }
      return height;
    };
    if (isfinite(sill)) {
      double control = max(sill, tailstage);
      double excess = 0;
      for (int i : lake)
        excess += max(0., control - z[i]);
      // Implicit broad-crested weir approximation (3 ft wide).
      double lo = 0, hi = max(0., volume - excess);
      for (int k = 0; k < 24 && hi - lo > 1e-10; k++) {
        double q = (lo + hi) / 2;
        double head = max(0., stage(volume - q) - control);
        if (q * area > 300 * 1.6 * .9144 * head * sqrt(head))
          hi = q;
        else
          lo = q;
      }
      volume -= lo;
      through += lo;
      for (int i : tail)
        water[i] += lo / tail.size();
    }
    double height = stage(volume);
    for (int i : lake)
      water[i] = max(0., height - z[i]);
  };
  auto record = [&]() {
    double surface = 0, soil = 0;
    for (int i = 0; i < n; i++) {
      if (!(water[i] >= 0 && a[i] >= 0 && b[i] >= 0 && c[i] >= 0 &&
            c[i] <= capacity[2] + 1e-9))
        return false;
      surface += water[i];
      soil += a[i] + b[i] + c[i];
      frames[i] = water[i];
      frames[n + i] = a[i] / capacity[0];
      frames[2 * n + i] = b[i] / capacity[1];
      frames[3 * n + i] = c[i] / capacity[2];
    }

    double residual =
        initial + rain - surface - soil - snow * n - loss - exported - deep;
    for (double x :
         {rain, surface, soil - initial + (thaw ? storm * n : 0), loss,
          exported, deep, through, piped, residual, pondFlow, collected})
      *budget++ = x * area;
#ifdef __wasm__
    hour(frames, budget - 11);
    budget -= 11;
    for (auto &p : plans)
      p.flow = 0;
#else
    frames += 4 * n;
#endif
    through = piped = pondFlow = collected = 0;
    return isfinite(residual) && abs(residual) < 1e-7 * n;
  };
  if (!record())
    return -1;
  // Pairwise exchange capped at equal stage, with a rough-surface velocity
  // limit.
  auto exchange = [&](int i, int j, double sign) {
    if (sign != 0)
      return; // trench crossing represented by the pool outlet
    double du = water[i], dv = water[j];
    if (du + dv < 1e-8)
      return;
    double diff = z[i] + du - z[j] - dv;
    if (diff < 0) {
      swap(i, j);
      swap(du, dv);
      diff = -diff;
    }
    double mobile = min(du, diff);
    if (mobile <= 1e-9)
      return;
    double q =
        min({du, .5 * diff, dt / dx * mobile * sqrt(mobile * diff / dx) * 2.});
    water[i] -= q;
    water[j] += q;
  };
  for (int hr = 0; hr < hours; hr++) {
    for (int step = 0; step < 12; step++) {
      constexpr double t = 300;
      double time = hr + step / 12.;
      double r = time < 6 ? storm / 72 : 0;
      double melt = thaw ? min(snow, storm / 288) : 0;
      snow -= melt;
      rain += n * r;
      double frozen = thaw ? max(0., 1 - time / 36.) : 0;
      for (int i = 0; i < n; i++) {
        water[i] += r + melt;
        double infiltrate =
            min({water[i], capacity[0] - a[i], t * 1e-5 * (1 - .98 * frozen)});
        a[i] += infiltrate;
        water[i] -= infiltrate;
        double flow =
            min({capacity[1] - b[i], max(0., a[i] - .75 * capacity[0]),
                 t * 4e-6 * (1 - .99 * frozen)});
        b[i] += flow;
        a[i] -= flow;
        flow = min({capacity[2] - c[i], max(0., b[i] - .8 * capacity[1]),
                    t * 1e-6 * (1 - .99 * frozen)});
        c[i] += flow;
        b[i] -= flow;
        double drain = min(max(0., c[i] - .85 * capacity[2]), t * 3e-8);
        c[i] -= drain;
        deep += drain;
        double evap = min(a[i], t * 1e-8);
        a[i] -= evap;
        loss += evap;
      }
      // Lateral Darcy-like exchange through a perched layer above till.
      auto lateral = [&](int i, int j) {
        double u = max(0., b[i] - .85 * capacity[1]),
               v = max(0., b[j] - .85 * capacity[1]);
        double gradient = clamp((z[i] - z[j] + (u - v) / .15) / dx, -1., 1.);
        double q = 1e-5 * (1 - .99 * frozen) * t / dx * gradient *
                   (gradient > 0 ? u : v) / .15;
        change[i] -= q;
        change[j] += q;
      };
      for (int i = 0; i < n; i++) {
        if (i % w < w - 1)
          lateral(i, i + 1);
        if (i < n - w)
          lateral(i, i + w);
      }
      for (int i = 0; i < n; i++) {
        b[i] += change[i];
        change[i] = 0;
        if (b[i] > capacity[1]) {
          water[i] += b[i] - capacity[1];
          b[i] = capacity[1];
        }
      }
      // Two nominal 6-inch lines. Supply-limited collection at 24 in.
      double total = 0;
      for (int i : drains) {
        double q =
            max(0., b[i] - .85 * capacity[1]) * (1 - .99 * frozen) * t / 21600;
        b[i] -= q;
        total += q;
      }
      water[outlet] += total;
      piped += total;
#ifdef __wasm__
      // Perforated tiles intercept mobile water above their invert, sharing
      // one full-flow capacity per line. Depth in feet, diameter in inches.
      for (int j = 0; j < 4; ++j) {
        auto &p = plans[j];
        if (lines[j].empty())
          continue;
        const double d = p.diameter * .0254;
        const double limit = M_PI * d * d / 4 * pow(d / 4, 2. / 3) *
                             sqrt(p.slope) / nPipe * t / area;
        const double mid = clamp((p.depth - .5) / 1.5, 0., 1.);
        const double low = clamp((p.depth - 2.) / 2., 0., 1.);
        const double rate = (1 - .99 * frozen) * t / 21600;
        double supply = 0;
        for (int i : lines[j])
          supply += mid * max(0., b[i] - .85 * capacity[1]) +
                    low * max(0., c[i] - .85 * capacity[2]);
        double fraction = min(rate, limit / max(supply, 1e-15));
        for (int i : lines[j]) {
          b[i] -= fraction * mid * max(0., b[i] - .85 * capacity[1]);
          c[i] -= fraction * low * max(0., c[i] - .85 * capacity[2]);
        }
        water[int(p.outlet)] += supply * fraction;
        p.flow += supply * fraction * area;
      }
#endif
      route_orchard(frozen);
      route_pool();
      for (int s = 0; s < 300 / dt; s++) {
        bool reverse = (step * (300 / dt) + s) % 2;
        for (int k = 0; k < n; k++) {
          int i = reverse ? n - 1 - k : k;
          if (reverse) {
            if (i >= w)
              exchange(i - w, i, ky[i - w]);
            if (i % w)
              exchange(i - 1, i, kx[i - 1]);
          } else {
            if (i % w < w - 1)
              exchange(i, i + 1, kx[i]);
            if (i < n - w)
              exchange(i, i + w, ky[i]);
          }
        }
        for (int i : edges) {
          exported += water[i];
          water[i] = 0;
        }
      }
    }
    if (!record())
      return hr + 1;
  }
  return 0;
}
