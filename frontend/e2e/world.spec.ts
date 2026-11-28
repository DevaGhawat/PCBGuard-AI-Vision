import { expect, test } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

test("conflicts follow pending suggestions across review, refresh, image and project changes", async ({page, request}) => {
  const create = async (name: string, categories: string[]) =>
    (await (await request.post("/api/projects", {data: {name, categories}})).json()).id;
  const indoor = await create("Conflict review", ["Cup", "Bottle"]);
  const next = await create("Another vocabulary", ["Leaf", "Seed"]);
  const file = fileURLToPath(new URL("../../tests/fixtures/examiner-board.png", import.meta.url));
  let overlap = true;
  const categories = ["Cup", "Bottle"];
  await page.route(/\/api\/model\/readiness\?project_id=/, route => route.fulfill({json: {status: "ready", categories}}));
  await page.route(/\/predict\?project_id=/, route => route.fulfill({json: {categories, predictions: [0, 1].map(i => ({
    id: "5536af08-a78b-4a3b-930a-3121740d12f" + i, class_id: i, confidence: i ? .35 : .44,
    x: overlap ? i : 100*i, y: 0, width: 80, height: 60,
  }))}}));
  await page.goto("/?project=" + indoor);
  await page.getByRole("button", {name: "Load AI assistant"}).click();
  const suggest = page.getByRole("button", {name: "Suggest objects"});
  const upload = async () => {
    await page.locator("input[name=image]").setInputFiles(file);
    await page.getByRole("button", {name: "Open image", exact: true}).click();
    await expect(suggest).toBeEnabled();
    return page.getByLabel("Previously uploaded images").inputValue();
  };
  const firstImage = await upload();
  await suggest.click();
  const warning = page.locator(".conflict-warning");
  await expect(warning).toContainText("Cup · 44%");
  await expect(warning).toContainText("Bottle · 35%");
  const proposals = page.locator(".suggestion");
  await proposals.filter({hasText: "Bottle"}).getByRole("button", {name: "Accept & edit"}).click();
  await expect(warning).toHaveCount(0);
  await expect(proposals).toHaveCount(1);
  await expect(proposals).toContainText("Cup");
  await expect(page.locator(".annotation")).toContainText("Bottle");
  await page.getByRole("button", {name: "Undo", exact: true}).click();
  await expect(warning).toBeVisible();
  overlap = false;
  await suggest.click();
  await expect(warning).toHaveCount(0);
  await expect(proposals).toHaveCount(2);
  overlap = true;
  await suggest.click();
  await expect(warning).toBeVisible();
  expect(await upload()).not.toBe(firstImage);
  await expect(proposals).toHaveCount(0);
  await expect(warning).toHaveCount(0);
  await suggest.click();
  await expect(warning).toBeVisible();
  await page.getByLabel("Previously uploaded images").selectOption(firstImage);
  await expect(proposals).toHaveCount(0);
  await expect(warning).toHaveCount(0);
  await suggest.click();
  await expect(warning).toBeVisible();
  await page.goto("/?project=" + next);
  await expect(page.getByRole("button", {name: "Load AI assistant"})).toBeVisible();
  await expect(proposals).toHaveCount(0);
  await expect(warning).toHaveCount(0);
});

