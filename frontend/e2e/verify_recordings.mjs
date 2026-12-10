// Real API/video verification, no route mocks. Run after record_order_variants.py.
import { readFile, mkdir, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const root = fileURLToPath(new URL("../../", import.meta.url));
const manifestPath = process.argv[2] ? resolve(process.argv[2]) : resolve(root, "docs/implementation/runs/process_combinations_20261209.json");
const manifest = JSON.parse(await readFile(manifestPath, "utf8"));
const base = process.env.E2E_BASE_URL || "http://127.0.0.1:5173";
const output = resolve(root, "var/acceptance/process-combinations");
await mkdir(output, { recursive: true });
const browser = await chromium.launch({ headless: true });
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
const evidence = [];
try {
  await page.goto(`${base}/runs`);
  await page.getByRole("heading", { name: "运行记录", exact: true }).waitFor();
  await page.getByRole("searchbox", { name: "搜索运行" }).fill(`comb-${manifest.batch_id}`);
  await page.getByLabel("仅显示有录像的运行").check();
  await page.getByRole("link", { name: "播放录像" }).first().waitFor();
  await page.screenshot({ path: `${output}/runs.png`, fullPage: true });
  for (const row of manifest.combinations) {
    if (!row.run_id) throw new Error(`Missing run for ${row.variant_id}`);
    const response = await page.request.get(`${base}/api/runs/${row.run_id}`);
    if (!response.ok()) throw new Error(`Run unavailable: ${row.run_id}`);
    const { run } = await response.json();
    if (run.status !== row.status ||
        !["SUCCEEDED", "ABORTED", "FAILED", "PARTIAL_FAILED"].includes(run.status) ||
        !["ok", "partial"].includes(run.recording?.status) || !run.nodes.length ||
        (run.status === "SUCCEEDED" && run.nodes.some((node) => node.state !== "DONE"))) {
      throw new Error(`Incomplete simulation or recording: ${row.run_id}`);
    }
    const range = await page.request.get(`${base}/api/runs/${row.run_id}/video`, {
      headers: { Range: "bytes=0-1023" },
    });
    if (range.status() !== 206) throw new Error(`Video Range failed: ${row.run_id}`);
    await page.goto(`${base}/runs/${row.run_id}#recording`);
    const video = page.locator("video");
    await video.waitFor();
    await video.evaluate((element) => new Promise((resolve, reject) => {
      if (element.readyState >= 2) return resolve();
      element.addEventListener("loadeddata", resolve, { once: true });
      element.addEventListener("error", () => reject(new Error("Video decode failed")), { once: true });
      element.preload = "auto";
      element.load();
    }));
    const decoded = await video.evaluate((element) => ({
      width: element.videoWidth, height: element.videoHeight, duration: element.duration,
    }));
    if (!decoded.width || !decoded.duration) throw new Error(`Empty video: ${row.run_id}`);
    const playback = await video.evaluate(async (element) => {
      element.muted = true;
      try {
        await element.play();
      } catch (error) {
        // A one-frame MVP clip can reach its end before play() resolves.
        if (!element.ended || !element.currentTime) throw error;
      }
      await new Promise((resolve) => setTimeout(resolve, 200));
      element.pause();
      return { current_time: element.currentTime, ended: element.ended };
    });
    if (!playback.current_time) throw new Error(`Video did not play: ${row.run_id}`);
    await page.screenshot({ path: `${output}/${row.variant_id}.png`, fullPage: true });
    evidence.push({ variant_id: row.variant_id, run_id: row.run_id, status: run.status,
      recording_status: run.recording?.status, stop_reason: run.stop_reason,
      range_status: range.status(), decoded, playback,
      nodes: run.nodes.map((node) => ({ template_id: node.template_id, state: node.state })) });
    console.log(`VERIFIED ${row.variant_id} ${run.status} ${decoded.duration}s`);
  }
  await writeFile(`${output}/browser-verification.json`, JSON.stringify(evidence, null, 2));
} finally {
  await browser.close();
}
