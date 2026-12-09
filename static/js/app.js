const state = {
  file: null,
  previewUrl: null,
  resultUrl: null,
  busy: false,
  baseId: null,
  liveReady: false,
  adjustTimer: null,
  adjustController: null,
  adjustSequence: 0,
};

const elements = {
  fileInput: document.querySelector("#fileInput"),
  dropZone: document.querySelector("#dropZone"),
  uploadEmpty: document.querySelector("#uploadEmpty"),
  uploadPreview: document.querySelector("#uploadPreview"),
  sourceThumb: document.querySelector("#sourceThumb"),
  fileName: document.querySelector("#fileName"),
  fileMeta: document.querySelector("#fileMeta"),
  processButton: document.querySelector("#processButton"),
  processingOverlay: document.querySelector("#processingOverlay"),
  processingTitle: document.querySelector("#processingTitle"),
  processingMessage: document.querySelector("#processingMessage"),
  processingProgressBar: document.querySelector("#processingProgressBar"),
  processingProgressLabel: document.querySelector("#processingProgressLabel"),
  processingElapsed: document.querySelector("#processingElapsed"),
  compareFrame: document.querySelector("#compareFrame"),
  emptyPreview: document.querySelector("#emptyPreview"),
  comparison: document.querySelector("#comparison"),
  beforeImage: document.querySelector("#beforeImage"),
  afterImage: document.querySelector("#afterImage"),
  afterClip: document.querySelector("#afterClip"),
  compareSlider: document.querySelector("#compareSlider"),
  compareDivider: document.querySelector("#compareDivider"),
  compareLegend: document.querySelector("#compareLegend"),
  livePreviewBadge: document.querySelector("#livePreviewBadge"),
  liveUpdateIndicator: document.querySelector("#liveUpdateIndicator"),
  resultSummary: document.querySelector("#resultSummary"),
  downloadButton: document.querySelector("#downloadButton"),
  resetButton: document.querySelector("#resetButton"),
  metrics: document.querySelector("#metrics"),
  metricTime: document.querySelector("#metricTime"),
  metricBefore: document.querySelector("#metricBefore"),
  metricAfter: document.querySelector("#metricAfter"),
  metricSaturation: document.querySelector("#metricSaturation"),
  metricResolution: document.querySelector("#metricResolution"),
  resultCaption: document.querySelector("#resultCaption"),
  modelStatus: document.querySelector("#modelStatus"),
  modelTag: document.querySelector("#modelTag"),
  advancedToggle: document.querySelector("#advancedToggle"),
  advancedControls: document.querySelector("#advancedControls"),
  resetParams: document.querySelector("#resetParams"),
  denoise: document.querySelector("#denoise"),
  toast: document.querySelector("#toast"),
  toastMessage: document.querySelector("#toastMessage"),
  toastClose: document.querySelector("#toastClose"),
};

const sliders = {
  strength: { input: document.querySelector("#strength"), output: document.querySelector("#strengthValue"), default: 92 },
  saturation: { input: document.querySelector("#saturation"), output: document.querySelector("#saturationValue"), default: 105 },
  warmth: { input: document.querySelector("#warmth"), output: document.querySelector("#warmthValue"), default: 0 },
  contrast: { input: document.querySelector("#contrast"), output: document.querySelector("#contrastValue"), default: 25 },
  sharpen: { input: document.querySelector("#sharpen"), output: document.querySelector("#sharpenValue"), default: 30 },
};

let toastTimer = null;
let processingMessages = [];
let processingTimer = null;
let processingClock = null;
let processingPulse = null;
let processingStartedAt = 0;
let currentProgress = 0;

