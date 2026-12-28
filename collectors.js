// Geometry in map pixels (2 ft). Pipe sections use the same coordinates on screen and in the solver.
function layout(line, design) {
  const { method, width, length, branches, spacing, span } = design;
  const route = line.route,
    [x, y] = route[0];
  const bed = method === "bed" || method === "custom";
  const box = bed
    ? [
        [0, 0],
        [1, 0],
        [1, 1],
        [0, 1],
        [0, 0],
      ].map(([a, b]) => [
        x + ((a - 0.5) * width) / 2,
        y + ((b - 0.5) * length) / 2,
      ])
    : null;
  const arms = [];
  if (["laterals", "herringbone", "custom"].includes(method)) {
    const angled = method === "herringbone";
    for (let b = 0; b < branches; b++) {
      const station = b * spacing;
      let left = station;
      for (let i = 1; i < route.length; i++) {
        const [u, v] = route[i - 1],
          dx = route[i][0] - u,
          dy = route[i][1] - v;
        const d = 2 * Math.hypot(dx, dy);
        if (left > d) {
          left -= d;
          continue;
        }
        const origin = [u + (dx * left) / d, v + (dy * left) / d];
        for (const sign of [-1, 1]) {
          const across = ((sign * span) / 2) * (angled ? Math.SQRT1_2 : 1);
          const back = angled ? (-span / 2) * Math.SQRT1_2 : 0;
          arms.push([
            origin,
            [
              origin[0] + (dx * back - dy * across) / d,
              origin[1] + (dy * back + dx * across) / d,
            ],
          ]);
        }
        break;
      }
    }
  }
  return { box, arms, route };
}
