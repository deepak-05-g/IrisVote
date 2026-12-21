import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { mkdir } from "node:fs/promises";
import { join } from "node:path";
import { once } from "node:events";
import { fileURLToPath } from "node:url";
import test from "node:test";
import { chromium } from "playwright-core";

// Use a fresh checkout if supplied. Pipe credentials in memory only.
test("Windows launcher, six real scenarios, role gates and responsive screens", { timeout: 480000 }, async () => {
  const launcher = spawn("cmd.exe", ["/d", "/c", ".\\Start-Demo.bat"], {
    cwd: process.env.IRISVOTE_DEMO_ROOT || fileURLToPath(new URL("../../", import.meta.url)),
    windowsHide: true, stdio: ["pipe", "pipe", "inherit"],
    env: { ...process.env, IRIS_DEMO_NO_BROWSER: "1", IRIS_DEMO_TEST_STDIN: "1" },
  });
  const stopped = once(launcher, "close");
  let browser;
  try {
    let output = "";
    for await (const chunk of launcher.stdout.iterator({ destroyOnReturn: false })) {
      output += chunk;
      if (output.includes("Ctrl+C")) break;
    }
    const origin = output.match(/http:\/\/127\.0\.0\.1:\d+/)?.[0];
    assert(origin, "Launcher failed to announce the URL");
    const credentials = Object.fromEntries([...output.matchAll(/Temporary login \| (\w+) \| (\w+)/g)].map(m => [m[1], m[2]]));
    output = "";
    browser = await chromium.launch(process.env.IRISVOTE_CHROME_EXECUTABLE
      ? { executablePath: process.env.IRISVOTE_CHROME_EXECUTABLE } : { channel: "chrome" });
    const page = await browser.newPage({ viewport: { width: 1360, height: 970 } });
    page.setDefaultTimeout(8000);
    page.on("dialog", dialog => dialog.accept());
    const failures = [];
    page.on("pageerror", err => failures.push(err.name));
    page.on("request", req => {
      if (req.url().startsWith("http") && !req.url().startsWith(origin+"/")) failures.push("nonlocal request");
    });
    const shots = process.env.IRISVOTE_SHOTS;
    if (shots) await mkdir(shots, { recursive: true });
    const button = name => page.getByRole("button", { name, exact: true });
    const link = name => page.getByRole("link", { name, exact: true });
    const nav = name => page.getByRole("navigation", { name: "Workspace" }).getByRole("link", { name, exact: true }).click();
    async function capture(name) {
      await page.evaluate(() => { window.scrollTo(0, 0); return document.fonts.ready; });
      if (shots) await page.screenshot({ path: join(shots, name+".png"), fullPage: true });
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), "Overflow on " + name);
    }
    async function login(role) {
      await page.getByLabel("Username or email").fill(role);
      await page.getByLabel("Password").fill(credentials[role]);
      await button("Sign in").click();
      await button("Sign out").waitFor();
    }
    assert((await page.request.get(origin+"/health/ready")).ok());
    await page.goto(origin);
    await capture("landing");
    await link("Launch Demo").click();
    await capture("login");
    await login("reviewer");
    for (const [label, expected] of [["A","No earlier samples"],["B","No potential match"],["A","Review required"],["poor","Contrast is too low"]]) {
      await button(label === "poor" ? "Test low contrast" : "Run sample "+label).first().click();
      await page.locator(".outcome").filter({ hasText: expected }).waitFor();
    }
    await capture("guide");
    await nav("Processing stages");
    await page.getByText(/Possible duplicate records/).waitFor();
    assert.equal(await page.locator(".pipeline img").count(), 8);
    await capture("pipeline");
    await button("Sample B").click();
    await page.getByText(/Previewing a sample/).waitFor();
    await capture("sample-b");
    await nav("Registration");
    await capture("registration");
    await nav("Iris enrollment");
    await page.getByLabel("Application").waitFor();
    await capture("enrollment");
    await nav("Records");
    await page.locator(".row").first().waitFor();
    assert.equal(await page.locator(".row").count(), 4);
    await capture("records");
    await nav("Investigations");
    await page.locator(".review-alert").click();
    await page.getByLabel("Review action").selectOption("UNDER_REVIEW");
    await page.getByLabel(/Decision note/).fill("Repeated synthetic pattern. Compare the two fictional records.");
    await button("Start or resume investigation").click();
    await page.locator(".review-history li").waitFor();
    await capture("investigation");
    await nav("Audit history");
    await page.locator(".event").waitFor();
    await capture("audit");
    await nav("Analytics");
    await button("Export totals").waitFor();
    const download = page.waitForEvent("download");
    await button("Export totals").click();
    const file = await download;
    const report = JSON.parse(await (await file.createReadStream()).toArray().then(parts => Buffer.concat(parts).toString()));
    assert.equal(report.counts.under_review_alerts, 1);
    assert.equal(report.processing.FAILED, 1);
    assert(!JSON.stringify(report).includes("IV-"));
    await capture("analytics");
    await nav("System settings");
    await page.getByText("System ready").first().waitFor();
    await capture("settings");
    await nav("Overview");
    await page.getByText("System ready").waitFor();
    await capture("overview");
    for (const width of [768, 390]) {
      await page.setViewportSize({ width, height: 900 });
      await capture("overview-"+width);
      await button("Toggle navigation").click();
      await nav("Investigations");
      await page.locator(".review-alert").click();
      await page.getByLabel("Review action").waitFor();
      await capture("investigation-"+width);
      await button("Toggle navigation").click();
      await nav("Overview");
      await page.getByText("System ready").waitFor();
    }
    await page.setViewportSize({ width: 1360, height: 970 });
    await button("Sign out").click();
    await login("admin");
    await nav("Officers");
    await page.locator(".officer-account-list li").first().waitFor();
    await capture("officers");
    await nav("Guided demo");
    await button("Sign out").click();
    await login("viewer");
    await button("Check my access").click();
    await page.getByText(/Access denied \(403\)/).waitFor();
    assert.equal(await link("Officers").count(), 0);
    assert.deepEqual(failures, []);
  } finally {
    await browser?.close();
    if (launcher.exitCode === null) launcher.stdin.end("stop\n");
    await stopped;
  }
});