function formatBytes(bytes) {
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function updateSlider(input) {
  const min = Number(input.min);
  const max = Number(input.max);
  const value = Number(input.value);
  const progress = ((value - min) / (max - min)) * 100;
  input.style.setProperty("--range-progress", `${progress}%`);
}

function syncSlider(name) {
  const item = sliders[name];
  item.output.value = item.input.value;
  updateSlider(item.input);
}

Object.entries(sliders).forEach(([name, item]) => {
  item.input.addEventListener("input", () => {
    syncSlider(name);
    scheduleLivePreview();
  });
  syncSlider(name);
});

function showToast(message, duration = 4200) {
  clearTimeout(toastTimer);
  elements.toastMessage.textContent = message;
  elements.toast.hidden = false;
  if (duration) {
    toastTimer = setTimeout(() => {
      elements.toast.hidden = true;
    }, duration);
  }
}

elements.toastClose.addEventListener("click", () => {
  elements.toast.hidden = true;
});

function clearResult() {
  clearTimeout(state.adjustTimer);
  state.adjustTimer = null;
  if (state.adjustController) {
    state.adjustController.abort();
    state.adjustController = null;
  }
  state.adjustSequence += 1;
  state.baseId = null;
  state.liveReady = false;
  state.resultUrl = null;
  elements.resultSummary.hidden = true;
  elements.metrics.hidden = true;
  elements.compareLegend.hidden = true;
  elements.livePreviewBadge.hidden = true;
  elements.livePreviewBadge.classList.remove("is-updating");
  elements.liveUpdateIndicator.hidden = true;
  elements.afterImage.removeAttribute("src");
}

function setFile(file) {
  if (!file) return;
  if (!file.type.startsWith("image/")) {
    showToast("请选择 JPG、PNG、WebP 或 BMP 图片");
    return;
  }
  if (file.size > 20 * 1024 * 1024) {
    showToast("图片不能超过 20 MB");
    return;
  }

  if (state.previewUrl) URL.revokeObjectURL(state.previewUrl);
  clearResult();

  state.file = file;
  state.previewUrl = URL.createObjectURL(file);
  elements.sourceThumb.src = state.previewUrl;
  elements.beforeImage.src = state.previewUrl;
  elements.fileName.textContent = file.name;
  elements.fileMeta.textContent = `${formatBytes(file.size)} · 已准备`;
  elements.uploadEmpty.hidden = true;
  elements.uploadPreview.hidden = false;
  elements.emptyPreview.hidden = true;
  elements.comparison.hidden = false;
  elements.compareFrame.classList.remove("is-empty");
  elements.afterClip.style.display = "none";
  elements.compareDivider.style.display = "none";
  elements.compareSlider.disabled = true;
  elements.compareLegend.hidden = true;
  resetComparePosition();
}

function setCompareSplit(value) {
  const clamped = Math.max(0, Math.min(100, Number(value)));
  elements.compareSlider.value = clamped;
  elements.comparison.style.setProperty("--split", `${clamped}%`);
  elements.comparison.classList.toggle("at-left", clamped <= 0.5);
  elements.comparison.classList.toggle("at-right", clamped >= 99.5);
}

function resetComparePosition() {
  setCompareSplit(50);
}

function loadSample(button) {
  if (state.busy) return;
  const source = button.dataset.src;
  const name = button.dataset.name || "sample.jpg";
  button.disabled = true;
  fetch(source)
    .then((response) => {
      if (!response.ok) throw new Error("示例图片加载失败");
      return response.blob();
    })
    .then((blob) => {
      const file = new File([blob], name, { type: blob.type || "image/jpeg" });
      setFile(file);
    })
    .catch((error) => showToast(error.message))
    .finally(() => {
      button.disabled = false;
    });
}

document.querySelectorAll(".sample-card").forEach((button) => {
  button.addEventListener("click", () => loadSample(button));
});

elements.fileInput.addEventListener("change", () => {
  setFile(elements.fileInput.files[0]);
  elements.fileInput.value = "";
});

["dragenter", "dragover"].forEach((eventName) => {
  elements.dropZone.addEventListener(eventName, (event) => {
    event.preventDefault();
    elements.dropZone.classList.add("is-dragging");
  });
});

["dragleave", "drop"].forEach((eventName) => {
  elements.dropZone.addEventListener(eventName, (event) => {
    event.preventDefault();
    elements.dropZone.classList.remove("is-dragging");
  });
});

elements.dropZone.addEventListener("drop", (event) => {
  setFile(event.dataTransfer.files[0]);
});

elements.compareSlider.addEventListener("input", () => {
  setCompareSplit(elements.compareSlider.value);
});

function moveCompareFromPointer(event) {
  if (elements.compareSlider.disabled) return;
  const rect = elements.comparison.getBoundingClientRect();
  let ratio = ((event.clientX - rect.left) / rect.width) * 100;
  if (ratio <= 1.25) ratio = 0;
  if (ratio >= 98.75) ratio = 100;
  setCompareSplit(ratio);
}

elements.comparison.addEventListener("pointerdown", (event) => {
  if (event.button !== 0 || elements.compareSlider.disabled) return;
  elements.comparison.classList.add("is-dragging");
  elements.comparison.setPointerCapture(event.pointerId);
  moveCompareFromPointer(event);
  event.preventDefault();
});

elements.comparison.addEventListener("pointermove", (event) => {
  if (!elements.comparison.classList.contains("is-dragging")) return;
  moveCompareFromPointer(event);
});

["pointerup", "pointercancel", "lostpointercapture"].forEach((eventName) => {
  elements.comparison.addEventListener(eventName, () => {
    elements.comparison.classList.remove("is-dragging");
  });
});

elements.advancedToggle.addEventListener("click", () => {
  const expanded = elements.advancedToggle.getAttribute("aria-expanded") === "true";
  elements.advancedToggle.setAttribute("aria-expanded", String(!expanded));
  elements.advancedControls.classList.toggle("is-open", !expanded);
});

elements.resetParams.addEventListener("click", () => {
  Object.values(sliders).forEach((item) => {
    item.input.value = item.default;
    syncSlider(Object.keys(sliders).find((key) => sliders[key] === item));
  });
  elements.denoise.checked = true;
  scheduleLivePreview();
  showToast("已恢复默认上色参数");
});

elements.denoise.addEventListener("change", () => scheduleLivePreview());

function setProcessingProgress(value) {
  currentProgress = Math.max(currentProgress, Math.min(100, Number(value) || 0));
  elements.processingProgressBar.style.width = `${currentProgress}%`;
  elements.processingProgressLabel.textContent = `${Math.round(currentProgress)}%`;
}

function startProcessingClock() {
  processingStartedAt = performance.now();
  elements.processingElapsed.textContent = "0.0 秒";
  clearInterval(processingClock);
  processingClock = setInterval(() => {
    const seconds = (performance.now() - processingStartedAt) / 1000;
    elements.processingElapsed.textContent = `${seconds.toFixed(1)} 秒`;
  }, 100);
}

function startProgressPulse(from, limit) {
  setProcessingProgress(from);
  clearInterval(processingPulse);
  processingPulse = setInterval(() => {
    if (currentProgress < limit) {
      setProcessingProgress(Math.min(limit, currentProgress + 1.4));
    }
  }, 500);
}

function stopProcessingFeedback() {
  clearInterval(processingClock);
  clearInterval(processingPulse);
  processingClock = null;
  processingPulse = null;
}

function setBusy(busy) {
  state.busy = busy;
  elements.processButton.disabled = busy;
  elements.processButton.classList.toggle("is-loading", busy);
  elements.processButton.setAttribute("aria-busy", String(busy));
  elements.compareFrame.setAttribute("aria-busy", String(busy));
  elements.processingOverlay.hidden = !busy;
  elements.resetParams.disabled = busy;
  document.querySelectorAll(".settings input").forEach((input) => {
    input.disabled = busy;
  });
  document.querySelectorAll(".sample-card").forEach((button) => {
    button.disabled = busy;
  });
  if (busy) {
    currentProgress = 0;
    setProcessingProgress(0);
    startProcessingClock();
  } else {
    stopProcessingFeedback();
  }
}

function startProcessingMessages() {
  clearInterval(processingTimer);
  startProgressPulse(8, 40);
  processingMessages = [
    ["正在分析画面", "识别照片中的人物、衣物与场景结构..."],
    ["正在预测色彩", "在 Lab 色彩空间中计算像素的色彩分布..."],
    ["正在融合细节", "保留原始光影并应用照片增强..."],
  ];
  elements.processingTitle.textContent = "正在为记忆上色";
  elements.processingMessage.textContent = processingMessages[0][1];
  let index = 0;
  processingTimer = setInterval(() => {
    index = Math.min(index + 1, processingMessages.length - 1);
    elements.processingTitle.textContent = processingMessages[index][0];
    elements.processingMessage.textContent = processingMessages[index][1];
  }, 900);
}

function adjustmentPayload() {
  return {
    result_id: state.baseId,
    strength: Number(sliders.strength.input.value),
    saturation: Number(sliders.saturation.input.value),
    warmth: Number(sliders.warmth.input.value),
    contrast: Number(sliders.contrast.input.value),
    sharpen: Number(sliders.sharpen.input.value),
    denoise: elements.denoise.checked,
  };
}

function setLiveStatus(mode) {
  if (!state.baseId) {
    elements.livePreviewBadge.hidden = true;
    elements.liveUpdateIndicator.hidden = true;
    return;
  }
  elements.livePreviewBadge.hidden = false;
  elements.livePreviewBadge.classList.toggle("is-updating", mode === "updating");
  elements.livePreviewBadge.querySelector("span").textContent =
    mode === "updating" ? "正在更新预览" : "实时预览已开启";
  elements.liveUpdateIndicator.hidden = mode !== "updating";
}

function scheduleLivePreview(delay = 130) {
  if (!state.baseId || state.busy) return;
  setLiveStatus("updating");
  clearTimeout(state.adjustTimer);
  state.adjustTimer = setTimeout(refreshLivePreview, delay);
}

async function refreshLivePreview() {
  if (!state.baseId || state.busy) return;

  if (state.adjustController) state.adjustController.abort();
  const controller = new AbortController();
  const sequence = ++state.adjustSequence;
  state.adjustController = controller;
  state.adjustTimer = null;
  setLiveStatus("updating");

  try {
    const response = await fetch("/api/adjust", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(adjustmentPayload()),
      signal: controller.signal,
    });
    const data = await response.json().catch(() => ({
      ok: false,
      error: "服务器返回了无法识别的预览响应",
    }));
    if (sequence !== state.adjustSequence) return;
    if (!response.ok || !data.ok) {
      if (response.status === 404) {
        state.baseId = null;
        state.liveReady = false;
        elements.livePreviewBadge.hidden = true;
      }
      throw new Error(data.error || `预览更新失败（${response.status}）`);
    }

    const nextUrl = `${data.image_url}?v=${Date.now()}`;
    const loader = new Image();
    loader.onload = () => {
      if (sequence !== state.adjustSequence) return;
      elements.afterImage.onload = null;
      elements.afterImage.src = nextUrl;
      elements.downloadButton.href = nextUrl;
      elements.downloadButton.download = data.download_name || "colorized.png";
      updateMetrics(data.metrics);
      elements.resultCaption.textContent =
        `实时预览 · 调节响应 ${data.metrics.processing_ms} ms · 原图亮度 MAE ${data.metrics.luminance_mae}`;
      setLiveStatus("ready");
    };
    loader.onerror = () => {
      setLiveStatus("ready");
      showToast("实时预览图片加载失败，请重试");
    };
    loader.src = nextUrl;
  } catch (error) {
    if (error.name !== "AbortError") {
      setLiveStatus("ready");
      showToast(error.message || "实时预览更新失败");
    }
  } finally {
    if (sequence === state.adjustSequence) {
      state.adjustController = null;
      elements.liveUpdateIndicator.hidden = true;
    }
  }
}

