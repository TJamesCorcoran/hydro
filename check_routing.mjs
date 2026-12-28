// Node 22. Run after export_front.py. Execute the exact worker embedded in the viewer.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { runInThisContext } from "node:vm";
const html = readFileSync("_CODEX/front/index.html", "utf8");
const model = html.split("const M = ")[1].split(";\n")[0];
const { plans: p, w, h } = JSON.parse(model);
const worker = html.split('id="solver">')[1].split("</script>")[0];
runInThisContext(worker);
async function simulate(hours, fast, coarse, free = false) {
  const rows = [];
  let done = false;
  globalThis.postMessage = ({ row, error, done: end }) => {
    if (error)
      throw Error(
        `Routing failed at hour ${rows.length} (${fast}/${coarse} s): ${error}`,
      );
    if (end) done = true;
    if (!row) return;
    assert.equal(row[0], rows.length);
    assert(
      row.every(Number.isFinite) && Math.abs(row[9]) < 0.1,
      "Invalid water budget",
    );
    rows.push(row);
  };
  const designs = p.lines
    .slice(0, 4)
    .map((l) => ({
      method: "laterals",
      depth: l.depth,
      diameter: 6,
      envelope: 12,
      stone: 0.01,
      branches: 3,
      spacing: 10,
      span: 20,
      branchSize: 4,
    }));
  await onmessage({
    data: {
      p,
      w,
      h,
      hours,
      fast,
      coarse,
      free,
      s: 0,
      k: 3,
      resolution: 0.5,
      choices: [null, null, [2, 6], [2, 6], [3, 10]],
      designs,
    },
  });
  assert(done && rows.length === hours + 1, "Incomplete simulation");
  return rows;
}
assert(p.fine.length < w * h && p.fine.length > 0);
const fine = new Set(p.fine);
assert(
  [...p.ditch, ...p.link, ...p.gates, ...p.lake, ...p.nw, ...p.ne].every((i) =>
    fine.has(i),
  ),
);
const ordered = await simulate(2, 15, 60);
[p.lines[2], p.lines[3]] = [p.lines[3], p.lines[2]];
const reversed = await simulate(2, 15, 60);
[p.lines[2], p.lines[3]] = [p.lines[3], p.lines[2]];
for (const [i, r] of ordered.entries()) {
  for (const [a, b] of [
    [16, 17],
    [17, 16],
    [18, 18],
    [28, 28],
    [31, 31],
  ])
    assert(
      Math.abs(r[a] - reversed[i][b]) < 1e-5,
      "Outlet results depend on pipe order",
    );
}
console.log("Checked region coverage, mass balance and shared outlet order");
if (process.argv.includes("--week")) {
  console.log("local_s,outer_s,bypass,hour,NE_gal,NW_gal,NE_gph,NW_gph");
  for (const [step, outer, bypass] of [
    [60, 60, false],
    [30, 60, false],
    [15, 60, false],
    [5, 60, false],
    [15, 15, false],
    [15, 60, true],
  ]) {
    const rows = await simulate(168, step, outer, bypass);
    for (const t of [25, 72, 120, 168])
      console.log(
        [
          step,
          outer,
          bypass,
          t,
          ...[18, 28, 17, 16].map((i) => rows[t][i].toFixed(3)),
        ].join(","),
      );
  }
}
