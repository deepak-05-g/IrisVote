import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import { createServer } from "node:net";
import { after, before, test } from "node:test";
import { setTimeout as delay } from "node:timers/promises";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";

let server;
let browser;
let origin;
const password = randomBytes(24).toString("hex");
const timeout = { timeout: 35_000 };

before(async () => {
  if (!process.env.IRISVOTE_BROWSER_TEST_URL) throw new Error("Set IRISVOTE_BROWSER_TEST_URL to the empty browser test database.");
  const listener = createServer();
  await new Promise((resolve, reject) => listener.once("error", reject).listen(0, "127.0.0.1", resolve));
  const port = listener.address().port;
  await new Promise((resolve) => listener.close(resolve));
  origin = `http://127.0.0.1:${port}`;
  server = spawn(process.env.IRISVOTE_TEST_PYTHON || "python", ["-m", "tests.browser_server"], {
    cwd: fileURLToPath(new URL("../../backend", import.meta.url)),
    env: { ...process.env, IRISVOTE_BROWSER_TEST_PORT: String(port), IRISVOTE_BROWSER_TEST_PASSWORD: password },
    stdio: "ignore",
    windowsHide: true,
  });
  let launchFailed = false;
  server.once("error", () => { launchFailed = true; });
  const deadline = Date.now() + 15_000;
  while (Date.now() < deadline) {
    if (launchFailed || server.exitCode !== null) throw new Error("The isolated browser fixture server failed to start.");
    try {
      if ((await fetch(origin + "/health/ready", { signal: AbortSignal.timeout(1000) })).ok) break;
    } catch {
      // Wait until the dedicated fixture database has migrated and is ready.
    }
    await delay(200);
  }
  assert(Date.now() < deadline, "Fixture readiness timed out.");
  browser = await chromium.launch(process.env.IRISVOTE_CHROME_EXECUTABLE
    ? { executablePath: process.env.IRISVOTE_CHROME_EXECUTABLE, headless: true }
    : { channel: "chrome", headless: true });
});

after(async () => {
  try {
    await browser?.close();
  } finally {
    if (server?.pid && server.exitCode === null && server.signalCode === null) {
      const closed = new Promise((resolve) => server.once("exit", resolve));
      server.kill();
      await closed;
    }
  }
});

async function withPage(run, viewport) {
  const context = await browser.newContext({ viewport });
  const page = await context.newPage();
  page.setDefaultTimeout(8_000);
  page.on("dialog", (dialog) => dialog.accept());
  try {
    await run(page);
  } finally {
    await context.close();
  }
}

async function login(page, role = "reviewer") {
  await page.getByLabel("Username or email").fill(role);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.locator(".officer-session").waitFor();
}

async function navigate(page, link) {
  await page.getByRole("link", { name: /Back to IrisVote/ }).click();
  await page.getByRole("navigation", { name: "Primary navigation" }).getByRole("link", { name: link, exact: true }).click();
}

async function register(page) {
  const syntheticId = await page.getByLabel("Synthetic voter ID").inputValue();
  const response = page.waitForResponse((value) => value.url().endsWith("/api/v1/registrations") && value.request().method() === "POST");
  await page.getByRole("button", { name: "Submit for review" }).click();
  assert.equal((await response).status(), 201);
  return syntheticId;
}

async function enroll(page, syntheticId) {
  await page.getByRole("link", { name: "Open iris enrollment" }).click();
  await page.getByLabel("Search synthetic registrations").fill(syntheticId);
  await page.getByRole("option", { name: syntheticId, exact: true }).waitFor({ state: "attached" });
  await page.getByRole("button", { name: "Use generated demo image" }).click();
  await page.getByAltText("Selected iris image preview").waitFor();
  const saved = page.waitForResponse((value) => value.url().endsWith("/iris-enrollments") && value.request().method() === "POST");
  await page.getByRole("button", { name: "Process image" }).click();
  const response = await saved;
  assert.equal(response.status(), 201);
  const result = await response.json();
  await page.getByText(`Enrollment ${result.id}: image processing completed.`).waitFor();
  await page.getByAltText("Selected iris image preview").waitFor({ state: "hidden" });
  return result.id;
}

async function apiLogin(page, username) {
  const result = await page.request.post(origin + "/api/v1/auth/login", { data: { username, password } });
  assert.equal(result.status(), 200);
  return { Authorization: `Bearer ${(await result.json()).access_token}` };
}

