const { chromium } = require("playwright");

(async () => {
  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({
    viewport: { width: 1100, height: 520 },
    recordVideo: { dir: "build/dino-recording", size: { width: 1100, height: 520 } },
  });
  const page = await context.newPage();
  await page.goto("http://127.0.0.1:8765", { waitUntil: "domcontentloaded" });
  await page.keyboard.press("Space");
  await page.waitForTimeout(18000);
  await page.screenshot({ path: "build/dino-session-final.png", fullPage: true });
  await context.close();
  await browser.close();
})();
