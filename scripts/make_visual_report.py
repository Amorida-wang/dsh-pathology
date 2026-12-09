"""把 runs/<session>/<analysis> 的算法产物渲染成单文件 HTML 可视化页。

用法:
    python scripts/make_visual_report.py --run-dir runs/verify/analysis-1

页面内容全部来自 result.json / report.md / comparison.png，不联网、不依赖外部 CDN。
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import pathlib

CSS = r"""
:root {
  --bg: #f4f6fb;
  --card: #ffffff;
  --ink: #1f2937;
  --muted: #6b7280;
  --line: #e5e7eb;
  --sota: #2563eb;
  --our: #d97706;
  --accent: #0f766e;
  --warn-bg: #fffbeb;
  --warn-line: #f59e0b;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--ink);
  font-family: "Microsoft YaHei", "PingFang SC", -apple-system, "Segoe UI", sans-serif;
  line-height: 1.6;
}
.wrap { max-width: 1120px; margin: 0 auto; padding: 28px 20px 56px; }
h1 { font-size: 26px; margin: 0 0 6px; }
h2 { font-size: 18px; margin: 0 0 14px; padding-left: 10px; border-left: 4px solid var(--accent); }
h3 { font-size: 15px; margin: 18px 0 6px; }
.sub { color: var(--muted); font-size: 13px; margin-bottom: 22px; }
.card {
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 12px;
  padding: 18px 20px;
  margin-bottom: 18px;
  box-shadow: 0 1px 3px rgba(16, 24, 40, .04);
}
.flow { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 10px 0 14px; }
.chip {
  background: #eef2ff; color: #1e3a8a; border-radius: 8px;
  padding: 6px 10px; font-size: 12px; font-family: Consolas, monospace;
}
.chip.warn { background: var(--warn-bg); color: #92400e; }
.arrow { color: var(--muted); }
pre {
  background: #111827; color: #e5e7eb; border-radius: 8px;
  padding: 14px 16px; overflow-x: auto; font-size: 12px; line-height: 1.5;
}
code { font-family: Consolas, monospace; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th, td { padding: 8px 10px; border-bottom: 1px solid var(--line); text-align: right; }
th:first-child, td:first-child { text-align: left; }
thead th { background: #f8fafc; color: #374151; }
.sota { color: var(--sota); }
.our { color: var(--our); }
.up { color: #b91c1c; }
.down { color: #1d4ed8; }
.metric { margin-bottom: 12px; }
.metric-head { display: flex; justify-content: space-between; font-size: 12px; margin-bottom: 4px; }
.track { height: 7px; background: #eef2f7; border-radius: 4px; margin-bottom: 3px; overflow: hidden; }
.fill { height: 100%; border-radius: 4px; }
.fill.sota { background: var(--sota); }
.fill.our { background: var(--our); }
.fill.third { background: var(--accent); }
.grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
.grid.three { grid-template-columns: repeat(3, minmax(0, 1fr)); }
@media (max-width: 900px) { .grid, .grid.three { grid-template-columns: 1fr; } }
.method { border: 1px solid var(--line); border-radius: 10px; padding: 14px; }
.method.sota-box { border-top: 3px solid var(--sota); }
.method.our-box { border-top: 3px solid var(--our); }
.method.third-box { border-top: 3px solid var(--accent); }
.kv { display: flex; justify-content: space-between; font-size: 13px; padding: 3px 0; }
.kv span:last-child { font-weight: 600; }
figure { margin: 0; }
figure img { width: 100%; border: 1px solid var(--line); border-radius: 8px; display: block; }
figcaption { color: var(--muted); font-size: 12px; margin-top: 8px; }
blockquote {
  margin: 10px 0; padding: 8px 12px;
  background: var(--warn-bg); border-left: 4px solid var(--warn-line);
  border-radius: 4px; color: #78350f;
}
#report-rendered li { margin-left: 18px; }
#report-rendered code { background: #f3f4f6; padding: 1px 4px; border-radius: 3px; }
.note { font-size: 12px; color: var(--muted); }
.footer { text-align: center; color: var(--muted); font-size: 12px; margin-top: 26px; }
"""

MD_RENDER_JS = r"""
<script>
(function () {
  const src = document.getElementById('report-md-source');
  const dest = document.getElementById('report-rendered');
  if (!src || !dest) return;
  function inline(s) {
    return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
      .replace(/`([^`]+)`/g, '<code>$1</code>');
  }
  function render(md) {
    const lines = md.split(/\r?\n/), out = [];
    let i = 0, list = false;
    const closeList = () => { if (list) { out.push('</ul>'); list = false; } };
    while (i < lines.length) {
      const line = lines[i];
      if (/^\s*$/.test(line)) { closeList(); i++; continue; }
      if (line.startsWith('|')) {
        closeList();
        const rows = [];
        while (i < lines.length && lines[i].startsWith('|')) {
          rows.push(lines[i].trim().replace(/^\||\|$/g, '').split('|').map(x => x.trim()));
          i++;
        }
        if (rows.length >= 2) {
          const body = rows.slice(1).filter(r => !r.every(c => /^[-: ]+$/.test(c)));
          out.push('<table><thead><tr>' + rows[0].map(c => '<th>' + inline(c) + '</th>').join('') + '</tr></thead><tbody>');
          body.forEach(r => out.push('<tr>' + r.map(c => '<td>' + inline(c) + '</td>').join('') + '</tr>'));
          out.push('</tbody></table>');
        }
        continue;
      }
      if (line.startsWith('## ')) { closeList(); out.push('<h3>' + inline(line.slice(3)) + '</h3>'); i++; continue; }
      if (line.startsWith('# ')) { closeList(); out.push('<h2>' + inline(line.slice(2)) + '</h2>'); i++; continue; }
      if (line.startsWith('> ')) { closeList(); out.push('<blockquote>' + inline(line.slice(2)) + '</blockquote>'); i++; continue; }
      if (line.startsWith('- ')) {
        if (!list) { out.push('<ul>'); list = true; }
        out.push('<li>' + inline(line.slice(2)) + '</li>'); i++; continue;
      }
      closeList(); out.push('<p>' + inline(line) + '</p>'); i++;
    }
    closeList();
    return out.join('\n');
  }
  dest.innerHTML = render(src.textContent);
})();
</script>
"""

JS_SNIPPET = """const artifact = evt.artifacts.find(a => a.kind === 'report');
const url = `/api/artifacts/${sessionId}/${analysisId}/report/${artifact.path}`;
const markdown = await (await fetch(url)).text();
renderMarkdown(markdown);   // 客户端渲染，不读取 reportMarkdown / assistant/text"""


def _load(path: pathlib.Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _num(value, digits: int = 4) -> str:
    if value is None:
        return "—"
    if isinstance(value, (int, float)):
        return f"{value:.{digits}f}" if digits else str(value)
    return str(value)


def _delta(ours, sota, digits: int = 4) -> str:
    if not isinstance(ours, (int, float)) or not isinstance(sota, (int, float)):
        return "—"
    d = ours - sota
    cls = "up" if d > 0 else ("down" if d < 0 else "")
    fmt = f"{d:+.{digits}f}" if digits else f"{d:+d}"
    return f'<span class="{cls}">{fmt}</span>'


def _bar(label: str, series: list[tuple[str, str, float]]) -> str:
    legend = " · ".join(
        f'<span class="{css}">{name} {value:.4f}</span>' for css, name, value in series
    )
    tracks = "".join(
        f'<div class="track"><div class="fill {css}" style="width:{pct:.1f}%"></div></div>'
        for css, _name, value in series
        for pct in [max(0.0, min(100.0, float(value) * 100))]
    )
    return f'<div class="metric"><div class="metric-head"><span>{label}</span><span>{legend}</span></div>{tracks}</div>'


def build_html(run_dir: pathlib.Path) -> str:
    session_id = run_dir.parent.name
    analysis_id = run_dir.name
    sample = json.loads((run_dir / "analysis.json").read_text(encoding="utf-8")).get("sampleId", "")

    sota = _load(run_dir / "stardist/result.json")["metrics"]
    our = _load(run_dir / "sam/result.json")["metrics"]
    es = _load(run_dir / "stardist/evaluate_gt/result.json")["metrics"]
    eo = _load(run_dir / "sam/evaluate_gt/result.json")["metrics"]
    ms = _load(run_dir / "stardist/measure/result.json")["metrics"]
    mo = _load(run_dir / "sam/measure/result.json")["metrics"]
    qs = _load(run_dir / "stardist/qc/result.json")["metrics"]
    qo = _load(run_dir / "sam/qc/result.json")["metrics"]
    cmp = _load(run_dir / "compare/result.json")["metrics"]

    # 第三方法（Cellpose）可选：目录齐备才渲染第三列与第五联图。
    third_dir = run_dir / "cellpose"
    has_third = (third_dir / "result.json").is_file() and (
        third_dir / "evaluate_gt/result.json"
    ).is_file()
    if has_third:
        third = _load(third_dir / "result.json")["metrics"]
        et = _load(third_dir / "evaluate_gt/result.json")["metrics"]
        mt = _load(third_dir / "measure/result.json")["metrics"]
        qt = _load(third_dir / "qc/result.json")["metrics"]

    report_path = run_dir / "report/artifacts/report.md"
    report_md = report_path.read_text(encoding="utf-8").replace("</", "<\\/")
    image_uri = "data:image/png;base64," + base64.b64encode(
        (run_dir / "comparison.png").read_bytes()
    ).decode("ascii")

    rows = [
        ("Dice (vs GT)", es["dice"], eo["dice"], 4),
        ("IoU (vs GT)", es["iou"], eo["iou"], 4),
        ("Precision (vs GT)", es["precision"], eo["precision"], 4),
        ("Recall (vs GT)", es["recall"], eo["recall"], 4),
        ("细胞核数", sota["nucleiCount"], our["nucleiCount"], 0),
        ("前景占比", sota["foregroundRatio"], our["foregroundRatio"], 4),
        ("平均面积 (px)", ms["areaMean"], mo["areaMean"], 1),
    ]
    eval_keys = {
        "Dice (vs GT)": "dice",
        "IoU (vs GT)": "iou",
        "Precision (vs GT)": "precision",
        "Recall (vs GT)": "recall",
        "细胞核数": "nucleiCount",
        "前景占比": "foregroundRatio",
        "平均面积 (px)": "areaMean",
    }
    # 每个方法一组 (segment metrics, evaluate metrics, measure metrics)
    metrics_groups = [(sota, es, ms), (our, eo, mo)]
    if has_third:
        metrics_groups.append((third, et, mt))
    labels = ["StarDist (SOTA)", "SAM (Our)"] + (["Cellpose (Third)"] if has_third else [])

    headers = ["指标"] + labels + ["差值 (Our-SOTA)"]
    table_rows = ""
    for name, sv, _ov, d in rows:
        key = eval_keys[name]
        cells = ""
        for seg, ev, meas in metrics_groups:
            value = seg[key] if key in ("nucleiCount", "foregroundRatio") else (
                meas[key] if key == "areaMean" else ev[key]
            )
            cells += f"<td>{_num(value, d)}</td>"
        table_rows += f"<tr><td>{name}</td>{cells}<td>{_delta(_ov, sv, d)}</td></tr>"
    head_cells = "".join(f"<th>{h}</th>" for h in headers)

    bars = ""
    for name in list(eval_keys)[:4]:
        key = eval_keys[name]
        series = [
            (css, label, ev[key])
            for css, label, (_seg, ev, _meas) in zip(
                ["sota", "our"] + (["third"] if has_third else []),
                ["SOTA", "Our"] + (["Cellpose"] if has_third else []),
                metrics_groups,
            )
        ]
        bars += _bar(name, series)

    def method_card(css: str, title: str, m: dict, mm: dict, q: dict, e: dict) -> str:
        return (
            f'<div class="method {css}"><h3>{title}</h3>'
            f'<div class="kv"><span>Dice / IoU</span><span>{_num(e["dice"])} / {_num(e["iou"])}</span></div>'
            f'<div class="kv"><span>核数</span><span>{m["nucleiCount"]}</span></div>'
            f'<div class="kv"><span>前景占比</span><span>{_num(m["foregroundRatio"])}</span></div>'
            f'<div class="kv"><span>平均面积</span><span>{_num(mm["areaMean"], 1)} px</span></div>'
            f'<div class="kv"><span>QC</span><span>{"通过" if q["passed"] else "未通过"}</span></div>'
            "</div>"
        )

    snippet = html.escape(JS_SNIPPET)
    url = f"/api/artifacts/{session_id}/{analysis_id}/report/artifacts/report.md"

    head = (
        "<!DOCTYPE html>\n<html lang=\"zh-CN\">\n<head>\n<meta charset=\"utf-8\">\n"
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>病理分割结果可视化 · {sample}</title>\n<style>{CSS}</style>\n</head>\n<body>"
    )
    flow = (
        '<div class="card"><h2>报告怎么可视化（按 API 契约）</h2>'
        '<div class="flow">'
        '<span class="chip">report.py 写文件</span><span class="arrow">→</span>'
        '<span class="chip">result.json.artifacts[kind=report]</span><span class="arrow">→</span>'
        f'<span class="chip">{html.escape(url)}</span><span class="arrow">→</span>'
        '<span class="chip">客户端 Markdown 渲染</span>'
        "</div>"
        f"<pre>{snippet}</pre>"
        '<p class="note">不走事件字段：不用 reportMarkdown，也不把 assistant/text 当报告正文；'
        "tool/result 只带 artifacts 数组，取 kind == report 那项的 path 拼 URL。</p></div>"
    )
    note = (
        f'Our 相对 SOTA：Dice {_delta(eo["dice"], es["dice"])}、'
        f'IoU {_delta(eo["iou"], es["iou"])}、Recall {_delta(eo["recall"], es["recall"])}、'
        f'Precision {_delta(eo["precision"], es["precision"])}、'
        f'前景占比 {_delta(our["foregroundRatio"], sota["foregroundRatio"])}。'
    )
    if has_third:
        note += (
            f' Cellpose 相对 SOTA：Dice {_delta(et["dice"], es["dice"])}、'
            f'IoU {_delta(et["iou"], es["iou"])}。'
        )
    note += f' Our 与 SOTA 前景一致性 Dice={_num(cmp["dice"])} / IoU={_num(cmp["iou"])}。'
    metrics = (
        f'<div class="card"><h2>{len(metrics_groups)} 种算法的结果如何体现</h2>'
        f'<table><thead><tr>{head_cells}</tr></thead><tbody>{table_rows}</tbody></table>'
        f'<h3>对 GT 的四项二值指标</h3>{bars}'
        f'<p class="note">{note}</p></div>'
    )
    cards = (
        method_card("sota-box", "StarDist · SOTA 基线", sota, ms, qs, es)
        + method_card("our-box", "SAM · Our 方法", our, mo, qo, eo)
    )
    caption = "原图 → GT 叠加 → StarDist 前景叠加 → SAM 前景叠加。"
    if has_third:
        cards += method_card("third-box", "Cellpose · 第三方法", third, mt, qt, et)
        caption = "原图 → GT 叠加 → StarDist → SAM → Cellpose 前景叠加。"
    methods = (
        '<div class="card"><h2>方法与可视化对照</h2>'
        f'<div class="grid{" three" if has_third else ""}">{cards}</div>'
        '<figure style="margin-top:16px">'
        f'<img alt="多方法对比图" src="{image_uri}">'
        f"<figcaption>对比图：{caption}肉眼核查边界与漏检/过检时，以该图为证据，不只看单一数字。</figcaption></figure></div>"
    )
    report = (
        '<div class="card"><h2>报告正文（来自 artifact 文件）</h2>'
        f'<script type="text/plain" id="report-md-source">{report_md}</script>'
        '<div id="report-rendered"></div></div>'
    )
    footer = (
        f'<div class="footer">数据源：runs/{session_id}/{analysis_id} ｜ '
        "契约：docs/api-contract.md v1.0 ｜ 生成脚本：scripts/make_visual_report.py</div>"
    )
    return head + '<div class="wrap">' + flow + metrics + methods + report + footer + "</div>" + MD_RENDER_JS + "</body></html>\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", required=True, help="例如 runs/verify/analysis-1")
    parser.add_argument("--out", default=None, help="输出 HTML，默认 <run-dir>/visualization.html")
    args = parser.parse_args()

    root = pathlib.Path(__file__).resolve().parents[1]
    run_dir = pathlib.Path(args.run_dir)
    if not run_dir.is_absolute():
        run_dir = root / run_dir
    out = pathlib.Path(args.out) if args.out else run_dir / "visualization.html"
    if not out.is_absolute():
        out = root / out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build_html(run_dir), encoding="utf-8")
    print(f"[visual] 写入 {out} ({out.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