test("direct route access, viewer restrictions, keyboard login/logout and browser privacy", timeout, async () => {
  await withPage(async (page) => {
    const urls = [];
    const diagnostics = [];
    page.on("console", (message) => diagnostics.push(message.text()));
    page.on("pageerror", (error) => diagnostics.push(error.message));
    page.on("request", (request) => urls.push(request.url()));
    await page.goto(origin + "/register");
    assert.equal(await page.getByRole("button", { name: "Submit for review" }).count(), 0);
    assert.equal(urls.some((url) => url.includes("/api/v1/registrations")), false);
    await page.keyboard.press("Tab");
    assert(await page.getByLabel("Username or email").evaluate((input) => input === document.activeElement));
    await page.keyboard.press("Tab");
    assert(await page.getByLabel("Password").evaluate((input) => input === document.activeElement));
    await login(page, "viewer");
    await page.getByText(/require an ADMIN or REVIEWER account/).waitFor();
    await navigate(page, "Iris enrollment");
    await page.getByText(/require an ADMIN or REVIEWER account/).waitFor();
    await navigate(page, "Officer dashboard");
    await page.getByRole("heading", { name: "Investigation overview" }).waitFor();
    assert.equal(await page.getByRole("button", { name: "Run matching retry" }).count(), 0);
    assert.equal(await page.evaluate(async () => localStorage.length + sessionStorage.length + (await indexedDB.databases()).length), 0);
    const loggedOut = page.waitForResponse((response) => response.url().endsWith("/auth/logout"));
    await page.getByRole("button", { name: "Sign out" }).click();
    assert.equal((await loggedOut).status(), 204);
    await page.getByRole("button", { name: "Sign in", exact: true }).waitFor();
    assert.equal(await page.evaluate(async () => localStorage.length + sessionStorage.length + (await indexedDB.databases()).length), 0);
    assert.deepEqual(await page.context().cookies(), []);
    assert(urls.every((url) => url.startsWith(origin + "/")));
    assert(!diagnostics.join("\n").includes(password));
    assert(!diagnostics.some((message) => /Bearer |template_ciphertext|mask_ciphertext/.test(message)));
  });
});

test("synthetic registration and enrollment, true match, concurrent review conflict, retry and deletion", timeout, async () => {
  await withPage(async (page) => {
    await page.goto(origin + "/register");
    await login(page);
    await enroll(page, await register(page));
    await navigate(page, "Registration");
    const queryId = await enroll(page, await register(page));
    await navigate(page, "Officer dashboard");
    const alertButton = page.getByRole("button", { name: /Potential duplicate.*left eye/ }).first();
    await alertButton.click();
    await page.getByLabel("Review action").selectOption("UNDER_REVIEW");
    await page.getByLabel(/Decision note/).fill("Synthetic first review decision.");
    await page.getByRole("button", { name: "Start or resume investigation" }).click();
    await page.getByText("Synthetic first review decision.", { exact: true }).waitFor();
    const reviewer = await apiLogin(page, "reviewer");
    const list = await page.request.get(origin + "/api/v1/duplicate-alerts", { headers: reviewer });
    const alert = (await list.json()).find((item) => item.enrollment_id === queryId);
    assert.equal(alert.score, 0);
    const admin = await apiLogin(page, "admin");
    const updated = await page.request.patch(`${origin}/api/v1/duplicate-alerts/${alert.id}/review`, {
      headers: admin,
      data: { status: "UNDER_REVIEW", expected_revision: alert.revision, note: "Concurrent synthetic review note." },
    });
    assert.equal(updated.status(), 200);
    let writes = 0;
    page.on("request", (request) => { if (request.method() === "PATCH" && request.url().includes("/review")) writes++; });
    await page.getByLabel(/Decision note/).fill("Stale synthetic draft to preserve.");
    await page.getByRole("button", { name: "Save review note" }).click();
    await page.getByText(/Check the refreshed evidence/).waitFor();
    await page.getByText("Concurrent synthetic review note.", { exact: true }).waitFor();
    assert.equal(await page.getByLabel(/Decision note/).inputValue(), "Stale synthetic draft to preserve.");
    assert.equal(writes, 1);
    await page.getByLabel(/Authorized matching retry/).fill(String(queryId));
    await page.getByRole("button", { name: "Run matching retry" }).click();
    await page.getByText(/potential candidate registration/).waitFor();
    await page.getByRole("button", { name: "Sign out" }).click();
    await login(page, "admin");
    await page.getByLabel("Enrollment ID", { exact: true }).fill(String(queryId));
    await page.getByLabel(/Type DELETE/).fill(`DELETE ${queryId}`);
    await page.getByRole("button", { name: "Delete biometric data" }).click();
    await page.getByText(`Deleted enrollment ${queryId}.`, { exact: false }).waitFor();
    await page.getByText("Concurrent synthetic review note.", { exact: true }).waitFor();
  });
});