test("category edits retain reviewed boxes and invalidate pending and in-flight suggestions", async ({page, request}) => {
  const categories = ["Leaf", "Bud"];
  const project = await (await request.post("/api/projects", {data: {name: "Garden review", categories}})).json();
  const scope = "?project_id=" + project.id;
  const labels = async () => (await (await request.get("/api/projects/" + project.id)).json()).categories;
  await page.route("**/api/model/readiness" + scope, async route =>
    route.fulfill({json: {status: "ready", categories: await labels()}}));
  let hold: Promise<void> | undefined;
  let release!: () => void;
  await page.route("**/predict" + scope, async route => {
    const vocabulary = await labels();
    if (hold) await hold;
    await route.fulfill({json: {categories: vocabulary, predictions: [0, 1].map(i => ({
      id: "5536af08-a78b-4a3b-930a-3121740d12f" + i, class_id: i, confidence: .8,
      x: 1 + 20*i, y: 2, width: 10, height: 10,
    }))}});
  });
  await page.goto("/?project=" + project.id);
  await page.locator("input[name=image]").setInputFiles(fileURLToPath(new URL("../../tests/fixtures/examiner-board.png", import.meta.url)));
  await page.getByRole("button", {name: "Open image", exact: true}).click();
  const load = page.getByRole("button", {name: "Load AI assistant"});
  const suggest = page.getByRole("button", {name: "Suggest objects"});
  await load.click();
  await suggest.click();
  const proposals = page.locator(".suggestion");
  await proposals.first().getByRole("button", {name: "Accept & edit"}).click();
  await expect(proposals).toHaveCount(1);
  hold = new Promise<void>(resolve => { release = resolve; });
  const fetching = page.waitForRequest("**/predict" + scope);
  await suggest.click();
  await fetching;
  await expect(page.locator(".library")).toHaveJSProperty("inert", true);
  const secondTab = await page.context().newPage();
  await secondTab.goto("/?project=" + project.id);
  await secondTab.getByText("Manage categories", {exact: true}).click();
  await secondTab.getByLabel("Category to edit").selectOption("0");
  await expect(secondTab.getByText(/Renaming changes the label/)).toBeVisible();
  await secondTab.getByLabel("Category name", {exact: true}).fill("Foliage");
  await secondTab.getByRole("button", {name: "Rename category"}).click();
  await expect(load).toBeVisible();
  release();
  await expect(page.locator(".library")).toHaveJSProperty("inert", false);
  await expect(proposals).toHaveCount(0);
  await expect(page.locator(".annotation")).toContainText("Foliage");
  await expect(page.locator(".local")).toHaveText("Unsaved changes");
  const otherLabels = secondTab.getByLabel("Class for new boxes").locator("option");
  await expect(otherLabels).toHaveText(["Foliage", "Bud"]);
  await page.getByText("Manage categories", {exact: true}).click();
  await page.getByLabel("Category name", {exact: true}).fill("Flower");
  await page.getByRole("button", {name: "Add category"}).click();
  await expect(page.getByLabel("Class for new boxes").locator("option")).toHaveText(["Foliage","Bud","Flower"]);
  await expect(otherLabels).toHaveText(["Foliage", "Bud", "Flower"]);
  await load.click();
  await suggest.click();
  await expect(proposals).toContainText("Bud");
});

for (const real of [false, true]) {
  test(`review custom suggestions alongside manual boxes (${real ? "real CPU" : "fixture"})`, async ({page, request}) => {
    const photo = process.env.PCBGUARD_WORLD_SMOKE_IMAGE;
    test.skip(real && !photo, "Set PCBGUARD_WORLD_SMOKE_IMAGE to the private cat-and-dog smoke photo");
    test.setTimeout(120000);
    const categories = ["Dog", "Cat", "Bird"];
    const project = await (await request.post("/api/projects", {data: {name: "Animal review", categories}})).json();
    const scope = "?project_id=" + project.id;
    if (!real) {
      await page.route("**/api/model/readiness" + scope, route => route.fulfill({json: {status: "ready", categories}}));
      await page.route(/\/predict\?project_id=/, route => route.fulfill({json: {categories, predictions: [0, 1].map(i => ({
        id: "5536af08-a78b-4a3b-930a-3121740d12f" + i, class_id: i, confidence: .85,
        x: i, y: 0, width: 80, height: 60,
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
    const warning = page.locator(".conflict-warning");
    await expect(warning).toContainText("Possible label conflict");
    await expect(warning).toContainText("Dog");
    await expect(warning).toContainText("Cat");
    // On the real photo the first (foreground dog) proposal is independent of the cat/dog pair.
    const rejectedIndex = real ? predictions.findIndex((p: {class_id: number}) => p.class_id === 1) : 0;
    await proposals.nth(rejectedIndex).getByRole("button", {name: "Reject"}).click();
    await expect(warning).toHaveCount(0);
    await proposals.first().getByRole("button", {name: "Accept & edit"}).click();
    const accepted = predictions[rejectedIndex === 0 ? 1 : 0];
    await page.getByLabel("Selected box class").selectOption({label: "Bird"});
    await page.getByRole("button", {name: "draw", exact: true}).click();
    const area = (await page.locator(".canvas").boundingBox())!;
    const center = {x: area.x + area.width / 2, y: area.y + area.height / 2};
    await page.mouse.move(center.x-30, center.y-25); await page.mouse.down();
    await page.mouse.move(center.x+35, center.y+30); await page.mouse.up();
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
    expect(saved.map((b: {id: string}) => b.id)).not.toContain(predictions[rejectedIndex].id);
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
