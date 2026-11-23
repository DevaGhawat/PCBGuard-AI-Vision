import { expect, test } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

for (const real of [false, true]) {
  test(`review custom suggestions alongside manual boxes (${real ? "real CPU" : "fixture"})`, async ({page, request}) => {
    const photo = process.env.PCBGUARD_WORLD_SMOKE_IMAGE;
    test.skip(real && !photo, "Set PCBGUARD_WORLD_SMOKE_IMAGE to the private cat-and-dog smoke photo");
    test.setTimeout(120000);
    const categories = ["Dog", "Cat", "Bird"];
    const project = await (await request.post("/api/projects", {data: {name: "Animal review", categories}})).json();
    const scope = "?project_id=" + project.id;
    if (!real) {
      await page.route("**/api/model/readiness" + scope, route => route.fulfill({json: {status: "ready"}}));
      await page.route(/\/predict\?project_id=/, route => route.fulfill({json: {predictions: [0, 1].map(i => ({
        id: "5536af08-a78b-4a3b-930a-3121740d12f" + i, class_id: i, confidence: .85,
        x: 100*i, y: 0, width: 80, height: 60,
      }))}}));
    }
    await page.goto("/?project=" + project.id);
    await page.getByRole("button", {name: "Load AI assistant"}).click();
    const suggest = page.getByRole("button", {name: "Suggest objects"});
    await expect(suggest).toBeVisible({timeout: 80000});
    const file = real ? photo! : fileURLToPath(new URL("../../tests/fixtures/examiner-board.png", import.meta.url));
    await page.locator("input[name=image]").setInputFiles(file);
    await page.getByRole("button", {name: "Open image", exact: true}).click();
    await expect(suggest).toBeEnabled();
    const imageId = await page.getByLabel("Previously uploaded images").inputValue();
    const savedUrl = "/api/images/" + imageId + "/annotations" + scope;
    const response = page.waitForResponse(r => r.url().endsWith("/predict" + scope));
    await suggest.click();
    const {predictions} = await (await response).json();
    expect(predictions.map((p: {class_id: number}) => p.class_id)).toEqual(expect.arrayContaining([0, 1]));
    const proposals = page.locator(".suggestion");
    await expect(proposals).toHaveCount(predictions.length);
    await proposals.first().getByRole("button", {name: "Reject"}).click();
    await proposals.first().getByRole("button", {name: "Accept & edit"}).click();
    const accepted = predictions[1];
    await page.getByLabel("Selected box class").selectOption({label: "Bird"});
    await page.getByRole("button", {name: "draw", exact: true}).click();
    const area = (await page.locator(".canvas").boundingBox())!;
    await page.mouse.move(area.x+75, area.y+70); await page.mouse.down();
    await page.mouse.move(area.x+140, area.y+125); await page.mouse.up();
    await expect(page.locator(".annotation")).toHaveCount(2);
    expect((await (await request.get(savedUrl)).json()).annotations).toEqual([]);
    await suggest.click();
    await expect(proposals).toHaveCount(predictions.length-2);
    await page.getByRole("button", {name: "Save", exact: true}).click();
    await expect(page.locator(".export-preview")).toContainText("2 saved annotations");
    await page.getByRole("button", {name: "Reload", exact: true}).click();
    await expect(proposals).toHaveCount(0);
    const saved = (await (await request.get(savedUrl)).json()).annotations;
    expect(saved).toHaveLength(2);
    expect(saved[0]).toMatchObject({id: accepted.id, source: "ai", class_id: 2});
    expect(saved[1].source).toBeUndefined();
    const pending = page.waitForEvent("download");
    await page.getByRole("button", {name: "Download COCO ZIP"}).click();
    const archive = await (await pending).path();
    const doc = JSON.parse(execFileSync("python", ["-c",
      "import sys,zipfile; sys.stdout.buffer.write(zipfile.ZipFile(sys.argv[1]).read('annotations.json'))", archive!],
      {encoding: "utf8"}));
    expect(doc.categories.map((c: {name: string}) => c.name)).toEqual(categories);
    expect(doc.annotations).toHaveLength(2);
    expect(doc.annotations[0]).toMatchObject({category_id: 3, bbox: [accepted.x, accepted.y, accepted.width, accepted.height]});
  });
}
