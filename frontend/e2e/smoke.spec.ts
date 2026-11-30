import { expect, test, type Page } from "@playwright/test";

// Fixtures: a mac8 BO study whose first admitted point has a full GitHub run (layout, timing, power, logs).
const STUDY = process.env.SMOKE_STUDY ?? "mac8-bo-s2";
const POINT = process.env.SMOKE_POINT ?? "r1-0";
const RUN = process.env.SMOKE_RUN ?? "20261127T102044Z-mac8-sky130";
const SHOTS = "../docs/handoff/tonight";

const ROUTES: [string, string][] = [
  ["home", "/"],
  ["designs", "/designs"],
  ["design", "/designs/mac8"],
  ["studies", "/studies"],
  ["study", `/studies/${STUDY}`],
  ["point", `/studies/${STUDY}/points/${POINT}`],
  ["runs", "/runs"],
  ["runs-filtered", "/runs?q=mac8&outcome=admitted&sort=wns&dir=asc"],
  ["run", `/runs/${RUN}`],
  ...["layout2d", "layout3d", "timing", "power", "logs", "floorplan", "waves", "dataflow", "engines", "stack3d"]
    .map((t) => [`run-${t}`, `/runs/${RUN}/${t}`] as [string, string]),
  ["research", "/research"],
  ["research-note", "/research/2026-11-29-macro-dose-v2-calibration#known-limitation-openroad-s-ir-numbers-snap-vias-added-2026-11-29"],
  ["tool-compare", "/tools/compare"],
  ["tool-design-space", "/tools/design-space"],
  ["tool-rtl", "/tools/rtl"],
  ["not-found", "/no/such/page"],
];

function watch(page: Page) {
  const errors: string[] = [];
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("response", (r) => { if (r.status() >= 400) errors.push(`${r.status()} ${new URL(r.url()).pathname}`); });
  return errors;
}

async function settled(page: Page) {
  await page.waitForLoadState("networkidle");
  await expect(page.getByTestId("skeleton")).toHaveCount(0);
  await expect(page.locator("main#content")).not.toBeEmpty();
}

for (const [name, path] of ROUTES) {
  test(`route ${name}: loads, reloads, no console errors`, async ({ page }) => {
    const errors = watch(page);
    await page.goto(path);
    await settled(page);
    await expect(page.locator(".crumbs")).toBeVisible();
    const crumbs = await page.locator(".crumbs").innerText();
    await page.screenshot({ path: `${SHOTS}/${name}.png` });
    await page.reload();
    await settled(page);
    expect(new URL(page.url()).pathname).toBe(new URL(path, "http://x").pathname);
    expect(await page.locator(".crumbs").innerText()).toBe(crumbs);
    expect(errors, errors.join("\n")).toEqual([]);
  });
}

test("study → point → run → layout in 3 clicks, then Back retraces it", async ({ page }) => {
  const errors = watch(page);
  await page.goto(`/studies/${STUDY}`);
  await settled(page);
  await page.getByTestId("point-row").first().click();                       // 1
  await expect(page).toHaveURL(new RegExp(`/studies/${STUDY}/points/`));
  await page.getByTestId("open-run").click();                                // 2
  await expect(page).toHaveURL(/\/runs\/[^/]+\?study=/);
  await expect(page.getByTestId("run-summary")).toBeVisible();
  await page.getByRole("link", { name: "Layout 2D" }).click();               // 3
  await expect(page).toHaveURL(/\/runs\/[^/]+\/layout2d\?/);
  await expect(page.locator("canvas").first()).toBeVisible();
  await expect(page.locator(".crumbs")).toContainText(STUDY);
  await page.waitForLoadState("networkidle");
  await page.screenshot({ path: `${SHOTS}/flow-3-clicks.png` });
  await page.goBack(); await expect(page).toHaveURL(/\/runs\/[^/]+\?study=/);
  await page.goBack(); await expect(page).toHaveURL(new RegExp(`/studies/${STUDY}/points/`));
  await page.goBack(); await expect(page).toHaveURL(new RegExp(`/studies/${STUDY}$`));
  await page.goForward(); await expect(page).toHaveURL(new RegExp(`/studies/${STUDY}/points/`));
  expect(errors, errors.join("\n")).toEqual([]);
});

test("runs table: search, sort and filter live in the URL and survive reload", async ({ page }) => {
  await page.goto("/runs");
  await settled(page);
  const total = await page.getByTestId("runs-count").innerText();
  await page.getByLabel("Search runs").fill("mac8");
  await expect(page).toHaveURL(/q=mac8/);
  await page.getByRole("button", { name: /Setup WNS/ }).click();
  await expect(page).toHaveURL(/sort=wns/);
  const filtered = await page.getByTestId("runs-count").innerText();
  expect(filtered).not.toBe(total);
  // virtualised: far fewer rows in the DOM than matches
  const rows = await page.getByTestId("run-row").count();
  expect(rows).toBeLessThan(80);
  await page.reload();
  await settled(page);
  await expect(page.getByLabel("Search runs")).toHaveValue("mac8");
  expect(await page.getByTestId("runs-count").innerText()).toBe(filtered);
});

test("⌘K palette opens a run", async ({ page }) => {
  await page.goto("/");
  await settled(page);
  await page.keyboard.press("Meta+k");
  await page.getByPlaceholder(/Search designs/).fill(RUN);
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(new RegExp(`/runs/${RUN}`));
  await page.goto("/");
  await settled(page);
  await page.keyboard.press("Meta+k");
  await page.getByPlaceholder(/Search designs/).fill(STUDY);
  await page.screenshot({ path: `${SHOTS}/palette.png` });
});
