// Start Studio on loopback before this test. Playwright is the only test dependency.
const assert = require("node:assert/strict");
const { readFile } = require("node:fs/promises");
const playwright = require("playwright");

const repaint = page => page.evaluate(() => new Promise(resolve =>
  requestAnimationFrame(() => requestAnimationFrame(resolve))));

async function checkLayout(page) {
  for (const width of [1280, 900, 800, 768, 420, 390, 360, 320]) {
    await page.setViewportSize({width, height: 800});
    await repaint(page);
    const layout = await page.evaluate(() => {
      const controls = Array.from(document.querySelectorAll("button,select,input,textarea"))
        .filter(item => item.offsetWidth && item.offsetHeight);
      return {
        page: document.documentElement.scrollWidth,
        count: controls.length,
        outside: controls.filter(item => {
          const box = item.getBoundingClientRect();
          return box.left < -1 || box.right > window.innerWidth + 1;
        }).map(item => item.id || item.textContent.trim().slice(0, 40))
      };
    });
    assert.ok(layout.count > 0, "No controls rendered");
    assert.equal(layout.page, width, "Unexpected horizontal page scroll at " + width);
    assert.deepEqual(layout.outside, [], "Offscreen controls at " + width);
  }
  const unlabelled = await page.locator("input,select,textarea").evaluateAll(fields =>
    fields.filter(field => field.type !== "hidden" && !field.labels?.length &&
      !field.getAttribute("aria-label") && !field.getAttribute("aria-labelledby"))
      .map(field => field.id || field.tagName));
  assert.deepEqual(unlabelled, [], "Missing label");
  const schemes = await page.locator("select").evaluateAll(fields =>
    fields.map(field => getComputedStyle(field).colorScheme));
  assert.ok(schemes.length > 0, "Expected a native menu");
  assert.ok(schemes.every(s => s.split(" ").includes("dark")),
    "Use a dark native menu background with the light Studio text");
}

async function nextPreview(page, change) {
  const old = await page.evaluate(() => document.querySelector("#preview")?.src);
  await change();
  await page.waitForFunction(previous => {
    const img = document.querySelector("#preview");
    return img.src && img.src !== previous && img.complete && img.naturalWidth > 0;
  }, old);
  assert.ok(await page.locator("#status.ok").count(), await page.locator("#status").textContent());
}

// Delay the first request until a newer preview has finished. Let the browser
// send the original file body, even on engines that omit it from route.fetch().
async function lateReply(page, path, first, second) {
  const url = new URL(path, page.url()).href;
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  await page.route(url, async route => {
    await gate;
    await route.continue();
  }, {times: 1});
  const [request] = await Promise.all([page.waitForRequest(url), first()]);
  let current;
  try {
    if (path === "/api/upload") assert.ok(await page.isDisabled("#export"));
    await nextPreview(page, second);
    current = await page.locator("#preview").getAttribute("src");
  } finally {
    release();
  }
  const response = await request.response();
  assert.equal(response?.status(), 200, "Delayed " + path + " must reach Studio");
  await response.finished();
  await repaint(page);
  assert.equal(await page.locator("#preview").getAttribute("src"), current, "Stale " + path);
  assert.ok(await page.locator("#status.ok").count());
}

async function checkDownload(page) {
  const [download] = await Promise.all([page.waitForEvent("download"), page.click("#export")]);
  assert.equal(download.suggestedFilename(), "callouts.png");
  const bytes = await readFile(await download.path());
  assert.equal(bytes.subarray(0, 8).toString("hex"), "89504e470d0a1a0a");
  const result = await page.evaluate(async data => {
    const img = new Image();
    img.src = "data:image/png;base64," + data;
    await img.decode();
    const canvas = document.createElement("canvas");
    canvas.width = img.width;
    canvas.height = img.height;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(img, 0, 0);
    const pixels = ctx.getImageData(0, 0, img.width, img.height).data;
    let wrong = 0;
    for (let i = 0; i < pixels.length; i += 4) {
      const x = (i / 4) % img.width, y = Math.floor(i / 4 / img.width);
      const inside = x >= 32 && x < 96 && y >= 18 && y < 54;
      if (pixels[i + 3] !== (inside ? 255 : 0)) wrong++;
      else if (inside && (pixels[i] !== 31 || pixels[i + 1] !== 113 || pixels[i + 2] !== 221)) wrong++;
    }
    return [img.width, img.height, wrong];
  }, bytes.toString("base64"));
  assert.deepEqual(result, [128, 72, 0], "Expected only the filtered region of the uploaded image");
}

