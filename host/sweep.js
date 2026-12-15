"use strict";
const level = el("level");
const sweepForm = el("sweepLaunch");
function showView() {
  const sweep = location.hash === "#sweep" || (!location.hash && bundle.freshSweep);
  if (sweep) pause();
  el("labView").hidden = sweep;
  el("sweepView").hidden = !sweep;
  el("labLink").setAttribute("aria-current", sweep ? "false" : "page");
  el("sweepLink").setAttribute("aria-current", sweep ? "page" : "false");
  const fresh = sweep ? bundle.freshSweep : current === "custom";
  el("source").textContent = fresh ? "Completed QNX run" : "Recorded QNX replay";
  if (sweep) plotSweep();
}

function renderSweep() {
  const {points, count, deadline_us} = bundle.sweep;
  el("sweepSettings").textContent = `${points.length} control levels · ${count} trials per mode at each level · ${deadline_us/1000} ms response deadline`;
  el("limit").textContent = `⁃ ⁃ ${deadline_us/1000} ms deadline`;
  const first = modes.map(mode => points.findIndex(p => p.results[mode].misses > 0));
  el("firstMiss").textContent = first.map((i,m) => (i < 0 ?
    "No misses" : "First miss at " + points[i].control_us/1000 + " ms") + " " + names[m].toLowerCase()).join(" · ");
  level.max = points.length-1;
  level.value = first.find(i => i >= 0) ?? points.length-1;
  el("sweepRows").innerHTML = points.map(({control_us, results},i) =>
    `<tr><td><button data-index="${i}">${control_us/1000}</button></td>` +
    modes.map(m => `<td class="${m}">${ms(results[m].response.p99)}</td><td>${results[m].misses}/${count}</td>`).join("") + "</tr>"
  ).join("");
  if (live) {
    sweepForm.elements.levels.value = points.map(p => p.control_us).join(",");
    sweepForm.elements.count.value = count;
    sweepForm.elements.deadline_us.value = deadline_us;
  }
  selectPoint(+level.value);
}

function selectPoint(i) {
  const {points, count} = bundle.sweep;
  const {control_us, results} = points[i];
  level.value = i;
  el("chosen").textContent = control_us/1000 + " ms";
  level.setAttribute("aria-valuetext", el("chosen").textContent);
  el("pointDetails").textContent = "Control work " + control_us/1000 + " ms · " + modes.map((m,j) =>
    `${names[j]}, p99 response was ${ms(results[m].response.p99)} ms with ${results[m].misses}/${count} misses.`
  ).join(" ");
  for (const button of el("sweepRows").querySelectorAll("button"))
    button.setAttribute("aria-pressed", +button.dataset.index === i);
  if (!el("sweepView").hidden) plotSweep();
}

function plotSweep() {
  const {points, deadline_us} = bundle.sweep;
  const width = Math.max(el("plot").clientWidth, 240);
  const left = 43, right = width-24, top = 18, bottom = width < 520 ? 210 : 250;
  const min = points[0].control_us, max = points[points.length-1].control_us;
  const limit = deadline_us/1000;
  const response = (p, m) => p.results[m].response.p99 / 1e6;
  const peak = Math.max(limit, ...points.flatMap(p => modes.map(m => response(p,m))));
  const step = Math.ceil(peak * 1.04 / 6 * (peak < 2 ? 10 : 1)) / (peak < 2 ? 10 : 1);
  const x = p => left + (right-left) * (p.control_us-min)/(max-min);
  const y = t => bottom - (bottom-top) * t/(6*step);
  const selected = +level.value;
  let svg = `<svg width="100%" height="${bottom+35}" role="img" aria-label="p99 brake response versus control work in milliseconds. Exact measurements are listed below.">`;
  for (let j = 0; j <= 6; ++j) {
    const h = y(j*step);
    svg += `<line x1="${left}" x2="${right}" y1="${h}" y2="${h}" stroke="#35525f"/>
      <text x="${left-9}" y="${h+4}" text-anchor="end">${+(j*step).toFixed(1)}</text>`;
  }
  const ticks = Math.max(1, Math.min(5, Math.floor((right-left)/60)));
  for (let j = 0; j <= ticks; ++j) {
    const work = min + (max-min)*j/ticks;
    svg += `<text x="${x({control_us:work})}" y="${bottom+24}" text-anchor="middle">${+(work/1000).toFixed(4)}</text>`;
  }
  const cursor = x(points[selected]);
  svg += `<line x1="${cursor}" x2="${cursor}" y1="${top}" y2="${bottom}" stroke="#aac8d5" />
    <line x1="${left}" x2="${right}" y1="${y(limit)}" y2="${y(limit)}" stroke="#ffe09a" stroke-dasharray="6 5" stroke-width="2"/>`;
  for (const [index,m] of modes.entries()) {
    const color = index ? "#62dcc5" : "#ff9a70";
    svg += `<polyline fill="none" stroke="${color}" stroke-width="3" points="${points.map(p => x(p)+","+y(response(p,m))).join(" ")}"/>`;
    points.forEach((p,i) => {
      svg += `<circle cx="${x(p)}" cy="${y(response(p,m))}" r="${i === selected ? 6 : 4}" stroke="${i === selected ? "white" : "#102c39"}" stroke-width="2" fill="${color}"><title>${p.control_us/1000} ms control · ${names[index]} · ${ms(p.results[m].response.p99)} ms</title></circle>`;
    });
  }
  el("plot").innerHTML = svg + "</svg>";
  el("plot").onclick = event => {
    const position = event.clientX - el("plot").getBoundingClientRect().left;
    const distances = points.map(p => Math.abs(x(p)-position));
    selectPoint(distances.indexOf(Math.min(...distances)));
  };
}

level.oninput = () => selectPoint(+level.value);
el("sweepRows").onclick = e => {
  if (e.target.matches("button")) selectPoint(+e.target.dataset.index);
};
el("exportSweep").onclick = () => {
  const {points, count, deadline_us} = bundle.sweep;
  const rows = ["control_us,deadline_us,mode,trials,response_p99_ns,wait_p99_ns,inversions,misses"];
  for (const point of points) for (const mode of modes) {
    const stats = point.results[mode];
    rows.push([point.control_us,deadline_us,mode,count,stats.response.p99,stats.wait.p99,stats.inversions,stats.misses].join(","));
  }
  download("summary.csv", rows.join("\n")+"\n", "text/csv");
};

renderSweep();
showView();
window.addEventListener("hashchange", showView);
window.addEventListener("resize", () => { if (!el("sweepView").hidden) plotSweep(); });
if (live) {
  sweepForm.hidden = false;
  sweepForm.onsubmit = event => {
    event.preventDefault();
    const {levels, count, deadline_us} = sweepForm.elements;
    const values = levels.value.split(",").map(s => /^\d+$/.test(s.trim()) ? Number(s) : NaN);
    if (values.length < 2 || values.length > 21 ||
        values.some((v,i) => !Number.isInteger(v) || v > 20000 || (i && v <= values[i-1]))) {
      el("progress").textContent = "Enter 2–21 strictly increasing integer levels from 0 to 20000 µs.";
      return;
    }
    busy(true);
    update("/api/sweep", {levels:values,count:+count.value,deadline_us:+deadline_us.value});
  };
  update();
}
