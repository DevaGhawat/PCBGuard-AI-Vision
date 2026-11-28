import { expect, test } from "@playwright/test";
import { randomUUID } from "node:crypto";
import { fileURLToPath } from "node:url";

test("themes, project search and live category preview survive navigation", async ({ page }) => {
  const name = "Inventory " + randomUUID();
  await page.goto("/");
  await expect(page).toHaveTitle(/Annotra/);
  await page.getByRole("button", {name: "Light"}).click();
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await page.getByLabel("Project name").fill(name);
  await page.getByLabel("Categories · one per line").fill("Clip\nCable");
  await expect(page.locator(".create-project .chip")).toHaveText(["Clip", "Cable"]);
  await page.getByRole("button", {name: "Create project"}).click();
  await expect(page.locator(".crumb")).toHaveText(name);
  await expect(page.getByRole("link",{name:"Annotra home"})).toHaveAttribute("href","/");
  await page.getByRole("link", {name: "Projects",exact:true}).click();
  await page.getByLabel("Search projects").fill(name);
  await expect(page.locator(".project-card")).toHaveCount(1);
  await expect(page.locator(".project-card")).toContainText("0 saved annotations");
  await page.getByRole("link",{name,exact:true}).click();
  await expect(page.getByRole("button",{name:"Dark",exact:true})).toBeVisible();
});

test("thumbnail navigation protects edits and keyboard tools respect input and modal focus", async ({page, request}) => {
  const project = await (await request.post("/api/projects",{data:{name:"Shortcut check",categories:["Object"]}})).json();
  await page.setViewportSize({width:1280,height:800});
  await page.goto("/?project=" + project.id);
  const photo = fileURLToPath(new URL("../../tests/fixtures/examiner-board.png",import.meta.url));
  const gallery = page.locator(".thumbs button");
  for (let i=0; i<2; i++) {
    await page.locator("input[name=image]").setInputFiles(photo);
    await page.getByRole("button",{name:"Open image",exact:true}).click();
    await expect(gallery).toHaveCount(i+1);
  }
  await expect(gallery.first()).toHaveAttribute("aria-pressed","true");
  await page.getByText("Manage categories",{exact:true}).click();
  const input = page.getByLabel("Category name",{exact:true});
  await input.fill("vbhf?");
  await input.press("v");
  await expect(page.getByRole("button",{name:"draw",exact:true})).toHaveAttribute("aria-pressed","true");
  await page.locator(".context strong").click();
  await page.keyboard.press("?");
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("v");
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page.keyboard.press("h");
  await expect(page.getByRole("button",{name:"pan",exact:true})).toHaveAttribute("aria-pressed","true");
  await page.keyboard.press("v");
  await expect(page.getByRole("button",{name:"select",exact:true})).toHaveAttribute("aria-pressed","true");
  await page.keyboard.press("b");
  const canvas = (await page.locator(".canvas").boundingBox())!;
  await page.mouse.move(canvas.x+60,canvas.y+60);
  await page.mouse.down(); await page.mouse.move(canvas.x+120,canvas.y+95); await page.mouse.up();
  await expect(page.locator(".annotation")).toHaveCount(1);
  page.once("dialog", dialog => dialog.dismiss());
  await gallery.last().click();
  await expect(gallery.first()).toHaveAttribute("aria-pressed","true");
  await page.keyboard.press("Delete");
  await expect(page.locator(".annotation")).toHaveCount(0);
  await page.keyboard.press("Control+z");
  await expect(page.locator(".annotation")).toHaveCount(1);
  await page.keyboard.press("Control+Shift+z");
  await expect(page.locator(".annotation")).toHaveCount(0);
  await page.keyboard.press("Control+z");
  const coordinates = await page.locator(".annotation small").innerText();
  await page.keyboard.press("+"); await page.keyboard.press("-"); await page.keyboard.press("f");
  let releaseSave!: () => void;
  const holdSave = new Promise<void>(resolve => { releaseSave = resolve; });
  await page.route("**/annotations?*", async route => {
    await holdSave;
    await route.continue();
  }, {times:1});
  const saving = page.waitForRequest(r => r.method() === "PUT" && r.url().includes("/annotations?"));
  await page.keyboard.press("Control+s");
  await saving;
  try {
    await expect(page.locator(".local")).toHaveText("Saving…");
    await expect(page.locator(".library")).toHaveJSProperty("inert", true);
    expect(await input.evaluate(el => { el.focus(); return document.activeElement === el; })).toBe(false);
  } finally { releaseSave(); }
  await expect(page.locator(".local")).toHaveText("No unsaved changes");
  await expect(page.locator(".library")).toHaveJSProperty("inert", false);
  await page.setViewportSize({width:1440,height:900});
  await gallery.last().click();
  await expect(page.locator(".annotation")).toHaveCount(0);
  await gallery.first().click();
  await expect(page.locator(".annotation small")).toHaveText(coordinates);
});
