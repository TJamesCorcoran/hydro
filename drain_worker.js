// Local subcells share a 2 ft soil reservoir and a hydraulic head in the collector.
// Depths in metres, fluxes in cubic metres per exchange step.
function corridor(line, design, w, h, original, K, step) {
  const ft = 0.3048,
    parent = (2 * ft) ** 2;
  const { route, arms, box } = layout(line, design);
  const {
    method,
    depth,
    diameter,
    cover,
    thickness,
    envelope,
    stone,
    branchSize,
  } = design;
  const [cx, cy] = route[0],
    sites = new Map(),
    sub = 2 / step;
  const inv = (line.start - depth) * ft,
    out = inv - line.slope * line.length * ft;
  const d = diameter * 0.0254;
  const manning = (dia, slope) =>
    (((Math.PI * dia ** 2) / 4) * (dia / 4) ** (2 / 3) * Math.sqrt(slope)) /
    0.024;
  const ceiling = manning(d, line.slope),
    branchRate = manning(branchSize * 0.0254, 0.0025);
  function sample(x, y) {
    const j = Math.floor(y) * w + Math.floor(x),
      fx = x % 1,
      fy = y % 1;
    return (
      ((1 - fx) * (original[j] * (1 - fy) + original[j + w] * fy) +
        fx * (original[j + 1] * (1 - fy) + original[j + w + 1] * fy)) *
      ft
    );
  }
  function add(x, y, kind, distance = 0, arm = -1, weight = 1) {
    const i = Math.round(y) * w + Math.round(x);
    if (x < 1 || x >= w - 2 || y < 1 || y >= h - 2)
      throw Error("Collector outside terrain");
    const key =
      Math.round((y + 0.5) * sub) * w * sub + Math.round((x + 0.5) * sub);
    if (sites.has(key) && kind !== "bed") return;
    const z = sample(x, y),
      area = weight * (step * ft) ** 2;
    const gravel = kind !== "pipe",
      top =
        kind === "bed"
          ? cover * 0.0254
          : Math.max(0.05, (depth - envelope / 24) * ft);
    const size =
      kind === "bed" ? thickness * 0.0254 : gravel ? envelope * 0.0254 : 0;
    const low = z - top - size;
    // Three resistances in series: soil cover, separator fabric and stone.
    const k = K[i],
      stoneK = stone,
      effective = top / k + 0.002 / 1e-4 + size / stoneK;
    const reach = Math.max(0.05, depth * ft);
    sites.set(key, {
      i,
      z,
      area,
      arm,
      gravel,
      low,
      size,
      offset: distance * line.slope * ft,
      volume: area * 0.4 * size,
      vertical: gravel ? area / effective : 0,
      soil:
        area /
        (0.3 / K[w * h + i] + (gravel ? 0.002 / 1e-4 + size / stoneK : 0)),
      mid: Math.min(1, (depth - 0.5) / 1.5),
      deep: Math.max(0, (depth - 2) / 2),
      reach,
    });
  }
  function raster(a, b, r, fn) {
    for (
      let j = Math.floor(Math.min(a[1], b[1]) - r);
      j <= Math.ceil(Math.max(a[1], b[1]) + r);
      j++
    )
      for (
        let i = Math.floor(Math.min(a[0], b[0]) - r);
        i <= Math.ceil(Math.max(a[0], b[0]) + r);
        i++
      )
        for (let v = 0; v < sub; v++)
          for (let u = 0; u < sub; u++)
            fn(i - 0.5 + (u + 0.5) / sub, j - 0.5 + (v + 0.5) / sub);
  }
  function strip(a, b, dist, arm = -1) {
    const dx = b[0] - a[0],
      dy = b[1] - a[1],
      len = Math.hypot(dx, dy);
    const gravel = method === "envelope" || arm >= 0;
    const width = gravel ? envelope / 12 : Math.max(0.5, diameter / 12);
    const radius = Math.max(step, width) / 4;
    raster(a, b, radius, (x, y) => {
      const f = Math.max(
        0,
        Math.min(1, ((x - a[0]) * dx + (y - a[1]) * dy) / (len * len)),
      );
      if (Math.hypot(x - a[0] - dx * f, y - a[1] - dy * f) <= radius)
        add(
          x,
          y,
          gravel ? "stone" : "pipe",
          dist + 2 * f * len,
          arm,
          Math.min(1, width / step),
        );
    });
    return 2 * len;
  }
  let dist = 0;
  for (let j = 1; j < route.length; j++)
    dist += strip(route[j - 1], route[j], dist);
  arms.forEach(([a, b], j) =>
    strip(a, b, Math.floor(j / 2) * design.spacing, j),
  );
  if (box)
    raster(box[0], box[2], 0, (x, y) => {
      if (x >= box[0][0] && x < box[2][0] && y >= box[0][1] && y < box[2][1])
        add(x, y, "bed");
    });
  const cells = [...sites.values()].filter((c) => c.i !== line.outlet),
    outlet = line.outlet,
    inlet = Math.round(cy) * w + Math.round(cx);
  if (!cells.length) throw Error("Empty collector footprint");

  const sums = new Float64Array(arms.length);
  let stored = 0;
  const result = {
    flow: 0,
    inflow: 0,
    reverse: 0,
    submerged: 0,
    peak: 0,
    stored: 0,
  };
  const state = { advance, result, outlet, delta: 0, storage: 0 };
  function advance(water, A, B, C, ground, ice, seconds, count, free) {
    const branchCap = branchRate * seconds,
      receivingArea = parent / count;
    const surfaceWater = water[inlet];
    const tail = ground[outlet] + water[outlet],
      wet = !free && water[outlet] > 1e-6;
    const downstream = wet ? Math.max(out, tail) : out;
    if (wet && tail > out) result.submerged += seconds / 3600;
    const thaw = 1 - 0.99 * ice;
    // Compute the mobile water and the pressure in each local soil column.
    for (const c of cells) {
      const i = c.i;
      const mobile = Math.max(0, B[i] - 0.85 * 0.4572 * 0.41) * c.mid;
      const lower = Math.max(0, C[i] - 0.85 * 0.6096 * 0.32) * c.deep;
      c.mobile = mobile + lower;
      c.share = c.mobile ? mobile / c.mobile : 0;
      c.sat = Math.min(1, B[i] / (0.4572 * 0.41));
      c.pore = c.z - 0.6096 + Math.min(0.6096, (mobile / 0.15) * 3.25);
      c.space = Math.max(0, 0.4572 * 0.41 - B[i]);
      c.available = water[i];
      c.stage = ground[i] + c.available;
    }
    // Solve storage + outflow = previous storage + soil and surface supply.
    // A common pressure head is referred to the upstream invert.
    function balance(H, commit) {
      let supply = 0,
        capacity = 0;
      sums.fill(0);
      for (const c of cells) {
        const i = c.i,
          local = H - c.offset;
        const frac = c.size
          ? Math.max(0, Math.min(1, (local - c.low) / c.size))
          : 0;
        capacity += frac * c.volume;
        const soilHead = Math.max(local, c.gravel ? c.low : inv - c.offset);
        let q = seconds * thaw * c.soil * c.sat ** 3 * (c.pore - soilHead);
        q = Math.max(-c.space * c.area, Math.min(c.mobile * c.area, q));
        if (q < 0)
          q *= Math.min(
            1,
            Math.max(0, (local - (c.gravel ? c.low : inv - c.offset)) / 0.1),
          );
        if (c.arm >= 0 && q > 0) {
          q = Math.min(q, Math.max(0, branchCap - sums[c.arm]));
          sums[c.arm] += q;
        }
        let surface = 0;
        if (c.gravel) {
          surface = Math.min(
            c.available * c.area,
            seconds * thaw * c.vertical * Math.max(0, c.stage - soilHead),
          );
          if (local > c.z && local > c.stage)
            surface = -seconds * c.vertical * (local - c.stage);
          if (c.arm >= 0 && surface > 0) {
            surface = Math.min(surface, Math.max(0, branchCap - sums[c.arm]));
            sums[c.arm] += surface;
          }
        }
        supply += q + surface;
        if (commit) {
          B[i] -= (q * (q >= 0 ? c.share : 1)) / parent;
          C[i] -= (q * (q >= 0 ? 1 - c.share : 0)) / parent;
          water[i] -= surface / parent;
        }
      }
      if (method === "surface") {
        const head = Math.max(
          0,
          ground[inlet] + surfaceWater - Math.max(H, ground[inlet]),
        );
        const q = Math.min(
          surfaceWater * parent,
          seconds * 0.6 * 0.5 * 0.1524 ** 2 * Math.sqrt(19.62 * head),
        );
        supply += q;
        if (commit) water[inlet] -= q / parent;
      }
      const diff = H - downstream;
      const fill = Math.min(
        1,
        Math.max(0, (diff >= 0 ? H - inv : downstream - out) / d),
      );
      const theta = 2 * Math.acos(1 - 2 * fill);
      const part = theta
        ? ((theta - Math.sin(theta)) / (2 * Math.PI)) *
          ((theta - Math.sin(theta)) / theta) ** (2 / 3)
        : 0;
      // Solve Q = F sqrt(|head difference| - Q / receiving area)
      // so the finite receiving cell cannot overshoot equal stage in one step.
      const F = seconds * part * manning(d, 1 / (line.length * ft));
      const dh = Math.abs(diff);
      let discharge = F
        ? (2 * dh) /
          (1 / receivingArea +
            Math.sqrt(1 / receivingArea ** 2 + (4 * dh) / F ** 2))
        : 0;
      if (free) discharge = F * Math.sqrt(dh);
      if (diff < 0)
        discharge = wet
          ? -Math.min(discharge, water[outlet] * receivingArea)
          : 0;
      if (commit) {
        const residual = stored + supply - discharge - capacity;
        if (Math.abs(residual) > 1e-5 || !Number.isFinite(residual))
          throw Error(
            "Collector head failed to converge at " +
              line.label +
              " (" +
              residual +
              " m³)",
          );
        discharge = Math.max(
          -water[outlet] * receivingArea,
          stored + supply - capacity,
        );
        stored = capacity;
        state.delta = discharge / parent;
        result.flow += discharge;
        result.inflow += supply;
        result.peak = Math.max(
          result.peak,
          Math.abs(discharge) / (seconds * ceiling),
        );
        result.reverse += Math.max(0, -discharge);
        result.stored = stored;
      }
      return capacity + discharge - stored - supply;
    }
    let lo = inv - 5,
      hi = Math.max(inv, tail, line.start * ft) + 10;
    for (let iter = 0; iter < 40; iter++) {
      const mid = (lo + hi) / 2;
      if (balance(mid, false) > 0) hi = mid;
      else lo = mid;
    }
    balance((lo + hi) / 2, true);
    state.storage = stored / parent;
  }
  return state;
}

