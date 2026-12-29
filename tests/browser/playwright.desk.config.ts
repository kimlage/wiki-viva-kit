import { defineConfig, type Project } from "@playwright/test";

// Start the real desk service with synthetic examples. The app itself needs no build step.
const port = Number(process.env.WIKI_DESK_PORT ?? 18766);

// Keep the required status names. Collection checks that CI exercises every project once.
const group = process.env.WIKI_CI_BROWSER_GROUP;
const groups: Record<string, Project[]> = {
  "desktop-1": [{ name: "desk-1440", use: { viewport: { width: 1440, height: 900 } } }],
  "desktop-2": [{ name: "desk-1024", use: { viewport: { width: 1024, height: 800 } } }],
  "visual-mobile": [{ name: "desk-390", use: { viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true } }],
  "cross-browser": (["webkit", "firefox"] as const).map(browserName => ({
    name: browserName,
    testMatch: "portable.spec.ts",
    use: { browserName, permissions: [], launchOptions: {} }
  }))
};
if (group && !Object.hasOwn(groups, group)) throw new Error(`Unknown browser group: ${group}`);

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
  webServer: ["", "--work ../../apps/wiki-desk/example/work.json", "--refresh ../../apps/wiki-desk/example/refresh.json"].map((more, n) => ({
    command: `${process.env.PYTHON ?? "python3"} ../../scripts/wiki_desk.py --data ../../apps/wiki-desk/example/today.json ${more} --port ${port + n}`,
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
  projects: group ? groups[group] : Object.values(groups).flat()
});
