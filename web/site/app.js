// Everything in a report is untrusted text. It only ever reaches the page as text nodes.
const main = document.getElementById("main");
const MACHINES = { a: "Ubuntu", b: "Debian", c: "bare Ubuntu" };
const list = (v) => (Array.isArray(v) ? v : []);
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

// Drop colour codes, control characters and characters that flip text direction.
const clean = (v) => String(v ?? "")
  .replace(/\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07?/g, "")
  .replace(/[\x00-\x08\x0b-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]/g, "");

function h(tag, props, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "onclick") el.addEventListener("click", v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat(Infinity)) if (c !== null && c !== undefined && c !== false) el.append(c instanceof Node ? c : clean(c));
  return el;
}

function link(url, text) {
  let ok = false;
  try { ok = new URL(url).protocol === "https:"; } catch { /* not a link */ }
  return ok ? h("a", { href: url, rel: "noopener noreferrer nofollow" }, text) : h("span", {}, text);
}

function guideLink(r, line, text) {
  const safe = /^[\w-]+\/[\w.-]+$/.test(r.repo) && /^[0-9a-f]{40}$/.test(r.sha);
  if (!safe) return h("span", {}, text);
  const path = String(r.guide).split("/").map(encodeURIComponent).join("/");
  return link(`https://github.com/${r.repo}/blob/${r.sha}/${path}?plain=1${line > 0 ? `#L${Number(line)}` : ""}`, text);
}

const day = (iso) => {
  const d = new Date(iso);
  return isNaN(d) ? "date not recorded" : d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
};

// What a run came to, in one line.
function headline(r) {
  const { verdict, step } = r.verdict || {};
  const at = Number.isInteger(step) ? ` at step ${step + 1}` : "";
  return {
    ok: "The docs work from start to finish.",
    docs_wrong: `The docs stop working${at}.`,
    network: `The network failed${at}, so this run can't judge the docs.`,
    sandbox_difference: `It stopped${at} because of our machine, not the docs.`,
  }[verdict] || (at ? `It stopped${at}, and the evidence doesn't say why.` : "This run could not judge the docs.");
}
const tone = (r) => ({ ok: "pass", docs_wrong: "stop" }[r.verdict?.verdict] || "unsure");

const attemptsOf = (round) => list(round?.evidence?.attempts);

function labels(attempts) {
  const seen = {};
  return attempts.map((a) => {
    const name = MACHINES[a.machine] || `machine ${a.machine}`;
    seen[a.machine] = (seen[a.machine] || 0) + 1;
    return seen[a.machine] > 1 ? { long: `${name}, again from clean`, short: "again" } : { long: name, short: name.replace("bare Ubuntu", "bare") };
  });
}

function endedAs(s) {
  if (s.http_status) return `answered with HTTP ${s.http_status}`;
  if (s.timed_out) return "ran out of time";
  if (s.exit_code === null) return "was stopped";
  const hidden = list(s.pipe_codes).slice(0, -1).find((c) => c !== 0 && c !== 141);
  return hidden ? `exit code ${s.exit_code}, but a part of the pipe ended with ${hidden}` : `exit code ${s.exit_code}`;
}

function output(s, label) {
  const parts = [["What it printed", s.stdout], ["Errors it printed", s.stderr]].filter(([, t]) => clean(t).trim());
  if (!parts.length) return h("p", { class: "quiet" }, "It printed nothing.");
  return h("div", {}, parts.map(([name, t]) => h("div", {},
    h("p", { class: "label" }, name),
    h("pre", { tabindex: "0", role: "region", "aria-label": `${name}, ${label}` }, clean(t).replace(/^\n+|\s+$/g, "")))));
}

function mark(attempt, i, label) {
  const state = i === attempt.failed_step ? "stop" : i < attempt.steps.length ? "pass" : "none";
  const word = { stop: "stopped here", pass: "passed", none: "not reached" }[state];
  return h("span", { class: `mark ${state}`, title: `${label.long}: ${word}` }, h("span", { class: "sr" }, `${label.long}: ${word}. `));
}

const stepId = (round, i) => `r${round}-s${i}`;

// The route: one row per step of the guide, one mark per clean machine.
function route(r, n) {
  const round = r.rounds[n], attempts = attemptsOf(round), names = labels(attempts);
  const steps = list(round.plan?.steps), before = new Set(list(r.rounds[0].plan?.steps).map((s) => s.run));
  return h("div", { class: "route" },
    h("div", { class: "cols", "aria-hidden": "true" }, names.map((x) => h("span", {}, x.short))),
    h("ol", {}, steps.map((s, i) => {
      const reached = attempts.map((a, k) => [a, k]).filter(([a]) => i < a.steps.length);
      const stopped = attempts.some((a) => a.failed_step === i);
      const row = h("summary", {},
        h("span", { class: "num" }, i + 1),
        h("code", {}, s.run),
        n > 0 && !before.has(s.run) && h("span", { class: "tag" }, "changed"),
        h("span", { class: "marks" }, attempts.map((a, k) => mark(a, i, names[k]))));
      const body = h("div", { class: "body" },
        s.implied ? h("p", { class: "quiet" }, "The guide doesn't spell this out. A newcomer has to do it to begin.")
          : s.source_line > 0 && h("p", { class: "quiet" }, guideLink(r, n === 0 ? s.source_line : 0, `Line ${s.source_line} of the ${n === 0 ? "guide" : "edited guide"}`)),
        reached.length === 0 && h("p", { class: "quiet" }, "No machine got this far."),
        reached.map(([a, k]) => {
          const sr = a.steps[i], title = `${names[k].long}: ${endedAs(sr)} after ${sr.seconds} s`;
          const open = a.failed_step === i && !reached.slice(0, reached.findIndex((x) => x[1] === k)).some(([b]) => b.failed_step === i);
          return h("details", { class: "try", open, id: `${stepId(n, i)}-a${k}` }, h("summary", {}, title), output(sr, title),
            list(sr.notes).length > 0 && h("p", { class: "quiet" }, `Noted: ${sr.notes.join(", ")}`));
        }));
      return h("li", {}, h("details", { class: stopped ? "step stopped" : "step", id: stepId(n, i), open: stopped && n === 0 }, row, body));
    })));
}

function siteSays(t) {
  if (t.curl_exit === 6) return "no such site";
  if (t.curl_exit === 60) return "bad certificate";
  if (t.curl_exit !== 0) return "no answer";
  return `HTTP ${t.http}`;
}

// Each row is one experiment and what it rules out. Worked out from the evidence, not written by a model.
function causes(r) {
  const attempts = attemptsOf(r.rounds[0]), names = labels(attempts);
  const first = attempts.find((a) => a.failed_step !== null);
  if (!first) return null;
  const at = first.failed_step, rows = [];
  attempts.forEach((a, k) => {
    if (a === first) return;
    const same = a.failed_step === at, past = a.failed_step === null || a.failed_step > at, twin = a.machine === first.machine;
    rows.push([twin ? "Same kind of machine, started again from clean" : `A different machine (${names[k].long})`,
      same ? "Stopped at the same step" : a.failed_step === null ? "Got to the end" : `Stopped at step ${a.failed_step + 1}`,
      same ? (twin ? "Not a one-off" : "Not just one odd setup") : past ? (twin ? "Comes and goes" : "Depends on the machine") : "Not steady"]);
  });
  if (first.probes) {
    const sites = list(first.probes.canaries), up = sites.filter((c) => c.curl_exit === 0 && c.http < 500).length;
    rows.push(["Well-known sites, right after it stopped", `${up} of ${sites.length} answered`,
      up === sites.length ? "The network was up" : up > sites.length / 2 ? "The network was mostly up" : "The network was down"]);
    const [one, two] = list(first.probes.targets).map(list);
    list(one).forEach((t, i) => {
      const a = siteSays(t), b = two?.[i] ? siteSays(two[i]) : a;
      const dead = (x) => x.curl_exit === 6 || x.curl_exit === 60 || x.http === 404 || x.http === 410;
      rows.push([h("span", {}, "The address it needed: ", h("code", {}, t.url)), a === b ? `${a}, twice` : `${a}, then ${b}`,
        dead(t) && two?.[i] && dead(two[i]) ? "This address is broken" : t.curl_exit === 0 && t.http < 400 ? "The address works" : "Could be an outage"]);
    });
  }
  return section("How we told the causes apart", "A stopped step can be the docs, our machine or the network. These checks separate them.",
    h("table", {}, h("thead", {}, h("tr", {}, ["Check", "What happened", "What that means"].map((t) => h("th", { scope: "col" }, t)))),
      h("tbody", {}, rows.map(([a, b, c]) => h("tr", {}, h("th", { scope: "row" }, a), h("td", {}, b), h("td", {}, c))))));
}

function diff(fix) {
  const lines = (text, sign, name) => String(text).split("\n").map((t) => h("div", { class: name }, h("span", { class: "sign", "aria-hidden": "true" }, sign),
    h("span", { class: "sr" }, name === "del" ? "Before: " : "After: "), t || " "));
  return h("div", { class: "diff", tabindex: "0", role: "group", "aria-label": "Suggested change to the docs" }, lines(fix.find, "-", "del"), lines(fix.replace, "+", "add"));
}

function section(title, intro, ...children) {
  return h("section", {}, h("h2", {}, title), intro && h("p", { class: "intro" }, intro), children);
}

function show(id, attempt) {
  const step = document.getElementById(id), open = document.getElementById(`${id}-a${attempt}`);
  if (!step) return;
  for (let el = step; el; el = el.parentElement) if (el.tagName === "DETAILS") el.open = true;
  if (open) open.open = true;
  const target = (open || step).querySelector("summary");
  target.scrollIntoView({ block: "center" });
  target.focus();
}

function claims(r) {
  if (!list(r.claims).length) return null;
  return section("Claims and their evidence", "Each claim quotes real output. Your browser just looked for every quote in the recording again.",
    h("ul", { class: "claims" }, r.claims.map((c) => {
      const e = c.evidence || {}, s = attemptsOf(r.rounds[e.round])[e.attempt]?.steps?.[e.step];
      const found = s && e.quote && (s.stdout.includes(e.quote) || s.stderr.includes(e.quote));
      return h("li", {}, h("p", {}, c.text), h("blockquote", {}, h("code", {}, clean(e.quote).trim())),
        h("p", { class: found ? "found" : "missing" }, found ? "Quote found in the output. " : "This quote is not in the recorded output. Don't rely on it. ",
          s && h("button", { type: "button", onclick: () => show(stepId(e.round, e.step), e.attempt) }, "Show where")));
    })));
}

function beats(r) {
  const { verdict, step } = r.verdict, total = list(r.rounds[0]?.plan?.steps || r.plan?.steps).length;
  const tries = attemptsOf(r.rounds[0]).length, out = [];
  const passed = verdict === "ok" ? total : step;
  out.push(["pass", "Followed the docs", r.rounds.length === 0 ? "Not run" : Number.isInteger(passed) ? `${passed} of ${total} steps worked` : plural(total, "step")]);
  if (verdict === "ok") out.push(["pass", "Checked from clean", `${attemptsOf(r.rounds[0]).filter((a) => a.failed_step === null).length} of ${plural(tries, "machine")} got to the end`]);
  else out.push([tone(r), "Found the cause", { docs_wrong: "The docs", network: "The network", sandbox_difference: "Our machine" }[verdict] || "Unclear, and we say so"]);
  if (verdict === "docs_wrong") {
    out.push(r.proven ? ["pass", "Proved a fix", "Passed again from clean"] : ["unsure", "Tried to fix it", r.fix ? "Not proven" : "No fix found"]);
    const d = r.approval?.decision;
    out.push(d === "approved" ? ["pass", "A person decided", "Approved"] : d === "rejected" ? ["stop", "A person decided", "Rejected"] : ["wait", "A person decides", "Not reviewed yet"]);
  }
  return h("ol", { class: "beats" }, out.map(([t, a, b]) => h("li", { class: t }, h("span", {}, a), h("strong", {}, b))));
}

// Fills the marks in one by one, in the order the machines ran.
function replay(route) {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const rows = [...route.querySelectorAll(".marks")].map((m) => [...m.children]);
  const order = (rows[0] || []).flatMap((_, k) => rows.map((m) => m[k]));
  clearInterval(route.timer);
  order.forEach((m) => m.classList.add("hidden"));
  const pace = Math.min(140, 5000 / order.length);
  route.timer = setInterval(() => { const m = order.shift(); if (m) m.classList.remove("hidden"); else clearInterval(route.timer); }, pace);
}

function runPage(r) {
  const step = r.verdict.step, first = r.rounds[0], bad = first?.plan?.steps?.[step];
  const failing = attemptsOf(first).find((a) => a.failed_step !== null)?.steps.at(-1);
  const quote = list(r.claims).find((c) => c.evidence?.round === 0 && c.evidence?.step === step)?.evidence.quote;
  const mainRoute = first && route(r, 0);
  const last = r.rounds.length - 1;
  const lost = r.rounds.slice(1, r.proven ? last : undefined).map((_, i) => i + 1);
  return h("article", {},
    r.test_data === true && h("p", { class: "banner", role: "note" }, "Test data. This page was built to check the design. It is not a real run."),
    h("p", { class: "crumb" }, h("a", { href: "#" }, "All runs"), " / ", /^[\w-]+\/[\w.-]+$/.test(r.repo) ? link(`https://github.com/${r.repo}`, r.repo) : r.repo, ", ", guideLink(r, 0, r.guide), `, ${day(r.started)}`),
    h("h1", { class: tone(r) }, headline(r)),
    h("p", { class: "why" }, r.verdict.why),
    bad && h("div", { class: "spot" }, h("code", { class: "cmd" }, bad.run),
      (quote || failing) && h("code", { class: "err" }, clean(quote || "").trim() || endedAs(failing))),
    beats(r),
    first && section("The docs, step by step", "Each row is a command from the guide, run in order. Each mark is a clean machine. Open a row for its exact output.",
      h("button", { type: "button", class: "replay", onclick: () => replay(mainRoute) }, "Replay the marks"), mainRoute),
    first && causes(r),
    r.fix && section(r.proven ? "The fix" : "The fix we tried", null, h("p", {}, r.fix.reason), diff(r.fix),
      r.fix.source && h("p", { class: "quiet" }, "Source: ", link(r.fix.source, r.fix.source)),
      !r.proven && h("p", { class: "missing" }, "This change is not proven. Don't rely on it.")),
    r.proven && last > 0 && section("Proof from a clean start", "The guide with the fix, followed again from step 1 on fresh machines.", route(r, last),
      r.rounds[last].verdict?.verdict !== "ok" && h("p", {}, `The fixed step works now. The guide stops later on: ${r.rounds[last].verdict?.why || ""}`)),
    lost.length > 0 && section("Fixes that did not hold", null, lost.map((n) => h("details", { class: "lost" },
      h("summary", {}, `Try ${n}`), r.rounds[n].fix && [h("p", {}, r.rounds[n].fix.reason), diff(r.rounds[n].fix)], route(r, n)))),
    r.verdict.verdict === "docs_wrong" && section("A person decides", null, h("p", {}, r.approval
      ? `${r.approval.decision === "approved" ? "Approved" : "Rejected"} by ${r.approval.by} on ${day(r.approval.at)}. `
      : "Nobody has reviewed this yet. ", "First Run never sends anything to a project. An approval only saves a draft on the reviewer's own computer.")),
    claims(r),
    list(r.ignored_text).length > 0 && section("Text aimed at AI tools", "The guide has text that talks to an AI. The agent treated it as plain text and did not act on it.",
      h("ul", { class: "claims" }, r.ignored_text.map((t) => h("li", {}, h("p", { class: "quiet" }, `Line ${t.line}`), h("blockquote", {}, h("code", {}, t.quote)))))),
    list(r.notes).length > 0 && section("Notes from the run", null, h("ul", {}, r.notes.map((t) => h("li", {}, t)))),
    h("footer", { class: "facts" }, h("p", {}, `Run ${r.id}. Commit ${String(r.sha).slice(0, 10)}. Model ${r.model}, ${plural(r.usage?.model_calls ?? 0, "call")}. `,
      "The model suggests. Code decides pass, fail and cause."), h("a", { href: `data/${r.id}.json` }, "The full recording, as JSON")));
}

function home(runs) {
  return h("div", {},
    h("h1", {}, "Would the docs get a newcomer through setup?"),
    h("p", { class: "why" }, "First Run follows a project's setup docs on a clean machine, exactly as written. It shows the first step that breaks, tries the smallest fix, and proves the fix from a clean start."),
    runs.length === 0
      ? h("div", { class: "empty" }, h("h2", {}, "No recorded runs yet"), h("p", {}, "Real runs will show up here once they have been recorded. We don't show made-up ones."))
      : h("ul", { class: "runs" }, runs.map((r) => h("li", { class: tone(r) }, h("a", { href: `#run/${r.id}` },
        h("strong", {}, r.repo), h("span", {}, headline(r)),
        h("small", {}, [r.test_data && "Test data", r.guide, day(r.started), r.proven && "fix proven from clean"].filter(Boolean).join(", ")))))));
}

async function load(path) {
  const res = await fetch(path);
  if (!res.ok) throw new Error(`${path} answered ${res.status}`);
  return res.json();
}

let latest = 0;
async function render() {
  const turn = ++latest, id = location.hash.match(/^#run\/([A-Za-z0-9-]{1,80})$/)?.[1];
  if (location.hash === "#main") return;
  let page, title = "First Run";
  try {
    if (id) {
      const r = await load(`data/${id}.json`);
      page = runPage(r);
      title = `${clean(r.repo)}: ${headline(r)} First Run`;
    } else page = home(list((await load("data/index.json")).runs));
  } catch (e) {
    console.error(e);
    page = h("div", { class: "empty" }, h("h1", {}, "This recording can't be shown"), h("p", {}, "It is missing or damaged. "), h("a", { href: "#" }, "See all runs"));
  }
  if (turn !== latest) return;
  document.title = title;
  main.replaceChildren(page);
  scrollTo(0, 0);
}

let started = false;
addEventListener("hashchange", async () => { await render(); if (started && location.hash !== "#main") main.focus({ preventScroll: true }); });
render().then(() => { started = true; });
