// Embedded in the offline viewer. Only the selected storm runs in this worker.
onmessage = async ({ data }) => {
  try {
    const { p, w, h, k, s, choices, sill } = data,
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
      env: { hour },
      wasi_snapshot_preview1: {
        fd_close: unsupported,
        fd_write: unsupported,
        fd_seek: unsupported,
      },
    });
    const api = instance.exports;
    api._initialize();
    const ptr = api.malloc(n * 48 + 88);
    if (!ptr) throw Error("Not enough memory for the simulation");
    const view = (at, count) => new Float64Array(api.memory.buffer, at, count);
    const bed = view(ptr, n),
      tile = view(ptr + n * 8, n),
      gate = view(ptr + n * 16, n),
      pool = view(ptr + n * 24, n),
      settings = api.settings();
    const original = new Float64Array(await expand(p.terrain));
    bed.set(original);
    tile.fill(0);
    pool.fill(0);
    gate.fill(-1);
    p.gates.forEach((i, j) => {
      bed[i] = p.beds[k][j];
      if (k) gate[i] = p.stations[j];
    });
    p.tiles.forEach((cells, j) => cells.forEach((i) => (tile[i] = j + 1)));
    p.lake.forEach((i) => (pool[i] = 1));
    p.tail.forEach((i) => (pool[i] = -1));
    const north = choices[4];
    if (north) {
      for (const i of p.ditch) bed[i] -= north[0];
      for (const i of p.link)
        bed[i] = Math.min(bed[i], original[i] - north[1] / 12);
    }
    choices.slice(0, 4).forEach((choice, j) => {
      if (!choice) return;
      const line = p.lines[j];
      for (const i of line.cells) tile[i] = 4 + j;
      view(settings + j * 40, 5).set([...choice, line.slope, line.outlet, 0]);
    });
    for (let i = 0; i < n; i++) bed[i] *= ft;
    let t = 0;
    function hour(at, budget) {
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
        ...p.lines
          .slice(0, 4)
          .map((_, i) => view(settings + i * 40, 5)[4] * gal),
      ];
      if (!row.every(Number.isFinite) || Math.abs(row[9]) > 0.1)
        throw Error("Water budget failed at hour " + t);
      postMessage({ row, frame: out }, [out.buffer]);
      t++;
    }
    const code = api.run(
      h,
      w,
      72,
      60,
      s,
      p.outlet,
      p.orchard,
      ptr,
      ptr + n * 8,
      ptr + n * 16,
      ptr + n * 24,
      k ? sill * ft : Infinity,
      p.intake * ft,
      p.slope,
      ptr + n * 32,
      ptr + n * 48,
    );
    if (code || t !== 73)
      throw Error("Solver stopped at hour " + t + " (code " + code + ")");
    postMessage({ done: true });
  } catch (e) {
    postMessage({ error: e.message });
  }
};
