import { test, expect } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

test("review duplicate extents without changing or blocking saved annotations", async ({ page }) => {
  await page.goto("/?project=pcb");
  const fixture = fileURLToPath(new URL("../../tests/fixtures/examiner-board.png", import.meta.url));
  await page.locator("input[name=image]").setInputFiles(fixture);
  const uploaded = page.waitForResponse(r => r.url().endsWith("/api/images") && r.status() === 201);
  await page.getByRole("button", { name: "Open image pair" }).click();
  const image = await (await uploaded).json();
  await expect(page.getByRole("status")).toContainText("Ready to annotate");
  await expect(page.locator(".extent-guide")).toContainText("entire visible defect");
  const canvas = (await page.locator(".canvas").boundingBox())!;
  for (let i = 0; i < 2; i++) {
    await page.mouse.move(canvas.x + 120, canvas.y + 120);
    await page.mouse.down();
    await page.mouse.move(canvas.x + 140, canvas.y + 145);
    await page.mouse.up();
  }
  const boxes = page.locator(".annotation");
  const warning = page.locator(".duplicate-warning");
  await expect(warning).toContainText("Boxes 1, 2 have the same class and identical bounds");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.locator(".local")).toHaveText("No unsaved changes");
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download COCO ZIP" }).click();
  const archive = await (await download).path();
  const coco = JSON.parse(execFileSync("python", ["-c",
    "import sys,zipfile; sys.stdout.buffer.write(zipfile.ZipFile(sys.argv[1]).read('annotations.json'))",
    archive!], { encoding: "utf8" }));
  const exportedImage = coco.images.find((item: { file_name: string }) => item.file_name.startsWith("images/" + image.id));
  const exported = coco.annotations.filter((item: { image_id: number }) => item.image_id === exportedImage.id);
  expect(exported).toHaveLength(2);
  expect(exported[0].bbox).toEqual(exported[1].bbox);
  await page.getByRole("button", { name: "Dismiss duplicate warning" }).click();
  await expect(warning).toHaveCount(0);
  await boxes.last().click();
  await boxes.last().press("ArrowUp");
  await expect(boxes.first()).toBeFocused();
  await expect(boxes.first()).toHaveAttribute("aria-pressed", "true");
  await boxes.first().press("ArrowDown");
  await expect(boxes.last()).toBeFocused();
  await page.getByLabel("Class for new boxes").press("ArrowDown");
  await expect(boxes.last()).toHaveAttribute("aria-pressed", "true");
  await expect(boxes.last()).toContainText("Open");
  await page.getByRole("button", { name: "Inspect selected box" }).click();
  await expect(page.locator(".toolbar span")).toHaveText("800%");
  await expect(page.locator(".local")).toHaveText("No unsaved changes");
  await page.getByRole("button", { name: "Reload", exact: true }).click();
  await expect(boxes).toHaveCount(2);
  await expect(page.locator(".local")).toHaveText("No unsaved changes");
});

