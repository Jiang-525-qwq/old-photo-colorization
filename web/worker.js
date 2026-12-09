import * as ort from "../../onnxruntime/ort.wasm.min.mjs";

ort.env.wasm.wasmPaths = new URL("../../onnxruntime/", import.meta.url).href;
ort.env.wasm.numThreads = 1;
ort.env.logLevel = "error";

let sessionPromise = null;
let storedModelUrl = null;

async function fetchWithProgress(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`模型下载失败（${response.status}）`);
  const total = Number(response.headers.get("Content-Length")) || 0;
  if (!response.body) return response.arrayBuffer();

  const reader = response.body.getReader();
  const chunks = [];
  let received = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    chunks.push(value);
    received += value.length;
    if (total) {
      self.postMessage({
        type: "model-progress",
        percent: (received / total) * 100,
      });
    }
  }

  const buffer = new Uint8Array(received);
  let offset = 0;
  chunks.forEach((chunk) => {
    buffer.set(chunk, offset);
    offset += chunk.length;
  });
  return buffer.buffer;
}

async function loadSession(modelUrl) {
  if (sessionPromise) return sessionPromise;
  sessionPromise = (async () => {
    const buffer = await fetchWithProgress(modelUrl);
    const session = await ort.InferenceSession.create(buffer, {
      executionProviders: ["wasm"],
      graphOptimizationLevel: "all",
    });
    self.postMessage({ type: "model-ready" });
    return session;
  })().catch((error) => {
    sessionPromise = null;
    self.postMessage({ type: "model-error", error: error.message });
    throw error;
  });
  return sessionPromise;
}

self.onmessage = async (event) => {
  const message = event.data;
  try {
    if (message.type === "load-model") {
      storedModelUrl = message.modelUrl;
      await loadSession(storedModelUrl);
      return;
    }

    if (message.type === "inference") {
      const session = await loadSession(storedModelUrl);
      const input = new ort.Tensor("float32", message.input, [
        1,
        1,
        message.inputSize,
        message.inputSize,
      ]);
      const result = await session.run({
        [session.inputNames[0]]: input,
      });
      const ab = result[session.outputNames[0]].data;
      self.postMessage({ type: "inference-result", id: message.id, ab }, [ab.buffer]);
    }
  } catch (error) {
    if (message.type === "inference") {
      self.postMessage({
        type: "inference-error",
        id: message.id,
        error: error.message,
      });
    }
  }
};
