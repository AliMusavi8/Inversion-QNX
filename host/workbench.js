"use strict";
const el = id => document.getElementById(id);
const {runs, live} = bundle;
const modes = ["no-pi", "pi"];
const names = ["Without inheritance", "With inheritance"];
const steps = {
  normal: ["Start with a quiet bus", "Navigation holds the lock for a short time. Control stays idle until brake finishes. A lock wait alone does not prove inversion.", "Find a hidden delay"],
  hidden: ["The deadline counter misses this one", "Control runs for 2 ms while brake waits. Every request met its deadline in this capture, yet every baseline trial had an inversion.", "Increase the load"],
  critical: ["Why did the brake loop miss its deadline?", "Control runs for 10 ms ahead of navigation. Brake has the highest priority, but it cannot continue until navigation releases the bus.", "See the fix"],
  fixed: ["Let the lock owner finish first", "The same 10 ms workload runs with priority inheritance. Navigation inherits brake’s priority and releases the lock before control runs.", "Test a tighter deadline"],
  budget: ["When inheritance cannot help", "The lock owner needs 350 µs of work. Even with control idle, a 100 µs deadline leaves too little time for brake to finish.", "Start again"],
  custom: ["Your QNX experiment", "These measurements come from the completed guest run. Compare the timing and inspect the event order for each trial.", "Explore recordings"]
};
const order = ["normal", "hidden", "critical", "fixed", "budget"];
const ms = ns => (ns / 1e6).toFixed(3);
const us = ns => (ns / 1e3).toFixed(3);
const slider = el("trial");
let current, run, timer;

function select(id) {
  pause();
  current = id;
  run = runs[id === "fixed" ? "critical" : id];
  const count = run.results.pi.count;
  for (const button of document.querySelectorAll("#steps button")) {
    button.hidden = button.dataset.id === "custom" && !runs.custom;
    button.setAttribute("aria-pressed", button.dataset.id === id);
  }
  el("source").textContent = id === "custom" ? "Completed QNX run" : "Recorded QNX replay";
  const [title, description, advance] = steps[id];
  el("title").textContent = title;
  el("description").textContent = description;
  el("advance").textContent = advance + " →";
  el("settings").textContent = count + " trials per mode · " + (run.control_us / 1000) +
    " ms control work · " + (run.deadline_us / 1000) + " ms response deadline";
  if (live && !el("run").disabled) {
    for (const [name, value] of Object.entries({control_us: run.control_us, deadline_us: run.deadline_us, count}))
      el("launch").elements[name].value = value;
  }
  const focus = id === "fixed" ? ["pi", "no-pi"] : modes;
  el("cards").innerHTML = focus.map(mode => {
    const s = run.results[mode];
    return `<article>
      <div class="bar"><strong class="${mode}">${names[modes.indexOf(mode)]}</strong><code>--${mode}</code></div>
      <div class="stats"><div><b>${ms(s.wait.p99)} <small>ms</small></b><span>p99 lock wait</span></div>
      <div><b>${s.inversions}</b><span>Inversions</span></div>
      <div><b>${s.misses}</b><span>Misses</span></div></div></article>`;
  }).join("");
  el("table").replaceChildren();
  for (const [key,label] of [["wait","Lock wait"],["wake","Wake delay"],["response","Response"]]) {
    for (const mode of modes) {
      const d = run.results[mode][key];
      el("table").insertAdjacentHTML("beforeend", `<tr><td>${label}</td><td class="${mode}"><code>--${mode}</code></td><td>${us(d.p50)}</td><td>${us(d.p99)}</td><td>${us(d.max)}</td></tr>`);
    }
  }
  el("log").hidden = !run.log;
  slider.max = count;
  el("inspect").value = id === "fixed" ? "pi" : "no-pi";
  draw(1);
}