function updateMetrics(metrics) {
  elements.metricTime.textContent = `${metrics.processing_ms} ms`;
  elements.metricBefore.textContent = metrics.colorfulness_before;
  elements.metricAfter.textContent = metrics.colorfulness_after;
  elements.metricSaturation.textContent = `${metrics.saturation_percent}%`;
  elements.metricResolution.textContent = `${metrics.output_width} × ${metrics.output_height}`;
  elements.resultCaption.textContent =
    `模型推理 ${metrics.model_inference_ms} ms · 原图亮度 MAE ${metrics.luminance_mae}`;
  elements.modelTag.textContent =
    `SIGGRAPH'17 · ${metrics.model_input_size}×${metrics.model_input_size}`;
  elements.metrics.hidden = false;
}

function completeResult(data) {
  return new Promise((resolve, reject) => {
    elements.afterImage.onload = () => {
      state.resultUrl = data.image_url;
      state.baseId = data.result_id;
      state.liveReady = true;
      elements.afterClip.style.display = "";
      elements.compareDivider.style.display = "";
      elements.compareSlider.disabled = false;
      elements.compareLegend.hidden = false;
      elements.resultSummary.hidden = false;
      elements.downloadButton.href = data.image_url;
      elements.downloadButton.download = data.download_name || "colorized.png";
      updateMetrics(data.metrics);
      setLiveStatus("ready");
      elements.afterImage.onload = null;
      resolve();
    };
    elements.afterImage.onerror = () => {
      elements.afterImage.onerror = null;
      reject(new Error("上色结果加载失败，请重试"));
    };
    elements.afterImage.src = `${data.image_url}?v=${Date.now()}`;
  });
}