test("upload pair, draw, zoom, move, resize, classify, undo and delete", async ({
  page,
}) => {
  await page.goto("/?project=pcb");
  const png = await page.evaluate(() => {
    const c = document.createElement("canvas");
    c.width = 640;
    c.height = 640;
    const ctx = c.getContext("2d")!;
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, 640, 640);
    return c.toDataURL().split(",")[1];
  });
  const file = {
    name: "pcb.png",
    mimeType: "image/png",
    buffer: Buffer.from(png, "base64"),
  };
  await page.locator("input[name=image]").setInputFiles(file);
  await page.locator("input[name=reference]").setInputFiles(file);
  await page.getByRole("button", { name: "Open image pair" }).click();
  await expect(page.getByRole("status")).toContainText("Ready to annotate");
  await expect(page.getByAltText("Defect-free PCB reference")).toBeVisible();
  const canvas = page.locator(".canvas");
  const bounds = (await canvas.boundingBox())!;
  await page.mouse.move(bounds.x + 120, bounds.y + 120);
  await page.mouse.down();
  await page.mouse.move(bounds.x + 200, bounds.y + 180);
  await expect(page.locator(".extent-guide")).toContainText("Drawing ·");
  await page.mouse.up();
  await expect(page.locator(".annotation")).toHaveCount(1);
  const coordinates = await page.locator(".coordinates").innerText();
  await page.getByRole("button", { name: "+", exact: true }).click();
  await expect(page.locator(".coordinates")).toHaveText(coordinates, {
    useInnerText: true,
  });
  await page.setViewportSize({ width: 1500, height: 1000 });
  await expect(page.locator(".coordinates")).toHaveText(coordinates, {
    useInnerText: true,
  });
  await page.getByRole("button", { name: "Fit", exact: true }).click();
  await page.getByRole("button", { name: "select", exact: true }).click();
  const fitted = (await canvas.boundingBox())!;
  const scale = Math.min((fitted.width - 40) / 640, (fitted.height - 40) / 640);
  const origin = { x: fitted.x + (fitted.width - 640 * scale) / 2,
    y: fitted.y + (fitted.height - 640 * scale) / 2 };
  const values = coordinates.match(/[\d.]+/g)!.map(Number);
  const [x, y, width, height] = values;
  const center = {
    x: origin.x + (x + width / 2) * scale,
    y: origin.y + (y + height / 2) * scale,
  };
  await page.mouse.move(center.x, center.y);
  await page.mouse.down();
  await page.mouse.move(center.x + 20, center.y + 20, { steps: 5 });
  await page.mouse.up();
  await expect(page.locator(".coordinates")).not.toHaveText(coordinates, {
    useInnerText: true,
  });
  const moved = await page.locator(".coordinates").innerText();
  const corner = {
    x: origin.x + (x + width) * scale + 20,
    y: origin.y + (y + height) * scale + 20,
  };
  await page.mouse.move(corner.x, corner.y);
  await page.mouse.down();
  await page.mouse.move(corner.x + 20, corner.y + 15, { steps: 5 });
  await expect(page.locator(".extent-guide")).toContainText("Resizing ·");
  const resizedExtent = await page.locator(".extent-guide strong").innerText();
  await page.mouse.up();
  await expect(page.locator(".extent-guide strong")).toHaveText(resizedExtent.replace("Resizing", "Selected"));
  await expect(page.locator(".coordinates")).not.toHaveText(moved, {
    useInnerText: true,
  });
  // Continue past the image corner. Both edges should stop at the last image coordinate.
  await page.mouse.move(corner.x + 20, corner.y + 15);
  await page.mouse.down();
  await page.mouse.move(origin.x + 640 * scale + 10, origin.y + 640 * scale + 10, { steps: 6 });
  await page.mouse.up();
  const saving = page.waitForResponse(r => r.request().method() === "PUT" && r.url().endsWith("/annotations"));
  await page.getByRole("button", { name: "Save", exact: true }).click();
  const saved = await saving;
  expect(saved.status()).toBe(200);
  const [edge] = (await saved.json()).annotations;
  for (const endpoint of [edge.x + edge.width, edge.y + edge.height]) {
    expect(endpoint).toBeCloseTo(640, 8);
    expect(endpoint).toBeLessThanOrEqual(640);
  }
  await page.getByLabel("Selected box class").selectOption("3");
  await expect(page.locator(".annotation")).toContainText("Spur");
  await page.getByRole("button", { name: "Delete selected" }).click();
  await expect(page.locator(".annotation")).toHaveCount(0);
  await page.getByRole("button", { name: "Undo", exact: true }).click();
  await expect(page.locator(".annotation")).toHaveCount(1);
  await page.getByRole("button", { name: "Redo", exact: true }).click();
  await expect(page.locator(".annotation")).toHaveCount(0);
});

test("saved boxes survive refresh and reload protects unsaved changes", async ({
  page,
}) => {
  await page.route("**/api/model/readiness", route => route.fulfill({
    status: 503, json: {detail: "Inference unavailable: mount best.pt or set MODEL_PATH."}
  }));
  await page.goto("/?project=pcb");
  const image = await page.evaluate(async () => {
    const canvas = document.createElement("canvas");
    canvas.width = 640;
    canvas.height = 640;
    const blob = await new Promise<Blob>((resolve) =>
      canvas.toBlob((b) => resolve(b!)),
    );
    const form = new FormData();
    form.append("image", blob, "persistence.png");
    return (await fetch("/api/images", { method: "POST", body: form })).json();
  });
  await page.reload();
  await page.getByLabel("Previously uploaded images").selectOption(image.id);
  await expect(page.getByRole("status")).toContainText("Ready to annotate");
  await expect(page.getByRole("alert")).toContainText("AI suggestions unavailable.");
  await expect(page.getByRole("alert")).toContainText("best.pt");
  await expect(page.getByRole("button", {name:"Suggest defects"})).toBeDisabled();
  const bounds = (await page.locator(".canvas").boundingBox())!;
  await page.mouse.move(bounds.x + 100, bounds.y + 100);
  await page.mouse.down();
  await page.mouse.move(bounds.x + 180, bounds.y + 160);
  await page.mouse.up();
  await expect(page.locator(".local")).toHaveText("Unsaved changes");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.locator(".local")).toHaveText("No unsaved changes");
  const saved = await page.request.get(
    `/api/images/${image.id}/annotations`,
  );
  expect((await saved.json()).annotations).toHaveLength(1);
  await page.reload();
  await page.getByLabel("Previously uploaded images").selectOption(image.id);
  await expect(page.locator(".annotation")).toHaveCount(1);
  await page.locator(".annotation").click();
  await page.getByRole("button", { name: "Delete selected" }).click();
  page.once("dialog", (dialog) => dialog.dismiss());
  await page.getByRole("button", { name: "Reload", exact: true }).click();
  await expect(page.locator(".annotation")).toHaveCount(0);
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Reload", exact: true }).click();
  await expect(page.locator(".annotation")).toHaveCount(1);
  await expect(page.locator(".local")).toHaveText("No unsaved changes");
});