test("registration and investigation pages preserve filters and positions on navigation", timeout, async () => {
  await withPage(async (page) => {
    await page.goto(origin + "/iris-enrollment");
    await login(page);
    await page.getByLabel("Search synthetic registrations").fill("IV-PAGE");
    await page.getByRole("option", { name: "IV-PAGE24", exact: true }).waitFor({ state: "attached" });
    const registrations = page.getByRole("navigation", { name: "Registration pages" });
    await registrations.getByRole("button", { name: "Next page" }).click();
    await page.getByRole("option", { name: "IV-PAGE00", exact: true }).waitFor({ state: "attached" });
    await navigate(page, "Officer dashboard");
    await page.getByLabel("Filter by status").selectOption("PENDING_REVIEW");
    const queue = page.getByRole("navigation", { name: "Alert pages" });
    await queue.getByRole("button", { name: "Next page" }).click();
    await queue.getByText("Page 2").waitFor();
    await navigate(page, "Iris enrollment");
    assert.equal(await page.getByLabel("Search synthetic registrations").inputValue(), "IV-PAGE");
    await registrations.getByText("Page 2").waitFor();
    await navigate(page, "Officer dashboard");
    assert.equal(await page.getByLabel("Filter by status").inputValue(), "PENDING_REVIEW");
    await queue.getByText("Page 2").waitFor();
    await page.getByLabel("Filter by status").selectOption("DISMISSED");
    await queue.getByText("Page 1").waitFor();
    await page.getByRole("button", { name: /Potential duplicate.*requires officer/ }).waitFor();
    assert.equal(await page.getByRole("button", { name: /Potential duplicate.*requires officer/ }).count(), 1);
  });
});

test("rapid navigation and repeated submission with a delayed response", timeout, async () => {
  await withPage(async (page) => {
    await page.goto(origin + "/iris-enrollment");
    await login(page);
    let release;
    const delayRead = new Promise((resolve) => { release = resolve; });
    let received;
    const pendingRead = new Promise((resolve) => { received = resolve; });
    await page.route(/\/api\/v1\/registrations\?.*search=SLOW/, async (route) => {
      received();
      await delayRead;
      await route.fulfill({ json: [{ id: 999, synthetic_voter_id: "IV-SLOW01" }] }).catch(() => {});
    });
    try {
      await page.getByLabel("Search synthetic registrations").fill("SLOW");
      await pendingRead;
      await page.getByLabel("Search synthetic registrations").fill("IV-PAGE00");
      await page.getByRole("option", { name: "IV-PAGE00", exact: true }).waitFor({ state: "attached" });
      await navigate(page, "Registration");
    } finally {
      release();
    }
    let writes = 0;
    page.on("request", (request) => { if (request.method() === "POST" && request.url().endsWith("/registrations")) writes++; });
    await page.locator(".registration-form").evaluate((form) => {
      form.requestSubmit();
      form.requestSubmit();
    });
    await page.getByText(/was submitted for review/).waitFor();
    assert.equal(writes, 1);
    await navigate(page, "Iris enrollment");
    await page.getByRole("option", { name: "IV-PAGE00", exact: true }).waitFor({ state: "attached" });
    assert.equal(await page.getByRole("option", { name: "IV-SLOW01", exact: true }).count(), 0);
  });
});

test("an expired in-memory session clears the protected screen", timeout, async () => {
  await withPage(async (page) => {
    await page.clock.install();
    await page.goto(origin + "/duplicate-review");
    await login(page);
    await page.getByRole("heading", { name: "Investigation overview" }).waitFor();
    await page.clock.fastForward(16 * 60_000);
    await page.getByText(/session expired or was revoked/).waitFor();
    assert.equal(await page.getByRole("heading", { name: "Investigation overview" }).count(), 0);
  });
});

