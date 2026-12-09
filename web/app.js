const MODEL_URL = new URL("../../models/siggraph17-fp16.onnx", import.meta.url).href;
const MODEL_INPUT_SIZE = 256;
const MAX_RENDER_SIDE = 1200;
const worker = new Worker(new URL("./worker.js", import.meta.url), { type: "module" });
const pendingInference = new Map();
let inferenceSequence = 0;
let modelReadyResolve = null;
let modelReadyReject = null;

const state = {
  file: null,
  previewUrl: null,
  bitmap: null,
  bitmapPromise: null,
  busy: false,
  modelSession: null,
  modelReady: false,
  modelPromise: null,
  source: null,
  baseRgb: null,
  denoisedBaseRgb: null,
  blurredRgb: null,
  denoisedBlurredRgb: null,
  rendered: false,
  inferenceMs: 0,
  liveTimer: null,
  processingStartedAt: 0,
  processingClock: null,
  processingPulse: null,
  progress: 0,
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
let processingTimer = null;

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

function setModelStatus(kind, text) {
  elements.modelStatus.classList.toggle("is-ready", kind === "ready");
  elements.modelStatus.classList.toggle("is-error", kind === "error");
  elements.modelStatus.querySelector("span").textContent = text;
}

worker.onmessage = (event) => {
  const message = event.data;
  if (message.type === "model-progress") {
    const percent = Math.round(message.percent);
    setModelStatus("loading", `模型 ${percent}%`);
    if (state.busy) {
      setProcessingProgress(8 + (message.percent / 100) * 42);
      elements.processingMessage.textContent = `首次加载模型 ${percent}%，请稍候...`;
    }
    return;
  }
  if (message.type === "model-ready") {
    state.modelReady = true;
    state.modelPromise = null;
    setModelStatus("ready", "模型就绪");
    modelReadyResolve?.();
    modelReadyResolve = null;
    modelReadyReject = null;
    return;
  }
  if (message.type === "model-error") {
    state.modelReady = false;
    state.modelPromise = null;
    setModelStatus("error", "模型加载失败");
    modelReadyReject?.(new Error(message.error || "模型加载失败"));
    modelReadyResolve = null;
    modelReadyReject = null;
    return;
  }
  if (message.type === "inference-result" || message.type === "inference-error") {
    const request = pendingInference.get(message.id);
    if (!request) return;
    pendingInference.delete(message.id);
    if (message.type === "inference-result") {
      request.resolve(message.ab);
    } else {
      request.reject(new Error(message.error || "浏览器推理失败"));
    }
  }
};

worker.onerror = (event) => {
  const error = new Error(event.message || "浏览器 Worker 运行失败");
  setModelStatus("error", "模型加载失败");
  modelReadyReject?.(error);
  modelReadyResolve = null;
  modelReadyReject = null;
  pendingInference.forEach((request) => request.reject(error));
  pendingInference.clear();
};

async function ensureModel() {
  if (state.modelReady) return;
  if (state.modelPromise) return state.modelPromise;
  state.modelPromise = new Promise((resolve, reject) => {
    modelReadyResolve = resolve;
    modelReadyReject = reject;
    worker.postMessage({ type: "load-model", modelUrl: MODEL_URL });
  });
  return state.modelPromise;
}

function runInference(input) {
  const id = ++inferenceSequence;
  return new Promise((resolve, reject) => {
    pendingInference.set(id, { resolve, reject });
    worker.postMessage(
      { type: "inference", id, input, inputSize: MODEL_INPUT_SIZE },
      [input.buffer],
    );
  });
}

function clearResult() {
  clearTimeout(state.liveTimer);
  state.liveTimer = null;
  state.source = null;
  state.baseRgb = null;
  state.denoisedBaseRgb = null;
  state.blurredRgb = null;
  state.denoisedBlurredRgb = null;
  state.rendered = false;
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
  state.bitmap = null;
  state.bitmapPromise = createImageBitmap(file);
  state.bitmapPromise.then((bitmap) => {
    if (state.file === file) state.bitmap = bitmap;
  });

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

function moveCompareFromPointer(event) {
  if (elements.compareSlider.disabled) return;
  const rect = elements.comparison.getBoundingClientRect();
  let ratio = ((event.clientX - rect.left) / rect.width) * 100;
  if (ratio <= 1.25) ratio = 0;
  if (ratio >= 98.75) ratio = 100;
  setCompareSplit(ratio);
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
      setFile(new File([blob], name, { type: blob.type || "image/jpeg" }));
    })
    .catch((error) => showToast(error.message))
    .finally(() => {
      button.disabled = false;
    });
}