async function processImage() {
  if (state.busy) return;
  if (!state.file) {
    showToast("请先选择一张老照片");
    elements.fileInput.click();
    return;
  }

  setBusy(true);
  startProcessingMessages();
  clearResult();

  const formData = new FormData();
  formData.append("image", state.file, state.file.name);
  formData.append("strength", sliders.strength.input.value);
  formData.append("saturation", sliders.saturation.input.value);
  formData.append("warmth", sliders.warmth.input.value);
  formData.append("contrast", sliders.contrast.input.value);
  formData.append("sharpen", sliders.sharpen.input.value);
  formData.append("denoise", String(elements.denoise.checked));
  startProgressPulse(42, 88);

  try {
    const response = await fetch("/api/colorize", {
      method: "POST",
      body: formData,
    });
    const data = await response.json().catch(() => ({
      ok: false,
      error: "服务器返回了无法识别的响应",
    }));
    if (!response.ok || !data.ok) {
      throw new Error(data.error || `处理失败（${response.status}）`);
    }
    setProcessingProgress(92);
    await completeResult(data);
    setProcessingProgress(100);
    await new Promise((resolve) => setTimeout(resolve, 220));
  } catch (error) {
    showToast(error.message || "处理失败，请稍后重试");
  } finally {
    clearInterval(processingTimer);
    setBusy(false);
  }
}