function draw(number) {
  slider.value = number;
  el("position").textContent = "Trial " + number + "/" + slider.max;
  const rows = modes.map(m => run.results[m].trials[number-1]);
  const deadline = run.deadline_us / 1000;
  const range = Math.max(1, ...rows.map(r => Math.ceil(1.08 * (Math.max(r.done_ns,r.control_end_ns)-r.release_ns)/1e6)), deadline * 1.14);
  let html = "";
  for (const [i,r] of rows.entries()) {
    const pct = t => 100 * (t-r.release_ns)/(range*1e6);
    const segment = (cls,start,end) => `<div class="segment ${cls}" title="${us(end-start)} µs" style="left:${pct(start)}%;width:${pct(end)-pct(start)}%"></div>`;
    html += `<div class="lane"><b>${i?"With PI":"Without PI"}</b><div class="track">${segment("wait",r.request_ns,r.acquired_ns)}</div></div>
      <div class="lane"><code>control</code><div class="track">${run.control_us ? segment("control",r.control_start_ns,r.control_end_ns) : ""}</div></div>
      <div class="lane"><code>nav lock</code><div class="track">${segment("owner",r.release_ns,r.unlock_ns)}</div></div>`;
  }
  html += '<div class="grid">';
  const unit = Math.max(.1, Math.ceil(range / 6));
  for (let t = 0; t < range; t += unit) {
    if (Math.abs(t - deadline) / range > .13)
      html += `<div class="tick minor" style="left:${100*t/range}%"><span>${t}</span></div>`;
  }
  const align = deadline/range < .22 ? "0%" : deadline/range > .75 ? "-100%" : "-50%";
  html += `<div class="tick dead" style="left:${100*deadline/range}%"><span style="transform:translateX(${align})">${deadline} ms deadline</span></div>`;
  el("chart").innerHTML = html + "</div>";
  el("chart").setAttribute("aria-label", rows.map((r,i) => names[i] + " lock wait " + us(r.acquired_ns-r.request_ns) + " microseconds").join(". "));
  const mode = el("inspect").value;
  const idx = modes.indexOf(mode);
  const diagnosis = run.results[mode].diagnoses[number-1];
  const r = rows[idx], other = rows[1-idx];
  const inversion = r.control_end_ns <= r.unlock_ns;
  const [verdict, advice] = {
    healthy: ["Healthy · deadline met", "Repeat at peak control load to check the remaining margin."],
    hidden: ["Hidden inversion · deadline met", "Enable PTHREAD_PRIO_INHERIT on bus_mutex before increasing control work."],
    critical: ["Inversion · deadline missed", "Enable PTHREAD_PRIO_INHERIT on bus_mutex and retest at this workload."],
    budget: ["Insufficient budget · deadline missed", "Shorten the 350 µs owner workload or allow more time." +
      (inversion ? " Inversion also occurred. Enable priority inheritance too." : " Inheritance alone cannot meet this deadline.")],
    unexplained: ["Inconclusive miss · no inversion observed", "Inspect wake delay and lock hold time in a trace before changing the protocol."]
  }[diagnosis];
  el("verdict").textContent = verdict;
  const control = !run.control_us ? "Control remained idle." : "Control (priority 40) ran for " +
    ms(r.control_end_ns-r.control_start_ns) + " ms " + (inversion ? "during that wait." : "after brake finished.");
  el("reason").textContent = "Brake (priority 60) waited " + ms(r.acquired_ns-r.request_ns) +
    " ms for bus_mutex, held by navigation (priority 20). " + control + " Brake response took " + ms(r.done_ns-r.release_ns) + " ms.";
  el("advice").textContent = advice + " " +
    names[1-idx] + ", brake waited " + ms(other.acquired_ns-other.request_ns) + " ms in trial " + number + ".";
}
function pause() {
  clearInterval(timer);
  timer = null;
  el("play").textContent = "Play trials";
}
function manual(number) { pause(); draw(number); }
el("inspect").onchange = () => manual(+slider.value);
slider.oninput = () => manual(+slider.value);
el("prev").onclick = () => manual(+slider.value === 1 ? +slider.max : +slider.value-1);
el("next").onclick = () => manual(+slider.value % +slider.max + 1);
el("worst").onclick = () => {
  const baseline = run.results["no-pi"];
  manual(baseline.trials.find(r => r.acquired_ns-r.request_ns === baseline.wait.max).trial);
};
el("play").onclick = () => {
  if (timer) return pause();
  el("play").textContent = "Pause";
  timer = setInterval(() => draw(+slider.value % +slider.max + 1), 850);
};
document.querySelectorAll("#steps button").forEach(button => button.onclick = () => select(button.dataset.id));
el("advance").onclick = () => select(order[(order.indexOf(current)+1) % order.length]);

function download(name, text, type) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([text], {type}));
  link.download = "inversion-" + (el("labView").hidden ? "sweep" : current) + "-" + name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
el("csv").onclick = () => {
  const keys = Object.keys(run.results.pi.trials[0]);
  const lines = ["mode,control_us,deadline_us,diagnosis," + keys.join(",")];
  for (const mode of modes)
    for (const row of run.results[mode].trials)
      lines.push([mode,run.control_us,run.deadline_us,run.results[mode].diagnoses[row.trial-1],...keys.map(k => row[k])].join(","));
  download("events.csv", lines.join("\n")+"\n", "text/csv");
};
el("log").onclick = () => download("guest.log", run.log, "text/plain");

function busy(value) {
  el("run").disabled = el("runSweep").disabled = value;
}
async function update(url = "/api/status", params) {
  try {
    const options = params && {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(params)};
    const response = await fetch(url, options);
    const state = await response.json();
    el("progress").textContent = state.message;
    busy(state.state === "running");
    if (state.state === "running") setTimeout(() => update(), 1200);
    if (state.state === "done") {
      if (state.sweep) {
        bundle.sweep = state.sweep;
        bundle.freshSweep = true;
        renderSweep();
        location.hash = "sweep";
      } else {
        runs.custom = state;
        select("custom");
        location.hash = "lab";
      }
      showView();
    }
  } catch (e) {
    el("progress").textContent = "Could not read the local result. " + e.message;
    busy(false);
  }
}
select(runs.custom ? "custom" : "critical");
if (live) {
  el("launch").hidden = false;
  el("launch").onsubmit = event => {
    event.preventDefault();
    const params = Object.fromEntries([...new FormData(event.target)].map(([k,v]) => [k,Number(v)]));
    busy(true);
    update("/api/run", params);
  };
}