function setProcessingProgress(value) {
  state.progress = Math.max(state.progress, Math.min(100, Number(value) || 0));
  elements.processingProgressBar.style.width = `${state.progress}%`;
  elements.processingProgressLabel.textContent = `${Math.round(state.progress)}%`;
}

function startProcessingClock() {
  state.processingStartedAt = performance.now();
  elements.processingElapsed.textContent = "0.0 秒";
  clearInterval(state.processingClock);
  state.processingClock = setInterval(() => {
    const seconds = (performance.now() - state.processingStartedAt) / 1000;
    elements.processingElapsed.textContent = `${seconds.toFixed(1)} 秒`;
  }, 100);
}

function startProgressPulse(from, limit) {
  setProcessingProgress(from);
  clearInterval(state.processingPulse);
  state.processingPulse = setInterval(() => {
    if (state.progress < limit) {
      setProcessingProgress(Math.min(limit, state.progress + 1.2));
    }
  }, 600);
}

function stopProcessingFeedback() {
  clearInterval(state.processingClock);
  clearInterval(state.processingPulse);
  state.processingClock = null;
  state.processingPulse = null;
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
    state.progress = 0;
    setProcessingProgress(0);
    startProcessingClock();
  } else {
    stopProcessingFeedback();
  }
}

function startProcessingMessages() {
  clearInterval(processingTimer);
  startProgressPulse(6, 45);
  const messages = [
    ["正在准备照片", "读取图像并保留原始明暗结构..."],
    ["正在运行上色模型", "浏览器本地推理，照片不会上传..."],
    ["正在生成色彩", "合成 Lab 色彩通道与照片细节..."],
  ];
  let index = 0;
  elements.processingTitle.textContent = messages[0][0];
  elements.processingMessage.textContent = messages[0][1];
  processingTimer = setInterval(() => {
    index = Math.min(index + 1, messages.length - 1);
    elements.processingTitle.textContent = messages[index][0];
    elements.processingMessage.textContent = messages[index][1];
  }, 1000);
}

