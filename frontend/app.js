const viewer = new ImageViewer(document.getElementById("viewer"));

const els = {
  select: document.getElementById("sample-select"),
  prompt: document.getElementById("prompt"),
  run: document.getElementById("run"),
  status: document.getElementById("status"),
  log: document.getElementById("log"),
  mask: document.getElementById("toggle-mask"),
  dice: document.getElementById("m-dice"),
  iou: document.getElementById("m-iou"),
  count: document.getElementById("m-count"),
  ratio: document.getElementById("m-ratio"),
  report: document.getElementById("report"),
};

let currentSample = null;
let sessionId = null;
let pollTimer = null;
let lastAgentText = '';

function log(message) {
  const item = document.createElement("li");
  item.textContent = message;
  els.log.prepend(item);
}

function setStatus(text, state) {
  els.status.textContent = text;
  els.status.className = "status" + (state ? " " + state : "");
}

function loadImage(url) {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = reject;
    image.src = url;
  });
}

function renderMetrics(metrics) {
  if (!metrics) return;
  if (metrics.dice !== undefined) els.dice.textContent = Number(metrics.dice).toFixed(4);
  if (metrics.iou !== undefined) els.iou.textContent = Number(metrics.iou).toFixed(4);
  if (metrics.nucleiCount !== undefined) els.count.textContent = metrics.nucleiCount;
  if (metrics.foregroundRatio !== undefined) {
    els.ratio.textContent = (Number(metrics.foregroundRatio) * 100).toFixed(2) + "%";
  }
}

async function showSample(sample) {
  currentSample = sample;
  viewer.setMask(null);
  els.mask.checked = false;
  const image = await loadImage(`/api/samples/${sample.id}/image`);
  viewer.setImage(image);
  els.report.textContent = "运行后在这里显示报告。";
  for (const key of ["dice", "iou", "count", "ratio"]) els[key].textContent = "—";
}

async function loadSamples() {
  const response = await fetch("/api/samples");
  if (!response.ok) throw new Error(`/api/samples ${response.status}`);
  const samples = await response.json();
  els.select.innerHTML = "";
  for (const sample of samples) {
    const option = document.createElement("option");
    option.value = sample.id;
    option.textContent = sample.id;
    els.select.append(option);
  }
  if (samples.length) await showSample(samples[0]);
}

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
}

function escapeHtml(text) {
  return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function inline(text) {
  return text
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/`(.+?)`/g, "<code>$1</code>");
}

