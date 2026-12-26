import { defineConfig } from "@playwright/test";

// The desk (apps/wiki-desk) has no build step and no packages of its own, so its
// browser tests borrow the Playwright of the cockpit. They start the real service
// with the invented example and stay out of the cockpit's release matrix.
const port = Number(process.env.WIKI_DESK_PORT ?? 18766);

export default defineConfig({
  testDir: "./e2e-desk",
  outputDir: "./test-results/desk",
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: 0,
  timeout: 30_000,
  expect: { timeout: 5_000 },
  reporter: [["list"]],
  // The next port has also the Work page, which a wiki without agents does not have, and the one after it the button
  // that asks for a reading of the sources, which a wiki without a source that says who reads it does not have.
  webServer: ["", "--work ../wiki-desk/example/work.json", "--refresh ../wiki-desk/example/refresh.json"].map((more, n) => ({
    command: `${process.env.PYTHON ?? "python3"} ../../scripts/wiki_desk.py --data ../wiki-desk/example/today.json ${more} --port ${port + n}`,
    url: `http://127.0.0.1:${port + n}/`,
    reuseExistingServer: false
  })),
  use: {
    baseURL: `http://127.0.0.1:${port}/`,
    browserName: "chromium",
    // A machine with another build of Chromium can point to it instead of downloading one.
    launchOptions: { executablePath: process.env.WIKI_DESK_CHROMIUM || undefined },
    locale: "en-US",
    timezoneId: "America/Sao_Paulo",
    permissions: ["clipboard-read", "clipboard-write"],
    screenshot: "only-on-failure"
  },
  projects: [
    { name: "desk-1440", use: { viewport: { width: 1440, height: 900 } } },
    { name: "desk-1024", use: { viewport: { width: 1024, height: 800 } } },
    { name: "desk-390", use: { viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true } }
  ]
});
