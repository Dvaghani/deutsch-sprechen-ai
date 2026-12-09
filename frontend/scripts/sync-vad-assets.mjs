/**
 * Copy Silero VAD and ONNX Runtime Web assets from node_modules into public/vad/
 * so they are always served from our own static files, never from a CDN at runtime.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const frontendRoot = path.resolve(__dirname, "..");
const targetDir = path.join(frontendRoot, "public", "vad");

const ASSETS = [
  {
    from: path.join(
      frontendRoot,
      "node_modules",
      "@ricky0123",
      "vad-web",
      "dist",
      "vad.worklet.bundle.min.js",
    ),
    to: "vad.worklet.bundle.min.js",
  },
  {
    from: path.join(
      frontendRoot,
      "node_modules",
      "@ricky0123",
      "vad-web",
      "dist",
      "silero_vad_v5.onnx",
    ),
    to: "silero_vad_v5.onnx",
  },
  {
    from: path.join(
      frontendRoot,
      "node_modules",
      "onnxruntime-web",
      "dist",
      "ort-wasm-simd-threaded.mjs",
    ),
    to: "ort-wasm-simd-threaded.mjs",
  },
  {
    from: path.join(
      frontendRoot,
      "node_modules",
      "onnxruntime-web",
      "dist",
      "ort-wasm-simd-threaded.wasm",
    ),
    to: "ort-wasm-simd-threaded.wasm",
  },
];

fs.mkdirSync(targetDir, { recursive: true });

for (const asset of ASSETS) {
  if (!fs.existsSync(asset.from)) {
    throw new Error(`Missing VAD asset: ${asset.from}. Run npm ci in frontend/.`);
  }
  const dest = path.join(targetDir, asset.to);
  const srcStat = fs.statSync(asset.from);
  const destStat = fs.existsSync(dest) ? fs.statSync(dest) : null;
  if (destStat === null || destStat.size !== srcStat.size || destStat.mtimeMs < srcStat.mtimeMs) {
    fs.copyFileSync(asset.from, dest);
  }
}
