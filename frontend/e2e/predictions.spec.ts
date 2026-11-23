import { expect, test } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

for (const real of [false, true]) {
  test(`review, correct and export ${real ? "real CPU model" : "fixture"} suggestions`, async ({ page }) => {
    test.skip(real && process.env.PCBGUARD_REAL_AI !== "1", "Requires the verified local checkpoint");
    test.setTimeout(90000);
    if (!real) await page.route("**/api/model/readiness", route => route.fulfill({ json: {status:"ready"} }));
    await page.goto("/?project=pcb");
    let fixtureEmpty = false;
    if (real) {
      const path = fileURLToPath(new URL("../../tests/fixtures/examiner-board.png", import.meta.url));
      await page.locator("input[name=image]").setInputFiles(path);
    } else {
      const png = await page.evaluate(() => document.createElement("canvas").toDataURL().split(",")[1]);
      await page.locator("input[name=image]").setInputFiles({
        name: "pcb.png", mimeType: "image/png", buffer: Buffer.from(png, "base64"),
      });
      const predictions = [0, 1].map((n) => ({
        id: `ce7a13ee-a139-47fb-a819-d306c7ab9ab${n}`, class_id: n, confidence: 0.9,
        x: 10 + 40 * n, y: 10, width: 20, height: 30,
      }));
      await page.route("**/predict", (route) => route.fulfill({ json: { predictions: fixtureEmpty ? [] : predictions } }));
    }
    const upload = page.waitForResponse((r) => r.url().endsWith("/api/images") && r.status() === 201);
    await page.getByRole("button", { name: "Open image pair" }).click();
    const image = await (await upload).json();
    await expect(page.getByRole("status")).toContainText("Ready to annotate");
    const suggest = page.getByRole("button", { name: "Suggest defects" });
    const first = page.waitForResponse("**/predict");
    await suggest.click();
    const body = await (await first).json();
    expect(body.predictions.length).toBeGreaterThanOrEqual(2);
    const count = body.predictions.length;
    const proposals = page.locator(".suggestion");
    await expect(proposals).toHaveCount(count);
    await expect(page.locator(".annotation")).toHaveCount(0);
    await proposals.first().getByRole("button", { name: "Reject" }).click();
    await proposals.first().getByRole("button", { name: "Accept & edit" }).click();
    await expect(page.locator(".annotation")).toHaveCount(1);
    await page.getByRole("button", { name: "Undo", exact: true }).click();
    await expect(proposals).toHaveCount(count - 1);
    await page.getByRole("button", { name: "Redo", exact: true }).click();
    const accepted = body.predictions[1];
    const corrected = (accepted.class_id + 1) % 6;
    await page.getByLabel("Selected box class").selectOption(String(corrected));
    const repeat = page.waitForResponse("**/predict");
    await suggest.click();
    const second = await (await repeat).json();
    if (real) console.log(`CPU inference: first ${body.inference_ms.toFixed(1)} ms, repeat ${second.inference_ms.toFixed(1)} ms, ${count} proposals`);
    await expect(proposals).toHaveCount(count - 2);
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.locator(".local")).toHaveText("No unsaved changes");
    await page.getByRole("button", { name: "Reload", exact: true }).click();
    await expect(page.locator(".annotation")).toHaveCount(1);
    const saved = await (await page.request.get(`/api/images/${image.id}/annotations`)).json();
    expect(saved.annotations).toEqual([{ id: accepted.id, class_id: corrected, source: "ai",
      x: accepted.x, y: accepted.y, width: accepted.width, height: accepted.height }]);
    const downloading = page.waitForEvent("download");
    await page.getByRole("button", { name: "Download COCO ZIP" }).click();
    const download = await downloading;
    const coco = JSON.parse(execFileSync("python", ["-c",
      "import sys,zipfile; sys.stdout.buffer.write(zipfile.ZipFile(sys.argv[1]).read('annotations.json'))",
      (await download.path())!], { encoding: "utf8" }));
    const cocoId = coco.images.find((i: { file_name: string }) => i.file_name.startsWith(`images/${image.id}.`)).id;
    const exported = coco.annotations.filter((a: { image_id: number }) => a.image_id === cocoId);
    expect(exported).toHaveLength(1);
    expect(exported[0]).toMatchObject({ category_id: corrected + 1, bbox: [accepted.x, accepted.y, accepted.width, accepted.height] });
    if (!real) {
      fixtureEmpty = true;
      await suggest.click();
      await expect(page.getByRole("status")).toContainText("No defects suggested");
      await expect(proposals).toHaveCount(0);
      await expect(page.locator(".annotation")).toHaveCount(1);
    }
  });
}