function setLiveStatus(mode) {
  if (!state.rendered) {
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

function scheduleLivePreview(delay = 40) {
  if (!state.rendered || state.busy) return;
  setLiveStatus("updating");
  clearTimeout(state.liveTimer);
  state.liveTimer = setTimeout(() => {
    requestAnimationFrame(() => renderAdjusted(true));
  }, delay);
}

const labLut = new Float32Array(256);
for (let value = 0; value < 256; value += 1) {
  const linear = value / 255 <= 0.04045
    ? value / 255 / 12.92
    : ((value / 255 + 0.055) / 1.055) ** 2.4;
  const f = linear > 0.008856 ? Math.cbrt(linear) : 7.787 * linear + 16 / 116;
  labLut[value] = 116 * f - 16;
}

function rgbPixelL(r, g, b) {
  const linear = (channel) => {
    const value = channel / 255;
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  };
  const y = 0.2126729 * linear(r) + 0.7151522 * linear(g) + 0.072175 * linear(b);
  const f = y > 0.008856 ? Math.cbrt(y) : 7.787 * y + 16 / 116;
  return 116 * f - 16;
}

function inverseLabF(value) {
  const cube = value ** 3;
  return cube > 0.008856 ? cube : (value - 16 / 116) / 7.787;
}

function gammaEncode(value) {
  return value <= 0.0031308 ? 12.92 * value : 1.055 * value ** (1 / 2.4) - 0.055;
}

function labToRgb(lightness, a, b) {
  const fy = (lightness + 16) / 116;
  const fx = fy + a / 500;
  const fz = fy - b / 200;
  const x = 0.95047 * inverseLabF(fx);
  const y = inverseLabF(fy);
  const z = 1.08883 * inverseLabF(fz);
  let r = 3.2406 * x - 1.5372 * y - 0.4986 * z;
  let g = -0.9689 * x + 1.8758 * y + 0.0415 * z;
  let blue = 0.0557 * x - 0.204 * y + 1.057 * z;
  r = Math.max(0, Math.min(255, gammaEncode(r) * 255));
  g = Math.max(0, Math.min(255, gammaEncode(g) * 255));
  blue = Math.max(0, Math.min(255, gammaEncode(blue) * 255));
  return [r, g, blue];
}

function prepareSource() {
  const width = state.bitmap.width;
  const height = state.bitmap.height;
  const scale = Math.min(1, MAX_RENDER_SIDE / Math.max(width, height));
  const outputWidth = Math.max(1, Math.round(width * scale));
  const outputHeight = Math.max(1, Math.round(height * scale));
  const canvas = document.createElement("canvas");
  canvas.width = outputWidth;
  canvas.height = outputHeight;
  const context = canvas.getContext("2d", { willReadFrequently: true });
  context.imageSmoothingEnabled = true;
  context.imageSmoothingQuality = "high";
  context.drawImage(state.bitmap, 0, 0, outputWidth, outputHeight);
  const imageData = context.getImageData(0, 0, outputWidth, outputHeight);
  const pixels = imageData.data;
  const count = outputWidth * outputHeight;
  const gray = new Uint8Array(count);
  const sourceL = new Float32Array(count);
  let beforeRg = 0;
  let beforeYb = 0;
  let beforeRgSq = 0;
  let beforeYbSq = 0;

  for (let index = 0; index < count; index += 1) {
    const offset = index * 4;
    const r = pixels[offset];
    const g = pixels[offset + 1];
    const b = pixels[offset + 2];
    const value = Math.max(0, Math.min(255, Math.round(0.299 * r + 0.587 * g + 0.114 * b)));
    gray[index] = value;
    sourceL[index] = labLut[value];
    const rg = r - g;
    const yb = 0.5 * (r + g) - b;
    beforeRg += rg;
    beforeYb += yb;
    beforeRgSq += rg * rg;
    beforeYbSq += yb * yb;
  }

  const rgMean = beforeRg / count;
  const ybMean = beforeYb / count;
  const colorfulnessBefore = Math.sqrt(
    Math.max(0, beforeRgSq / count - rgMean * rgMean)
      + Math.max(0, beforeYbSq / count - ybMean * ybMean),
  ) + 0.3 * Math.sqrt(rgMean * rgMean + ybMean * ybMean);
  const denoisedGray = denoiseGray(gray, outputWidth, outputHeight);
  const denoisedL = new Float32Array(count);
  for (let index = 0; index < count; index += 1) {
    denoisedL[index] = labLut[denoisedGray[index]];
  }

  return {
    width: outputWidth,
    height: outputHeight,
    pixels,
    gray,
    denoisedGray,
    sourceL,
    denoisedL,
    colorfulnessBefore,
  };
}

function denoiseGray(gray, width, height) {
  const result = new Uint8Array(gray.length);
  const radius = 2;
  const sigmaSpatial = 1.5;
  const sigmaRange = 20;
  const spatial = [];
  for (let dy = -radius; dy <= radius; dy += 1) {
    for (let dx = -radius; dx <= radius; dx += 1) {
      spatial.push({
        dx,
        dy,
        weight: Math.exp(-(dx * dx + dy * dy) / (2 * sigmaSpatial * sigmaSpatial)),
      });
    }
  }
  const rangeWeights = new Float32Array(256);
  for (let diff = 0; diff < 256; diff += 1) {
    rangeWeights[diff] = Math.exp(-(diff * diff) / (2 * sigmaRange * sigmaRange));
  }

  for (let y = 0; y < height; y += 1) {
    for (let x = 0; x < width; x += 1) {
      const center = gray[y * width + x];
      let weighted = 0;
      let weightTotal = 0;
      for (const sample of spatial) {
        const sx = x + sample.dx;
        const sy = y + sample.dy;
        if (sx >= 0 && sx < width && sy >= 0 && sy < height) {
          const value = gray[sy * width + sx];
          const weight = sample.weight * rangeWeights[Math.abs(value - center)];
          weighted += value * weight;
          weightTotal += weight;
        }
      }
      result[y * width + x] = weighted / weightTotal;
    }
  }
  return result;
}

function buildModelInput() {
  const canvas = document.createElement("canvas");
  canvas.width = MODEL_INPUT_SIZE;
  canvas.height = MODEL_INPUT_SIZE;
  const context = canvas.getContext("2d", { willReadFrequently: true });
  context.imageSmoothingEnabled = true;
  context.imageSmoothingQuality = "high";
  context.drawImage(state.bitmap, 0, 0, MODEL_INPUT_SIZE, MODEL_INPUT_SIZE);
  const pixels = context.getImageData(0, 0, MODEL_INPUT_SIZE, MODEL_INPUT_SIZE).data;
  const input = new Float32Array(MODEL_INPUT_SIZE * MODEL_INPUT_SIZE);
  for (let index = 0; index < input.length; index += 1) {
    const offset = index * 4;
    input[index] = rgbPixelL(pixels[offset], pixels[offset + 1], pixels[offset + 2]);
  }
  return input;
}

function synthesizeBase(source, ab) {
  const { width, height, sourceL } = source;
  const output = new Uint8ClampedArray(width * height * 3);
  const plane = MODEL_INPUT_SIZE * MODEL_INPUT_SIZE;
  const maxIndex = MODEL_INPUT_SIZE - 1;

  for (let y = 0; y < height; y += 1) {
    const sourceY = Math.max(0, Math.min(maxIndex, ((y + 0.5) / height) * MODEL_INPUT_SIZE - 0.5));
    const y0 = Math.floor(sourceY);
    const y1 = Math.min(maxIndex, y0 + 1);
    const fy = sourceY - y0;
    for (let x = 0; x < width; x += 1) {
      const sourceX = Math.max(0, Math.min(maxIndex, ((x + 0.5) / width) * MODEL_INPUT_SIZE - 0.5));
      const x0 = Math.floor(sourceX);
      const x1 = Math.min(maxIndex, x0 + 1);
      const fx = sourceX - x0;
      const i00 = y0 * MODEL_INPUT_SIZE + x0;
      const i10 = y0 * MODEL_INPUT_SIZE + x1;
      const i01 = y1 * MODEL_INPUT_SIZE + x0;
      const i11 = y1 * MODEL_INPUT_SIZE + x1;
      const a =
        ab[i00] * (1 - fx) * (1 - fy)
        + ab[i10] * fx * (1 - fy)
        + ab[i01] * (1 - fx) * fy
        + ab[i11] * fx * fy;
      const b =
        ab[plane + i00] * (1 - fx) * (1 - fy)
        + ab[plane + i10] * fx * (1 - fy)
        + ab[plane + i01] * (1 - fx) * fy
        + ab[plane + i11] * fx * fy;
      const index = y * width + x;
      const [r, g, blue] = labToRgb(sourceL[index], a, b);
      output[index * 3] = r;
      output[index * 3 + 1] = g;
      output[index * 3 + 2] = blue;
    }
  }
  return output;
}

function blurRgb(rgb, width, height) {
  const temp = new Uint8ClampedArray(rgb.length);
  const result = new Uint8ClampedArray(rgb.length);
  for (let y = 0; y < height; y += 1) {
    for (let x = 0; x < width; x += 1) {
      for (let channel = 0; channel < 3; channel += 1) {
        let total = 0;
        let count = 0;
        for (let dx = -1; dx <= 1; dx += 1) {
          const sx = x + dx;
          if (sx >= 0 && sx < width) {
            total += rgb[(y * width + sx) * 3 + channel];
            count += 1;
          }
        }
        temp[(y * width + x) * 3 + channel] = total / count;
      }
    }
  }
  for (let y = 0; y < height; y += 1) {
    for (let x = 0; x < width; x += 1) {
      for (let channel = 0; channel < 3; channel += 1) {
        let total = 0;
        let count = 0;
        for (let dy = -1; dy <= 1; dy += 1) {
          const sy = y + dy;
          if (sy >= 0 && sy < height) {
            total += temp[(sy * width + x) * 3 + channel];
            count += 1;
          }
        }
        result[(y * width + x) * 3 + channel] = total / count;
      }
    }
  }
  return result;
}

function renderAdjusted(live = false) {
  if (!state.source || !state.baseRgb) return;
  const started = performance.now();
  const { width, height, gray, denoisedGray } = state.source;
  const useDenoise = elements.denoise.checked;
  const selectedGray = useDenoise ? denoisedGray : gray;
  const base = useDenoise ? state.denoisedBaseRgb : state.baseRgb;
  const blur = useDenoise ? state.denoisedBlurredRgb : state.blurredRgb;
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const context = canvas.getContext("2d", { willReadFrequently: true });
  const imageData = context.createImageData(width, height);
  const output = imageData.data;

  const strength = Number(sliders.strength.input.value) / 100;
  const saturation = Number(sliders.saturation.input.value) / 100;
  const warmth = Number(sliders.warmth.input.value) * 0.7;
  const contrast = 1 + (Number(sliders.contrast.input.value) / 100) * 0.55;
  const sharpen = Number(sliders.sharpen.input.value) / 100;
  let saturationTotal = 0;
  let rgSum = 0;
  let rgSqSum = 0;
  let ybSum = 0;
  let ybSqSum = 0;

  for (let index = 0; index < width * height; index += 1) {
    const baseOffset = index * 3;
    const grayValue = selectedGray[index];
    let r = base[baseOffset] + (base[baseOffset] - blur[baseOffset]) * sharpen * 1.3;
    let g = base[baseOffset + 1] + (base[baseOffset + 1] - blur[baseOffset + 1]) * sharpen * 1.3;
    let b = base[baseOffset + 2] + (base[baseOffset + 2] - blur[baseOffset + 2]) * sharpen * 1.3;
    r = grayValue + (r - grayValue) * strength;
    g = grayValue + (g - grayValue) * strength;
    b = grayValue + (b - grayValue) * strength;
    const luma = 0.299 * r + 0.587 * g + 0.114 * b;
    r = luma + (r - luma) * saturation + warmth * 0.8;
    g = luma + (g - luma) * saturation + warmth * 0.1;
    b = luma + (b - luma) * saturation - warmth * 0.55;
    r = (r - 128) * contrast + 128;
    g = (g - 128) * contrast + 128;
    b = (b - 128) * contrast + 128;
    r = Math.max(0, Math.min(255, r));
    g = Math.max(0, Math.min(255, g));
    b = Math.max(0, Math.min(255, b));
    const offset = index * 4;
    output[offset] = r;
    output[offset + 1] = g;
    output[offset + 2] = b;
    output[offset + 3] = 255;

    const maxChannel = Math.max(r, g, b);
    const minChannel = Math.min(r, g, b);
    saturationTotal += maxChannel === 0 ? 0 : (maxChannel - minChannel) / maxChannel;
    const rg = r - g;
    const yb = 0.5 * (r + g) - b;
    rgSum += rg;
    rgSqSum += rg * rg;
    ybSum += yb;
    ybSqSum += yb * yb;
  }

  context.putImageData(imageData, 0, 0);
  const count = width * height;
  const rgMean = rgSum / count;
  const ybMean = ybSum / count;
  const colorfulness = Math.sqrt(
    Math.max(0, rgSqSum / count - rgMean * rgMean)
      + Math.max(0, ybSqSum / count - ybMean * ybMean),
  ) + 0.3 * Math.sqrt(rgMean * rgMean + ybMean * ybMean);
  const elapsed = performance.now() - started;

  state.resultCanvas = canvas;
  state.rendered = true;
  elements.afterImage.src = canvas.toDataURL("image/webp", 0.9);
  elements.resultSummary.hidden = false;
  elements.metrics.hidden = false;
  elements.compareLegend.hidden = false;
  elements.compareSlider.disabled = false;
  elements.afterClip.style.display = "";
  elements.compareDivider.style.display = "";
  elements.downloadButton.disabled = false;
  elements.metricTime.textContent = `${Math.round(elapsed)} ms`;
  elements.metricBefore.textContent = state.source.colorfulnessBefore.toFixed(1);
  elements.metricAfter.textContent = colorfulness.toFixed(1);
  elements.metricSaturation.textContent = `${((saturationTotal / count) * 100).toFixed(1)}%`;
  elements.metricResolution.textContent = `${width} × ${height}`;
  elements.modelTag.textContent = `BROWSER WASM · ${MODEL_INPUT_SIZE}×${MODEL_INPUT_SIZE}`;
  elements.resultCaption.textContent = live
    ? `浏览器实时渲染 · ${Math.round(elapsed)} ms · 照片未上传`
    : `浏览器本地推理 ${Math.round(state.inferenceMs)} ms · 照片未上传`;
  setLiveStatus("ready");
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
  try {
    await ensureModel();
    setProcessingProgress(48);
    if (!state.bitmap) {
      state.bitmap = await state.bitmapPromise;
    }
    elements.processingTitle.textContent = "正在分析照片";
    elements.processingMessage.textContent = "读取图像并计算 Lab 亮度通道...";
    state.source = prepareSource();
    setProcessingProgress(56);
    const input = buildModelInput();
    setProcessingProgress(62);
    startProgressPulse(64, 88);
    const inferenceStarted = performance.now();
    const ab = await runInference(input);
    state.inferenceMs = performance.now() - inferenceStarted;
    setProcessingProgress(90);
    elements.processingTitle.textContent = "正在生成色彩";
    elements.processingMessage.textContent = "合成色彩通道并保留原始光影...";
    await new Promise((resolve) => requestAnimationFrame(resolve));
    state.baseRgb = synthesizeBase(state.source, ab);
    setProcessingProgress(94);
    state.denoisedBaseRgb = synthesizeBase(
      { ...state.source, sourceL: state.source.denoisedL },
      ab,
    );
    setProcessingProgress(96);
    state.blurredRgb = blurRgb(state.baseRgb, state.source.width, state.source.height);
    state.denoisedBlurredRgb = blurRgb(
      state.denoisedBaseRgb,
      state.source.width,
      state.source.height,
    );
    setProcessingProgress(99);
    renderAdjusted(false);
    await elements.afterImage.decode?.().catch(() => {});
    setProcessingProgress(100);
    await new Promise((resolve) => setTimeout(resolve, 220));
  } catch (error) {
    clearResult();
    showToast(error.message || "浏览器上色失败，请刷新页面重试");
  } finally {
    clearInterval(processingTimer);
    setBusy(false);
  }
}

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

document.querySelectorAll(".sample-card").forEach((button) => {
  button.addEventListener("click", () => loadSample(button));
});

elements.compareSlider.addEventListener("input", () => {
  setCompareSplit(elements.compareSlider.value);
});

elements.comparison.addEventListener("pointerdown", (event) => {
  if (event.button !== 0 || elements.compareSlider.disabled) return;
  elements.comparison.classList.add("is-dragging");
  elements.comparison.setPointerCapture(event.pointerId);
  moveCompareFromPointer(event);
  event.preventDefault();
});

elements.comparison.addEventListener("pointermove", (event) => {
  if (elements.comparison.classList.contains("is-dragging")) {
    moveCompareFromPointer(event);
  }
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
elements.processButton.addEventListener("click", processImage);

elements.downloadButton.addEventListener("click", (event) => {
  event.preventDefault();
  if (!state.resultCanvas) return;
  state.resultCanvas.toBlob((blob) => {
    if (!blob) return;
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    const baseName = (state.file?.name || "old-photo").replace(/\.[^.]+$/, "");
    anchor.href = url;
    anchor.download = `${baseName}-colorized.png`;
    anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }, "image/png");
});

elements.resetButton.addEventListener("click", () => {
  if (state.busy) return;
  clearResult();
  if (state.previewUrl) URL.revokeObjectURL(state.previewUrl);
  state.file = null;
  state.previewUrl = null;
  state.bitmap = null;
  state.bitmapPromise = null;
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

window.addEventListener("beforeunload", () => {
  if (state.previewUrl) URL.revokeObjectURL(state.previewUrl);
  if (state.bitmap) state.bitmap.close?.();
});

ensureModel().catch((error) => {
  showToast(error.message || "模型加载失败，请刷新页面重试", 0);
});