// A gravity line from the north pond across a rise. Work upstream from
// daylight to keep the invert falling while respecting maximum burial.
function willowPipe(path, choice, terrain, conductivity, n) {
  const ft = 0.3048,
    area = 0.6096 ** 2,
    slope = 0.0025;
  const [limit, inches] = choice,
    d = inches * 0.0254;
  const { cells, stations } = path;
  const outlet = cells.at(-1),
    inlet = cells[0];
  const invert = new Float64Array(cells.length);
  invert[invert.length - 1] = terrain[outlet];
  for (let j = cells.length - 2; j >= 0; j--) {
    invert[j] = Math.max(
      terrain[cells[j]] - limit,
      invert[j + 1] + slope * (stations[j + 1] - stations[j]),
    );
  }
  const opening = (Math.PI * d * d) / 4;
  const maxRate = (opening * (d / 4) ** (2 / 3) * Math.sqrt(slope)) / 0.024;
  const cover = cells.map((i, j) => terrain[i] - invert[j]);
  if (Math.min(...cover.slice(1, -1)) < -0.01)
    throw Error("Willow Park grade rises above ground");
  const sill = Math.max(terrain[inlet], invert[0]) * ft;
  const layers = [
    [0.4572 * 0.41, 0.5, 1.5],
    [0.6096 * 0.32, 2, 2],
  ].map(([cap, top, thickness], layer) => ({
    cap,
    k: cells.map(
      (i, j) =>
        conductivity[(layer + 1) * n + i] *
        Math.min(1, Math.max(0, (cover[j] - top) / thickness)),
    ),
    q: new Float64Array(cells.length),
  }));
  return (water, soil, z, ice, dt) => {
    const tail = z[outlet] + water[outlet];
    const head = Math.max(0, z[inlet] + water[inlet] - Math.max(tail, sill));
    const intake = Math.min(
      water[inlet],
      head,
      (0.6 * opening * Math.sqrt(19.62 * head) * dt) / area,
    );
    let total = intake;
    for (const [l, { cap, k, q }] of layers.entries()) {
      for (let j = 1; j < cells.length - 1; j++) {
        const i = cells[j],
          mobile = Math.max(0, soil[l][i] - 0.85 * cap);
        q[j] =
          tail >= invert[j] * ft
            ? 0
            : Math.min(
                mobile,
                (k[j] * dt * (1 - 0.99 * ice) * mobile) / (0.15 * cap),
              );
        total += q[j];
      }
    }
    const scale = Math.min(1, (maxRate * dt) / area / Math.max(total, 1e-15));
    water[inlet] -= intake * scale;
    for (const [l, { q }] of layers.entries())
      for (let j = 1; j < cells.length - 1; j++)
        soil[l][cells[j]] -= q[j] * scale;
    water[outlet] += total * scale;
    return [total * scale * area, intake * scale * area];
  };
}