function renderMarkdown(markdown) {
  const lines = escapeHtml(markdown).split(/\r?\n/);
  const out = [];
  let table = null;
  let inList = false;
  const closeTable = () => {
    if (table) {
      out.push("<table>" + table.join("") + "</table>");
      table = null;
    }
  };
  const closeList = () => {
    if (inList) {
      out.push("</ul>");
      inList = false;
    }
  };

  for (const raw of lines) {
    const line = raw.trim();
    if (!line) {
      closeTable();
      closeList();
      continue;
    }

    if (line.startsWith("|") && line.endsWith("|")) {
      const cells = line.slice(1, -1).split("|").map((cell) => cell.trim());
      if (cells.every((cell) => /^:?-{2,}:?$/.test(cell))) continue;
      if (!table) {
        table = [];
        table.push("<tr>" + cells.map((c) => `<th>${inline(c)}</th>`).join("") + "</tr>");
      } else {
        table.push("<tr>" + cells.map((c) => `<td>${inline(c)}</td>`).join("") + "</tr>");
      }
      continue;
    }
    closeTable();

    const heading = line.match(/^(#{1,6})\s+(.*)$/);
    if (heading) {
      closeList();
      const level = heading[1].length;
      out.push(`<h${level}>${inline(heading[2])}</h${level}>`);
      continue;
    }

    const item = line.match(/^[-*]\s+(.*)$/);
    if (item) {
      if (!inList) {
        out.push("<ul>");
        inList = true;
      }
      out.push(`<li>${inline(item[1])}</li>`);
      continue;
    }
    closeList();
    out.push(`<p>${inline(line)}</p>`);
  }

  closeTable();
  closeList();
  return out.join("\n");
}

async function loadNotes(id) {
  try {
    const response = await fetch(`/api/sessions/${id}/notes`);
    if (!response.ok) return "";
    const data = await response.json();
    return data.notes || "";
  } catch (error) {
    return "";
  }
}

async function loadReport(id) {
  els.report.textContent = "加载报告…";
  try {
    const response = await fetch(`/api/artifacts/${id}/analysis-1/report/artifacts/report.md`);
    if (!response.ok) {
      els.report.textContent = "报告不存在（report.md 未生成）";
      return;
    }
    const reportText = await response.text();
    const notes = await loadNotes(id);
    const combined = notes
      ? `## 分析（由 agent 撰写）\n\n${notes}\n\n---\n\n${reportText}`
      : reportText;
    els.report.innerHTML = renderMarkdown(combined);
    return true;
  } catch (error) {
    els.report.textContent = "报告读取失败: " + error.message;
  }
  return false;
}

async function refreshSession() {
  const response = await fetch(`/api/sessions/${sessionId}`);
  const data = await response.json();
  renderMetrics(data.metrics);
  if (data.status === "completed") {
    stopPolling();
    setStatus("已完成", "done");
    log("分析完成");
    const hasReport = await loadReport(sessionId);
    if (!hasReport) {
      els.report.textContent = lastAgentText || "完成，但没有生成 report.md";
    }
  } else if (data.status === "failed") {
    stopPolling();
    setStatus("失败", "");
    log("失败: " + (data.error || "未知错误"));
    els.report.textContent = "运行失败：" + (data.error || "未知错误");
  }
}

function subscribe(id) {
  const source = new EventSource(`/api/sessions/${id}/events`);
  source.addEventListener("tool/call", (event) => {
    const data = JSON.parse(event.data);
    log(`调用 ${data.tool}`);
  });
  source.addEventListener("tool/result", (event) => {
    const data = JSON.parse(event.data);
    const suffix = data.ok ? `${data.durationMs} ms` : "失败";
    log(`${data.tool} 完成 (${suffix})`);
    if (data.metrics) renderMetrics(data.metrics);
  });
  source.addEventListener("agent/log", (event) => {
    const data = JSON.parse(event.data);
    log(data.line);
  });
  source.addEventListener("agent/text", (event) => {
    const data = JSON.parse(event.data);
    lastAgentText = data.text || "";
  });
  source.addEventListener("session/end", () => {
    refreshSession().catch(() => {});
    source.close();
  });
  source.onerror = () => source.close();
}

els.select.addEventListener("change", async () => {
  const samples = await (await fetch("/api/samples")).json();
  const sample = samples.find((s) => s.id === els.select.value);
  if (sample) await showSample(sample);
});

els.mask.addEventListener("change", async () => {
  if (!els.mask.checked) {
    viewer.showMask = false;
    viewer.draw();
    return;
  }
  if (!currentSample) return;
  const mask = await loadImage(`/api/samples/${currentSample.id}/image?overlay=mask`);
  viewer.setMask(mask);
  viewer.showMask = true;
  viewer.draw();
});

els.run.addEventListener("click", async () => {
  if (!currentSample) return;
  stopPolling();
  setStatus("运行中", "running");
  els.log.innerHTML = "";
  for (const key of ["dice", "iou", "count", "ratio"]) els[key].textContent = "—";
  els.report.textContent = "分析中…";

  try {
    const response = await fetch("/api/task", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ prompt: els.prompt.value, sampleId: currentSample.id }),
    });
    if (!response.ok) throw new Error(`/api/task ${response.status}`);
    const data = await response.json();
    sessionId = data.sessionId;
    if (data.fallback) {
      setStatus("快速模式", "running");
      log("未配置 DEEPSEEK_API_KEY，已使用快速模式（无模型参与）");
    }
    log(`会话 ${sessionId} 已创建 (${data.status})`);
    subscribe(sessionId);
    pollTimer = setInterval(() => refreshSession().catch(() => {}), 1500);
  } catch (error) {
    setStatus("启动失败", "");
    log("启动失败: " + error.message);
  }
});

document.getElementById("zoom-in").onclick = () => viewer.zoom(1.2);
document.getElementById("zoom-out").onclick = () => viewer.zoom(0.8);
document.getElementById("reset").onclick = () => viewer.fit();

window.addEventListener("resize", () => viewer.resize());
loadSamples()
  .then(() => viewer.resize())
  .catch((error) => {
    setStatus("后端未连接", "");
    log("加载样本失败: " + error.message + "（请确认 uvicorn 已启动）");
  });

// --- draggable column widths -------------------------------------------------
const layoutEl = document.querySelector(".layout");
const savedLayout = JSON.parse(localStorage.getItem("dsh-layout") || "{}");
if (savedLayout.left) layoutEl.style.setProperty("--left", savedLayout.left + "px");
if (savedLayout.right) layoutEl.style.setProperty("--right", savedLayout.right + "px");

document.querySelectorAll(".resizer").forEach((handle) => {
  handle.addEventListener("pointerdown", (event) => {
    event.preventDefault();
    const side = handle.dataset.side;
    const startX = event.clientX;
    const panel = document.getElementById(side === "left" ? "panel-left" : "panel-right");
    const startWidth = panel.getBoundingClientRect().width;
    document.body.classList.add("resizing");

    const onMove = (moveEvent) => {
      const delta = moveEvent.clientX - startX;
      const raw = side === "left" ? startWidth + delta : startWidth - delta;
      const width = Math.max(220, Math.min(raw, window.innerWidth - 460));
      layoutEl.style.setProperty(side === "left" ? "--left" : "--right", width + "px");
      viewer.resize();
    };
    const onUp = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      document.body.classList.remove("resizing");
      localStorage.setItem("dsh-layout", JSON.stringify({
        left: Math.round(document.getElementById("panel-left").getBoundingClientRect().width),
        right: Math.round(document.getElementById("panel-right").getBoundingClientRect().width),
      }));
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  });
});