test("invalid and oversized images are refused and interrupted reads can recover", timeout, async () => {
  await withPage(async (page) => {
    await page.goto(origin + "/iris-enrollment");
    await page.route(/\/api\/v1\/registrations\?/, (route) => route.abort("internetdisconnected"), { times: 1 });
    await login(page);
    await page.getByRole("button", { name: "Reload registrations" }).click();
    await page.getByRole("option", { name: "IV-PAGE24", exact: true }).waitFor({ state: "attached" });
    const input = page.getByLabel(/Iris image \(PNG/);
    await input.setInputFiles({ name: "broken.png", mimeType: "image/png", buffer: Buffer.from("broken fixture") });
    await page.getByText("The selected file is not a readable image.").waitFor();
    await input.setInputFiles({ name: "large.png", mimeType: "image/png", buffer: Buffer.alloc(10 * 1024 * 1024 + 1) });
    await page.getByText(/no larger than 10 MB/).waitFor();
    assert.equal(await page.getByRole("button", { name: "Process image" }).isEnabled(), false);
  });
});

test("registration errors keep the form recoverable and suppress submitted data", timeout, async () => {
  await withPage(async (page) => {
    await page.goto(origin + "/register");
    await login(page);
    const registration = /\/api\/v1\/registrations$/;
    const submit = page.getByRole("button", { name: "Submit for review" });
    for (const [id, message] of [
      ["IV-PAGE00", /already registered/],
      ["PRIVATE-SYNTHETIC-INVALID-ID", /Check the submitted fields/],
    ]) {
      await page.route(registration, (route) => route.continue({ postData: JSON.stringify({ synthetic_voter_id: id }) }), { times: 1 });
      await submit.click();
      await page.getByRole("alert").filter({ hasText: message }).waitFor();
      assert.equal(await page.getByText("PRIVATE-SYNTHETIC-INVALID-ID").count(), 0);
      assert(await submit.isEnabled());
    }
    await register(page);
  });
});

test("replaced PNG preview is released and a JPEG saved before matching failure survives reload", timeout, async () => {
  await withPage(async (page) => {
    await page.addInitScript(() => {
      const revoke = URL.revokeObjectURL;
      globalThis.releasedPreviews = [];
      URL.revokeObjectURL = (url) => {
        globalThis.releasedPreviews.push(url);
        revoke(url);
      };
    });
    await page.goto(origin + "/register");
    await login(page);
    const syntheticId = await register(page);
    await page.getByRole("link", { name: "Open iris enrollment" }).click();
    await page.getByLabel("Search synthetic registrations").fill(syntheticId);
    await page.getByRole("option", { name: syntheticId, exact: true }).waitFor({ state: "attached" });
    await page.getByLabel("Eye side").selectOption("right");
    await page.getByRole("button", { name: "Use generated demo image" }).click();
    const preview = page.getByAltText("Selected iris image preview");
    await preview.waitFor();
    const old = await preview.getAttribute("src");
    const jpeg = await preview.evaluate((img) => {
      const canvas = document.createElement("canvas");
      canvas.width = img.naturalWidth;
      canvas.height = img.naturalHeight;
      canvas.getContext("2d").drawImage(img, 0, 0);
      return canvas.toDataURL("image/jpeg").split(",")[1];
    });
    await page.getByLabel(/Iris image \(PNG/).setInputFiles({ name: "generated.jpg", mimeType: "image/jpeg", buffer: Buffer.from(jpeg, "base64") });
    await page.waitForFunction((url) => globalThis.releasedPreviews.includes(url), old);
    await preview.waitFor();
    const response = page.waitForResponse((value) => value.url().endsWith("/iris-enrollments") && value.request().method() === "POST");
    await page.getByRole("button", { name: "Process image" }).click();
    const saved = await response;
    assert.equal(saved.status(), 503);
    const id = (await saved.json()).detail.enrollment.id;
    await page.getByText("Enrollment was saved; matching could not complete.").waitFor();
    await navigate(page, "Officer dashboard");
    await page.getByLabel(/Authorized matching retry/).fill(String(id));
    await page.getByRole("button", { name: "Check matching status" }).click();
    await page.getByText(/Matching could not be completed for this enrollment/).waitFor();
    await navigate(page, "Iris enrollment");
    await page.getByText(`Enrollment ${id}`, { exact: true }).waitFor();
  });
});

for (const viewport of [{ width: 1440, height: 900 }, { width: 768, height: 1024 }, { width: 390, height: 844 }]) {
  test(`layout and labelled controls at ${viewport.width}px`, timeout, async () => {
    await withPage(async (page) => {
      await page.goto(origin + "/register");
      await login(page);
      await page.getByLabel("Fictional name").waitFor();
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
      await navigate(page, "Iris enrollment");
      await page.getByLabel("Application").waitFor();
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
      await navigate(page, "Officer dashboard");
      await page.getByLabel("Filter by status").waitFor();
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
    }, viewport);
  });
}