async function checkEdits(page) {
  const project = {width: 128, height: 72, duration: 5, background: "color:#382551"};
  const edit = data => page.fill("#json", JSON.stringify(data));
  const background = page.locator("#background");
  const upload = page.locator("#upload");
  const preset = page.locator("#preset");
  const png = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 128;
    canvas.height = 72;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "rgb(31,113,221)";
    ctx.fillRect(0, 0, 128, 72);
    return canvas.toDataURL().split(",")[1];
  });
  const send = () => upload.setInputFiles({
    name: "fixture.png", mimeType: "image/png", buffer: Buffer.from(png, "base64")
  });

  // A valid project can omit the callouts array. The latest edit must win.
  await lateReply(page, "/api/preview",
    () => edit({...project, background: "color:#aa0011"}), () => edit(project));
  assert.deepEqual(JSON.parse(await page.inputValue("#json")), project);
  assert.match(await page.locator("#status").textContent(), /0 callout/);
  await nextPreview(page, () => page.check("#transparent"));
  // Fix the theme for this pixel comparison. Some presets add a decorative outline.
  if (await page.inputValue("#theme") !== "editorial-vox") {
    await nextPreview(page, () => page.selectOption("#theme", "editorial-vox"));
  }
  const missing = {...project, background: "transparent", callouts: [
    {type: "redact", mode: "pixelate", intro: 0, rect: [0.25, 0.25, 0.5, 0.5]}
  ]};
  const [failure] = await Promise.all([
    page.waitForResponse(new URL("/api/preview", page.url()).href), edit(missing)
  ]);
  assert.equal(failure.status(), 400);
  await page.locator("#status.err").waitFor();
  await nextPreview(page, send);
  assert.match(await background.inputValue(), /^upload:.+/);
  await checkDownload(page);

  const selectOther = async () => {
    const next = (await preset.inputValue()) === "street" ? "watch" : "street";
    await preset.selectOption(next);
  };
  const checkDefault = async () => {
    assert.equal(await background.inputValue(), "");
    assert.equal(await upload.inputValue(), "");
    assert.equal(JSON.parse(await page.inputValue("#json")).background, "sample:" + await preset.inputValue());
    assert.ok(await page.isEnabled("#export"));
  };
  await nextPreview(page, selectOther);
  await checkDefault();
  await lateReply(page, "/api/upload", send, selectOther);
  await checkDefault();
}

async function main() {
  const root = new URL(process.argv[2]);
  assert.equal(root.protocol, "http:");
  assert.equal(root.hostname, "127.0.0.1");
  const engine = process.env.STUDIO_BROWSER || "chromium";
  assert.ok(["chromium", "webkit", "firefox"].includes(engine), "Unknown STUDIO_BROWSER");
  const browser = await playwright[engine].launch(
    engine === "chromium" ? {executablePath: process.env.CHROMIUM_PATH} : {}
  );
  try {
    const page = await browser.newPage({serviceWorkers: "block", acceptDownloads: true});
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.route("**/*", route =>
      new URL(route.request().url()).origin === root.origin ? route.continue() : route.abort());
    await nextPreview(page, () => page.goto(root.href, {waitUntil: "domcontentloaded"}));
    await checkLayout(page);
    await page.setViewportSize({width: 1280, height: 800});
    await checkEdits(page);
    assert.deepEqual(errors, []);
    console.log(engine + " Studio passed at eight widths with uploads, stale responses, retry and PNG alpha");
  } finally {
    await browser.close();
  }
}

main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
