import { expect, test } from "@playwright/test";
import { randomUUID } from "node:crypto";
import { execFileSync } from "node:child_process";

test("create, draw, correct, reopen, export and delete a custom label", async ({ page }) => {
  const name = "Garden " + randomUUID();
  const categories = ["Leaf", "Bud", "Seed", "Fruit", "Root", "Branch", "Flower head"];
  const aiRequests: string[] = [];
  page.on("request", req => {
    if (/\/api\/model\/readiness|\/predict\b/.test(req.url())) aiRequests.push(req.url());
  });
  await page.goto("/");
  await page.getByLabel("Project name").fill(name);
  await page.getByLabel("Categories").fill(categories.join("\n"));
  await page.getByRole("button", { name: "Create project" }).click();
  await expect(page.getByLabel("Class for new boxes")).toBeVisible();
  await expect(page.getByRole("button", { name: "Suggest defects" })).toHaveCount(0);
  expect(aiRequests).toEqual([]);
  await page.route(/\/api\/model\/readiness\?project_id=/, route => route.fulfill({
    status: 503, json: {detail: "YOLO-World requires the local yolov8s-worldv2.pt file."},
  }));
  await page.getByRole("button", {name: "Load AI assistant"}).click();
  await expect(page.getByRole("alert")).toContainText("Manual annotation is available.");
  const png = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 360; canvas.height = 240;
    const ctx = canvas.getContext("2d")!;
    ctx.fillStyle = "green"; ctx.fillRect(40, 40, 80, 60);
    return canvas.toDataURL().split(",")[1];
  });
  await page.locator("input[name=image]").setInputFiles({ name: "garden.png", mimeType: "image/png", buffer: Buffer.from(png, "base64") });
  await page.getByRole("button", { name: "Open image", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Ready to annotate");
  const imageId = await page.getByLabel("Previously uploaded images").inputValue();
  await page.getByLabel("Class for new boxes").selectOption({label: "Branch"});
  const bounds = (await page.locator(".canvas").boundingBox())!;
  const center = {x: bounds.x + bounds.width / 2, y: bounds.y + bounds.height / 2};
  await page.mouse.move(center.x - 40, center.y - 30);
  await page.mouse.down();
  await page.mouse.move(center.x + 40, center.y + 30);
  await page.mouse.up();
  await expect(page.locator(".annotation")).toContainText("Branch");
  await page.getByLabel("Selected box class").selectOption({label: "Flower head"});
  const save = page.getByRole("button", { name: "Save", exact: true });
  await save.click();
  await expect(page.locator(".export-preview")).toHaveText("1 images · 1 saved annotations");
  await page.getByRole("link", { name: "Projects", exact: true }).click();
  await page.getByRole("link", { name, exact: true }).click();
  await page.getByLabel("Previously uploaded images").selectOption(imageId);
  await expect(page.locator(".annotation")).toContainText("Flower head");
  const pending = page.waitForEvent("download");
  await page.getByRole("button", {name: "Download COCO ZIP"}).click();
  const download = await pending;
  const doc = JSON.parse(execFileSync("python", ["-c",
    "import json,sys,zipfile; z=zipfile.ZipFile(sys.argv[1]); print(z.read('annotations.json').decode())",
    (await download.path())!], { encoding: "utf8" }));
  expect(doc.categories.map((c: {name: string}) => c.name)).toEqual(categories);
  expect(doc.images).toHaveLength(1);
  expect(doc.annotations).toHaveLength(1);
  expect(doc.annotations[0].category_id).toBe(7);
  await page.locator(".annotation").click();
  await page.getByRole("button", { name: "Delete selected" }).click();
  await save.click();
  await expect(page.locator(".export-preview")).toHaveText("1 images · 0 saved annotations");
  await page.getByRole("button", { name: "Reload", exact: true }).click();
  await expect(page.locator(".annotation")).toHaveCount(0);
  expect(aiRequests).toHaveLength(1);
});
