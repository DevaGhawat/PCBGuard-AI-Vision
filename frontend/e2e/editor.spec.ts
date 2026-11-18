import { test, expect } from "@playwright/test";
test("upload pair, draw, zoom, move, resize, classify, undo and delete", async ({
  page,
}) => {
  await page.goto("http://127.0.0.1:5173");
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
  await page.mouse.up();
  await expect(page.locator(".annotation")).toHaveCount(1);
  const coordinates = await page.locator(".coordinates").innerText();
  await page.getByRole("button", { name: "+", exact: true }).click();
  await expect(page.locator(".coordinates")).toHaveText(coordinates, { useInnerText: true });
  await page.setViewportSize({ width: 1500, height: 1000 });
  await expect(page.locator(".coordinates")).toHaveText(coordinates, { useInnerText: true });
  await page.getByRole("button", { name: "Fit", exact: true }).click();
  await page.getByRole("button", { name: "select", exact: true }).click();
  const fitted = (await canvas.boundingBox())!;
  const scale = Math.min((fitted.width - 40) / 640, (fitted.height - 40) / 640);
  const values = coordinates.match(/[\d.]+/g)!.map(Number);
  const [x, y, width, height] = values;
  const center = { x: fitted.x + 20 + (x + width / 2) * scale, y: fitted.y + 20 + (y + height / 2) * scale };
  await page.mouse.move(center.x, center.y);
  await page.mouse.down();
  await page.mouse.move(center.x + 20, center.y + 20, { steps: 5 });
  await page.mouse.up();
  await expect(page.locator('.coordinates')).not.toHaveText(coordinates, { useInnerText: true });
  const moved = await page.locator('.coordinates').innerText();
  const corner = { x: fitted.x + 20 + (x + width) * scale + 20, y: fitted.y + 20 + (y + height) * scale + 20 };
  await page.mouse.move(corner.x, corner.y);
  await page.mouse.down();
  await page.mouse.move(corner.x + 20, corner.y + 15, { steps: 5 });
  await page.mouse.up();
  await expect(page.locator('.coordinates')).not.toHaveText(moved, { useInnerText: true });
  await page.getByLabel("Selected box class").selectOption("3");
  await expect(page.locator(".annotation")).toContainText("Spur");
  await page.getByRole("button", { name: "Delete selected" }).click();
  await expect(page.locator(".annotation")).toHaveCount(0);
  await page.getByRole("button", { name: "Undo", exact: true }).click();
  await expect(page.locator(".annotation")).toHaveCount(1);
  await page.getByRole("button", { name: "Redo", exact: true }).click();
  await expect(page.locator(".annotation")).toHaveCount(0);
});