elements.processButton.addEventListener("click", processImage);

elements.resetButton.addEventListener("click", () => {
  if (state.busy) return;
  clearResult();
  if (state.previewUrl) URL.revokeObjectURL(state.previewUrl);
  state.file = null;
  state.previewUrl = null;
  elements.fileInput.value = "";
  elements.uploadEmpty.hidden = false;
  elements.uploadPreview.hidden = true;
  elements.emptyPreview.hidden = false;
  elements.comparison.hidden = true;
  elements.compareFrame.classList.add("is-empty");
  elements.sourceThumb.removeAttribute("src");
  elements.beforeImage.removeAttribute("src");
  elements.afterImage.removeAttribute("src");
  resetComparePosition();
});

async function checkHealth() {
  try {
    const response = await fetch("/api/health");
    const data = await response.json();
    if (!data.ok) {
      elements.modelStatus.classList.add("is-error");
      elements.modelStatus.querySelector("span").textContent = "模型缺失";
      showToast("模型文件缺失，请查看 README 中的部署说明", 0);
      return;
    }
    elements.modelStatus.classList.add("is-ready");
    elements.modelStatus.querySelector("span").textContent = data.model_loaded ? "模型就绪" : "模型待载入";
  } catch {
    elements.modelStatus.classList.add("is-error");
    elements.modelStatus.querySelector("span").textContent = "服务未连接";
  }
}

checkHealth();

window.addEventListener("beforeunload", () => {
  if (state.previewUrl) URL.revokeObjectURL(state.previewUrl);
});
