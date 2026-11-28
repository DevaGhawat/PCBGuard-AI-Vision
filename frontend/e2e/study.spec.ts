import { expect, test } from "@playwright/test";
import { createHash, randomUUID } from "node:crypto";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { join } from "node:path";

test("timed study locks manual AI, resumes recorded edits and confirms both conditions", async ({page, request}) => {
  const fixtureDir = process.env.PCBGUARD_E2E_STUDY_DIR;
  test.skip(!!process.env.PLAYWRIGHT_BASE_URL && !fixtureDir, "Requires a disposable backend with an explicit synthetic study directory");
  await page.goto("/");
  const jpeg = Buffer.from(await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 256;
    return canvas.toDataURL("image/jpeg").split(",")[1];
  }), "base64");
  const dir = fixtureDir || fileURLToPath(new URL("../../storage/browser-study-fixtures",import.meta.url));
  await mkdir(dir,{recursive:true});
  const assignments = [];
  for (const condition of ["A","B"]) {
    const original_id = "synthetic_" + randomUUID().replaceAll("-","");
    const hashes: Record<string, string> = {};
    for (const role of ["tested","reference"]) {
      let pixels = jpeg;
      if (condition === "B" && process.env.PCBGUARD_REAL_AI === "1") {
        const directory = role === "tested" ? "images" : "references";
        // Another excluded smoke overlay keeps the warm-up pixels distinct.
        const file = "../../data/processed/deeppcb/" + directory + "/val/group00041__00041003.jpg";
        pixels = await readFile(fileURLToPath(new URL(file, import.meta.url)));
      }
      await writeFile(join(dir,original_id+"-"+role+".jpg"),pixels);
      hashes[role+"_sha256"] = createHash("sha256").update(pixels).digest("hex");
    }
    assignments.push({original_id,condition,...hashes});
  }
  const warmupId = "group00041__00041002";
  if (process.env.PCBGUARD_REAL_AI === "1") {
    const file = "../../data/processed/deeppcb/images/val/" + warmupId + ".jpg";
    const pixels = await readFile(fileURLToPath(new URL(file, import.meta.url)));
    await writeFile(join(dir,warmupId+"-tested.jpg"),pixels);
    const warmup = {original_id:warmupId, tested_sha256:createHash("sha256").update(pixels).digest("hex")};
    await writeFile(join(dir,"plan.json"),JSON.stringify({assignments,warmup,excluded_ids:[warmupId]}));
    expect(await (await request.post("/api/study/warmup")).json()).toEqual({status:"ready"});
  } else {
    await writeFile(join(dir,"plan.json"),JSON.stringify({assignments}));
  }
  await page.goto("/?study=1");
  const button = (name: string) => page.getByRole("button",{name,exact:true});
  await expect(page.locator("header .brand")).toHaveText(/Annotra/);
  await expect(page.locator("header a, header nav")).toHaveCount(0);
  await button("Prepare image pair").click();
  await expect(page.locator(".canvas")).toBeHidden();
  await button("Start annotation").click();
  await expect(page.locator(".canvas")).toBeVisible();
  await expect(page.locator(".extent-guide, .duplicate-warning")).toHaveCount(0);
  await expect(button("Inspect selected box")).toHaveCount(0);
  await expect(button("Suggest defects")).toHaveCount(0);
  const next = async () => (await request.get("/api/study/next")).json();
  const trial = (await next()).session;
  await button("Light").click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await expect(page).toHaveURL(/\?study=1$/);
  await expect(page.locator(".canvas")).toBeVisible();
  await expect(button("Suggest defects")).toHaveCount(0);
  expect((await next()).session).toMatchObject({id:trial.id, status:"running"});
  expect((await request.post("/api/images/"+trial.image.id+"/predict")).status()).toBe(403);
  let releaseDraw!: () => void;
  const holdDraw = new Promise<void>(resolve => { releaseDraw = resolve; });
  await page.route("**/events", async route => {
    if (route.request().postDataJSON().kind === "draw") await holdDraw;
    await route.continue();
  });
  const bounds = (await page.locator(".canvas").boundingBox())!;
  await page.mouse.move(bounds.x+50,bounds.y+60);
  await page.mouse.down();
  await page.mouse.move(bounds.x+100,bounds.y+120);
  await page.mouse.up();
  try {
    await expect(page.locator(".library")).toHaveJSProperty("inert", true);
    const pause = (await button("Pause").boundingBox())!;
    await page.mouse.click(pause.x + pause.width / 2, pause.y + pause.height / 2);
    await expect(page.locator(".canvas")).toBeVisible();
  } finally { releaseDraw(); }
  await expect(page.locator(".library")).toHaveJSProperty("inert", false);
  expect((await next()).session.status).toBe("running");
  await expect(page.locator(".annotation")).toHaveCount(1);
  await page.evaluate(() => window.dispatchEvent(new Event("blur")));
  await expect(button("Resume annotation")).toBeEnabled();
  await expect(page.locator(".canvas")).toBeHidden();
  const paused = (await next()).session;
  expect(paused.status).toBe("paused");
  expect(paused.active_ms).toBeGreaterThan(0);
  await page.reload();
  await expect(button("Resume annotation")).toBeEnabled();
  expect((await next()).session.active_ms).toBe(paused.active_ms);
  await button("Resume annotation").click();
  await expect(page.locator(".annotation")).toHaveCount(1);
  await button("Undo").click();
  await expect(page.locator(".annotation")).toHaveCount(0);
  await button("Redo").click();
  await expect(page.locator(".annotation")).toHaveCount(1);
  await button("Confirm final annotations").click();
  await button("Next assignment").click();
  expect((await (await request.get("/api/images/"+trial.image.id+"/annotations")).json()).annotations).toHaveLength(1);
  await button("Prepare image pair").click();
  await button("Start annotation").click();
  if (process.env.PCBGUARD_REAL_AI !== "1") {
    await expect(page.getByRole("alert")).toContainText("Warm up the study detector");
    return;
  }
  await expect(button("Suggest defects")).toBeEnabled();
  await expect(button("Confirm final annotations")).toBeDisabled();
  await page.route("**/events", async route => {
    if (route.request().postDataJSON().kind !== "suggest") return route.continue();
    const response = await route.fetch();
    await new Promise(resolve => setTimeout(resolve, 350));
    await route.fulfill({response});
  });
  const prediction = page.waitForResponse(r => r.url().endsWith("/events") && r.request().postDataJSON()?.kind === "suggest");
  await button("Suggest defects").click();
  const response = await prediction;
  expect(response.status()).toBe(200);
  const atRequest = await response.json();
  const proposals = atRequest.predictions;
  expect(proposals.length).toBeGreaterThan(1);
  const accept = page.waitForResponse(r => r.url().endsWith("/events") && r.request().postDataJSON()?.kind === "accept");
  await button("Accept & edit").first().click();
  const accepted = await (await accept).json();
  expect(accepted.active_ms - atRequest.active_ms).toBeGreaterThanOrEqual(350);
  expect(accepted.uncertain).toBe(false);
  const corrected = (proposals[0].class_id + 1) % 6;
  await page.getByLabel("Selected box class").selectOption(String(corrected));
  for (const _ of proposals.slice(1)) await button("Reject").first().click();
  await expect(page.getByText("No pending suggestions.", {exact:true})).toBeVisible();
  const reviewed = (await next()).session;
  expect(reviewed.history.present[0]).toMatchObject({class_id:corrected,source:"ai"});
  expect(reviewed.rejected).toHaveLength(proposals.length-1);
  await button("Confirm final annotations").click();
  await button("Next assignment").click();
  await expect(page.getByText("No pending assignment.")).toBeVisible();
});