test('COCO download warns about unsaved edits and exports persisted data', async ({page}) => {
  await page.goto('/?project=pcb');
  const image = await page.evaluate(async () => {
    const canvas=document.createElement('canvas');canvas.width=64;canvas.height=64;
    const blob=await new Promise<Blob>(r=>canvas.toBlob(b=>r(b!)));
    const form=new FormData();form.append('image',blob,'export.png');
    return (await fetch('/api/images',{method:'POST',body:form})).json();
  });
  await page.reload();
  await page.getByLabel('Previously uploaded images').selectOption(image.id);
  await expect(page.getByRole('status')).toContainText('Ready to annotate');
  const bounds=(await page.locator('.canvas').boundingBox())!;
  await page.mouse.move(bounds.x+80,bounds.y+80);await page.mouse.down();
  await page.mouse.move(bounds.x+160,bounds.y+160);await page.mouse.up();
  page.once('dialog',dialog=>dialog.dismiss());
  await page.getByRole('button',{name:'Download COCO ZIP'}).click();
  await expect(page.locator('.local')).toHaveText('Unsaved changes');
  page.once('dialog',dialog=>dialog.accept());
  const pending=page.waitForEvent('download');
  await page.getByRole('button',{name:'Download COCO ZIP'}).click();
  const download=await pending;
  expect(download.suggestedFilename()).toBe('pcbguard-coco.zip');
  expect(await download.failure()).toBeNull();
  const coco = JSON.parse(execFileSync("python", ["-c",
    "import sys,zipfile; sys.stdout.buffer.write(zipfile.ZipFile(sys.argv[1]).read('annotations.json'))",
    (await download.path())!], { encoding: "utf8" }));
  const entry = coco.images.find((i: {file_name: string}) => i.file_name.startsWith("images/" + image.id));
  expect(coco.annotations.filter((a: {image_id: number}) => a.image_id === entry.id)).toHaveLength(0);
  const saved=await page.request.get(`/api/images/${image.id}/annotations`);
  expect((await saved.json()).annotations).toHaveLength(0);
  await expect(page.locator('.annotation')).toHaveCount(1);
});

test("COCO scope previews saved counts and detects a changed selection before download", async ({page, request}) => {
  await page.goto("/?project=pcb");
  const scope = page.getByLabel("Export scope");
  const counts = page.locator(".export-preview");
  const button = page.getByRole("button", {name: "Download COCO ZIP"});
  await expect(scope).toHaveValue("uploads");
  await scope.selectOption("completed-study");
  const study = await (await request.get("/api/export/coco/preview?scope=completed-study")).json();
  await expect(counts).toHaveText(`${study.images} images · ${study.annotations} saved annotations`);
  await expect(page.getByText("Keep study images private.", {exact: false})).toBeVisible();
  const studyDownload = page.waitForEvent("download");
  await button.click();
  expect((await studyDownload).suggestedFilename()).toBe("pcbguard-completed-study-coco.zip");
  await scope.selectOption("uploads");
  const before = await (await request.get("/api/export/coco/preview?scope=uploads")).json();
  await expect(counts).toHaveText(`${before.images} images · ${before.annotations} saved annotations`);
  const fixture = fileURLToPath(new URL("../../tests/fixtures/examiner-board.png", import.meta.url));
  await page.locator("input[name=image]").setInputFiles(fixture);
  // Another client commits an upload after this browser has seen its preview.
  const response = await page.evaluate(async () => {
    const form = new FormData();
    form.append("image", document.querySelector<HTMLInputElement>("input[name=image]")!.files![0]);
    return (await fetch("/api/images", { method: "POST", body: form })).status;
  });
  expect(response).toBe(201);
  await button.click();
  await expect(page.getByText("Saved counts changed.", {exact: false})).toBeVisible();
  await expect(counts).toHaveText(`${before.images + 1} images · ${before.annotations} saved annotations`);
  const download = page.waitForEvent("download");
  await button.click();
  expect(await (await download).failure()).toBeNull();
});
