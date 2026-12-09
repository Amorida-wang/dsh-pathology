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

function subscribe(id) {
  const source = new EventSource(`/api/sessions/${id}/events`);
  source.addEventListener("analysis/start", () => log("analysis-1 开始"));
  source.addEventListener("tool/call", (event) => {
    const data = JSON.parse(event.data);
    log(`调用 ${data.tool}`);
  });
  source.addEventListener("tool/result", (event) => {
    const data = JSON.parse(event.data);
    log(`${data.tool} 完成 (${data.durationMs} ms)`);
  });
  source.addEventListener("assistant/text", (event) => {
    const data = JSON.parse(event.data);
    els.report.textContent = data.text;
  });
  source.addEventListener("session/end", () => {
    setStatus("已完成", "done");
    log("会话结束");
    source.close();
  });
  source.onerror = () => source.close();
}

els.select.addEventListener("change", async () => {
  const sample = (await (await fetch("/api/samples")).json()).find((s) => s.id === els.select.value);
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
  setStatus("运行中", "running");
  els.log.innerHTML = "";
  const response = await fetch("/api/task", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ prompt: els.prompt.value, sampleId: currentSample?.id }),
  });
  const data = await response.json();
  sessionId = data.sessionId;
  log(`会话 ${sessionId} 已创建 (${data.status})`);
  subscribe(sessionId);
});

document.getElementById("zoom-in").onclick = () => viewer.zoom(1.2);
document.getElementById("zoom-out").onclick = () => viewer.zoom(0.8);
document.getElementById("reset").onclick = () => viewer.fit();

window.addEventListener("resize", () => viewer.resize());
loadSamples().then(() => viewer.resize()).catch((error) => log("加载样本失败: " + error));