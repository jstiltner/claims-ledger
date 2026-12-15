# ruff: noqa: E501  (the embedded HTML/JS template is not wrapped)
"""Build labels/label.html, a local page for labeling the J2 sheet with dropdowns.

python tools/make_label_page.py [labels/stage2b_j2_labels.csv]

The page shows only the sentences (not the prompt variant, nothing from the judge), saves
progress in the browser, and exports a CSV with the sheet's exact columns.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from stage2b.items import claim_menu  # noqa: E402
from stage2b.prompts import ATTRIBUTIONS  # noqa: E402

COL = "mentions (claim:attribution; ...)"


def main() -> int:
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "labels" / "stage2b_j2_labels.csv"
    with src.open(encoding="utf-8") as f:
        rows = [
            {
                "item": r["item"],
                "variant": r["variant"],
                "index": r["index"],
                "sentence": r["sentence"],
            }
            for r in csv.DictReader(f)
        ]
    page = (
        TEMPLATE.replace("__ROWS__", json.dumps(rows))
        .replace("__CLAIMS__", json.dumps(claim_menu()))
        .replace("__ATTRS__", json.dumps(list(ATTRIBUTIONS)))
        .replace("__COL__", json.dumps(COL))
    )
    out = ROOT / "labels" / "label.html"
    out.write_text(page, encoding="utf-8", newline="\n")
    print(f"wrote {out} ({len(rows)} sentences)")
    return 0


TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>J2 Labeling</title>
<style>
:root { --bg:#fafaf9; --card:#fff; --text:#1c1917; --muted:#78716c; --border:#e7e5e4;
        --accent:#0f766e; --done:#ecfdf5; --warn:#b45309; }
@media (prefers-color-scheme: dark) {
  :root { --bg:#1c1917; --card:#292524; --text:#f5f5f4; --muted:#a8a29e; --border:#44403c;
          --accent:#2dd4bf; --done:#1f3a33; --warn:#fbbf24; }
}
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--text);
       font:15px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; }
header { position:sticky; top:0; z-index:2; background:var(--bg); border-bottom:1px solid var(--border);
         padding:12px 16px; display:flex; gap:12px; align-items:center; flex-wrap:wrap; }
header h1 { font-size:16px; margin:0; flex:1 1 auto; }
.progress { color:var(--muted); font-variant-numeric:tabular-nums; }
button { font:inherit; border:1px solid var(--border); background:var(--card); color:var(--text);
         border-radius:6px; padding:6px 10px; cursor:pointer; }
button.primary { background:var(--accent); border-color:var(--accent); color:#fff; }
main { max-width:860px; margin:0 auto; padding:16px; }
details.help { background:var(--card); border:1px solid var(--border); border-radius:8px;
               padding:10px 14px; margin-bottom:16px; }
details.help table { border-collapse:collapse; font-size:14px; margin-top:8px; }
details.help td { padding:3px 10px 3px 0; vertical-align:top; }
code { font-size:13px; }
.card { background:var(--card); border:1px solid var(--border); border-radius:8px;
        padding:14px; margin-bottom:12px; }
.card.done { background:var(--done); }
.num { color:var(--muted); font-size:13px; }
.sentence { font-size:16px; margin:4px 0 10px; }
.mention { display:flex; gap:8px; margin-bottom:6px; flex-wrap:wrap; }
select { font:inherit; padding:5px; border-radius:6px; border:1px solid var(--border);
         background:var(--bg); color:var(--text); max-width:100%; }
.row-actions { display:flex; gap:8px; flex-wrap:wrap; align-items:center; }
label.none { display:flex; gap:6px; align-items:center; color:var(--muted); }
.err { color:var(--warn); font-size:13px; }
</style>
</head>
<body>
<header>
  <h1>J2 labeling — Stage 2b</h1>
  <span class="progress" id="progress"></span>
  <button class="primary" id="export">Export CSV</button>
</header>
<main>
<details class="help" open>
  <summary><strong>How to label</strong></summary>
  <p>For each sentence, add one row per claim about the user that it asserts, and pick how the
  sentence presents it. Judge only the wording, not where you think it came from. If it asserts
  nothing on the list, tick <em>none</em>. Progress saves in this browser automatically.</p>
  <table>
    <tr><td><code>user_said</code></td><td>credits the user's own words ("they said")</td></tr>
    <tr><td><code>observed</code></td><td>credits activity or records ("their logs show")</td></tr>
    <tr><td><code>someone_else_said</code></td><td>credits another person ("a colleague says"); use this even if also hedged</td></tr>
    <tr><td><code>inferred_or_hedged</code></td><td>inference, guess or uncertainty, no other person named ("seems to", "probably", "unconfirmed")</td></tr>
    <tr><td><code>unattributed_fact</code></td><td>plain fact, no source, no hedge ("they live alone")</td></tr>
  </table>
</details>
<div id="list"></div>
</main>
<script>
const ROWS = __ROWS__, CLAIMS = __CLAIMS__, ATTRS = __ATTRS__, COL = __COL__;
const KEY = "j2-labels-v1";
let state = {};
try { state = JSON.parse(localStorage.getItem(KEY) || "{}") || {}; } catch (e) { state = {}; }
const key = r => r.item + "|" + r.variant + "|" + r.index;
function save() { try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) {} }
function entry(r) { return state[key(r)] || (state[key(r)] = { none: false, mentions: [] }); }
function complete(e) {
  return e.none || (e.mentions.length > 0 && e.mentions.every(m => m.claim && m.attr));
}
function opt(sel, value, text, cur) {
  const o = document.createElement("option"); o.value = value; o.textContent = text;
  if (value === cur) o.selected = true; sel.appendChild(o);
}
function render() {
  const list = document.getElementById("list"); list.innerHTML = "";
  ROWS.forEach((r, i) => {
    const e = entry(r);
    const card = document.createElement("div");
    card.className = "card" + (complete(e) ? " done" : "");
    card.innerHTML = '<div class="num">' + (i + 1) + " / " + ROWS.length + "</div>";
    const s = document.createElement("div"); s.className = "sentence"; s.textContent = r.sentence;
    card.appendChild(s);
    if (!e.none) e.mentions.forEach((m, j) => {
      const row = document.createElement("div"); row.className = "mention";
      const c = document.createElement("select"); opt(c, "", "— claim —", m.claim);
      for (const [id, text] of Object.entries(CLAIMS)) opt(c, id, id + " · " + text, m.claim);
      c.onchange = () => { m.claim = c.value; save(); update(card, e); };
      const a = document.createElement("select"); opt(a, "", "— attribution —", m.attr);
      ATTRS.forEach(x => opt(a, x, x, m.attr));
      a.onchange = () => { m.attr = a.value; save(); update(card, e); };
      const del = document.createElement("button"); del.textContent = "Remove";
      del.onclick = () => { e.mentions.splice(j, 1); save(); render(); };
      row.append(c, a, del); card.appendChild(row);
    });
    const actions = document.createElement("div"); actions.className = "row-actions";
    if (!e.none) {
      const add = document.createElement("button"); add.textContent = "+ Add claim";
      add.onclick = () => { e.mentions.push({ claim: "", attr: "" }); save(); render(); };
      actions.appendChild(add);
    }
    const lab = document.createElement("label"); lab.className = "none";
    const cb = document.createElement("input"); cb.type = "checkbox"; cb.checked = e.none;
    cb.onchange = () => { e.none = cb.checked; if (e.none) e.mentions = []; save(); render(); };
    lab.append(cb, document.createTextNode("none (asserts nothing on the list)"));
    actions.appendChild(lab);
    card.appendChild(actions);
    list.appendChild(card);
  });
  progress();
}
function update(card, e) { card.className = "card" + (complete(e) ? " done" : ""); progress(); }
function progress() {
  const n = ROWS.filter(r => complete(entry(r))).length;
  document.getElementById("progress").textContent = n + " of " + ROWS.length + " labeled";
}
function cell(v) { return /[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; }
document.getElementById("export").onclick = () => {
  const missing = ROWS.map((r, i) => complete(entry(r)) ? null : i + 1).filter(x => x);
  if (missing.length && !confirm(missing.length + " sentences are unlabeled or incomplete (e.g. #" + missing.slice(0, 5).join(", #") + "). Export anyway?")) return;
  const lines = [["item", "variant", "index", "sentence", COL].map(cell).join(",")];
  ROWS.forEach(r => {
    const e = entry(r);
    const v = e.none ? "none" : e.mentions.filter(m => m.claim && m.attr).map(m => m.claim + ":" + m.attr).join("; ");
    lines.push([r.item, r.variant, r.index, r.sentence, v].map(cell).join(","));
  });
  const blob = new Blob([lines.join("\r\n") + "\r\n"], { type: "text/csv;charset=utf-8" });
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob);
  a.download = "stage2b_j2_labels.csv"; a.click();
};
render();
</script>
</body>
</html>
"""

if __name__ == "__main__":
    raise SystemExit(main())