// Embedded in the offline viewer. Only the selected storm runs in this worker.
onmessage = async ({ data }) => {
  try {
    const {
        p,
        w,
        h,
        k,
        s,
        choices,
        fast = 15,
        coarse = 60,
        free = false,
        designs,
        resolution,
        hours = 72,
      } = data,
      n = w * h,
      ft = 0.3048,
      gal = 264.172052;
    const expand = async (text) =>
      new Response(
        new Blob([Uint8Array.from(atob(text), (c) => c.charCodeAt(0))])
          .stream()
          .pipeThrough(new DecompressionStream("deflate")),
      ).arrayBuffer();
    const unsupported = () => {
      throw Error("Unexpected solver file operation");
    };
    const { instance } = await WebAssembly.instantiate(await expand(p.wasm), {
      env: { hour, collect },
      wasi_snapshot_preview1: {
        fd_close: unsupported,
        fd_write: unsupported,
        fd_seek: unsupported,
      },
    });
    const api = instance.exports;
    api._initialize();
    const ptr = api.malloc(n * 80 + 88);
    if (!ptr) throw Error("Not enough memory for the simulation");
    const view = (at, count) => new Float64Array(api.memory.buffer, at, count);
    const bed = view(ptr, n),
      tile = view(ptr + n * 8, n),
      gate = view(ptr + n * 16, n),
      pool = view(ptr + n * 24, n),
      soilK = view(ptr + n * 32, 3 * n);
    soilK.set(new Float64Array(await expand(p.soil)));
    const original = new Float64Array(await expand(p.terrain));
    const zone = view(ptr + n * 56, n);
    zone.fill(0);
    for (const i of p.fine) zone[i] = 1;
    bed.set(original);
    tile.fill(0);
    pool.fill(0);
    gate.fill(-1);
    p.gates.forEach((i, j) => {
      bed[i] = p.beds[k][j];
      if (k) gate[i] = p.stations[j];
    });
    p.tiles.forEach((cells, j) => cells.forEach((i) => (tile[i] = j + 1)));
    tile[p.sheep] = 8;
    p.lake.forEach((i) => (pool[i] = 1));
    p.tail.forEach((i) => (pool[i] = -1));
    const cuts = choices[4];
    if (cuts) {
      for (const i of p.ditch) {
        bed[i] -= cuts[0];
        if (cuts[0]) tile[i] = 9;
      }
      if (cuts[1]) for (const i of p.link) tile[i] = 9;
      for (const i of p.link)
        bed[i] = Math.min(bed[i], original[i] - cuts[1] / 12);
    }
    const channels = choices
      .slice(0, 4)
      .map((choice, j) =>
        choice
          ? corridor(p.lines[j], designs[j], w, h, original, soilK, resolution)
          : null,
      );
    // Shared outlets use one pre-step stage and equal shares of the cell
    // area. Apply the summed volume once so neither pipe gets first access.
    const active = channels.filter(Boolean);
    const willow = choices[5]
      ? willowPipe(p.willow, choices[5], original, soilK, n)
      : null;
    let willowFlow = 0,
      willowIntake = 0;
    for (const line of active)
      line.count = active.filter((l) => l.outlet === line.outlet).length;
    function collect(w, a, b, c, ice, fineDt, coarseDt) {
      if (!active.length && !willow) return 0;
      const fields = [w, a, b, c, ptr].map((at) => view(at, n));
      if (willow && coarseDt) {
        const [flow, intake] = willow(
          fields[0],
          [fields[2], fields[3]],
          fields[4],
          ice,
          coarseDt,
        );
        willowFlow += flow;
        willowIntake += intake;
      }
      for (let i = 0; i < channels.length; i++) {
        const line = channels[i];
        if (!line) continue;
        const dt = i >= 2 ? fineDt : coarseDt;
        line.delta = 0;
        if (dt) line.advance(...fields, ice, dt, line.count, free && i >= 2);
      }
      let storage = 0;
      for (const line of active) {
        storage += line.storage;
        if (free && (line === channels[2] || line === channels[3])) {
          for (const i of p.tail) fields[0][i] += line.delta / p.tail.length;
        } else fields[0][line.outlet] += line.delta;
      }
      return storage;
    }
    for (let i = 0; i < n; i++) bed[i] *= ft;
    let t = 0;
    function hour(at, budget, delivered) {
      const f = new Float32Array(api.memory.buffer, at, n * 4);
      const out = new Uint16Array(n * 1.75);
      for (let i = 0; i < n; i++)
        out[i] =
          f[i] < 0.0254 * 0.025 ? 0 : Math.round(24 * Math.sqrt(f[i] / 0.0254));
      let j = n;
      for (let y = h; y < 4 * h; y += 2)
        for (let x = 0; x < w; x += 2) {
          const i = y * w + x;
          out[j++] = Math.round(
            25 * (f[i] + f[i + 1] + f[i + w] + f[i + w + 1]),
          );
        }
      const volume = (cells) =>
        cells.reduce((a, i) => a + f[i], 0) * 0.6096 ** 2 * gal;
      const b = Array.from(view(budget, 11), (v) => v * gal);
      const row = [
        t,
        ...b.slice(0, 9),
        volume(p.lake),
        b[9],
        b[10],
        volume(p.tiles[2]),
        ...channels.map((line) => (line?.result.flow || 0) * gal),
        volume(p.ne),
        Math.max(...p.ne.map((i) => f[i])) / 0.0254,
        volume(p.ditch),
        Math.max(...p.ditch.map((i) => f[i])) / 0.0254,
        ...["inflow", "reverse", "submerged", "peak", "stored"].map(
          (key, i) =>
            (channels[3]?.result[key] || 0) * (i === 2 || i === 3 ? 1 : gal),
        ),
      ];
      for (const line of channels)
        if (line)
          for (const key of Object.keys(line.result)) line.result[key] = 0;
      const mobile = (cells) =>
        cells.reduce(
          (sum, i) =>
            sum +
            Math.max(0, f[2 * n + i] - 0.85) * 0.4572 * 0.41 +
            Math.max(0, f[3 * n + i] - 0.85) * 0.6096 * 0.32,
          0,
        ) *
        0.6096 ** 2 *
        gal;
      row.push(
        delivered * gal,
        volume(p.nw),
        mobile(p.nw),
        mobile(p.ne),
        f[p.lines[3].outlet] / ft,
        willowFlow * gal,
        volume(p.northPond),
        willowIntake * gal,
      );
      willowFlow = willowIntake = 0;
      if (!row.every(Number.isFinite) || Math.abs(row[9]) > 0.1)
        throw Error("Water budget failed at hour " + t);
      postMessage({ row, frame: out }, [out.buffer]);
      t++;
    }
    const code = api.run(
      h,
      w,
      hours,
      coarse,
      s,
      p.outlet,
      p.orchard,
      ptr,
      ptr + n * 8,
      ptr + n * 16,
      ptr + n * 24,
      ptr + n * 32,
      ptr + n * 56,
      fast,
      p.intake * ft,
      p.slope,
      ptr + n * 64,
      ptr + n * 80,
    );
    if (code || t !== hours + 1)
      throw Error("Solver stopped at hour " + t + " (code " + code + ")");
    postMessage({ done: true });
  } catch (e) {
    postMessage({ error: e.message });
  }
};
