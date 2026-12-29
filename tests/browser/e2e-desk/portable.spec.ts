import { expect, test } from "@playwright/test";

// Exercise the real services without Chromium-specific clipboard permissions.
for (const [offset, feature] of ["list", "work", "refresh"].entries()) {
  test(`a direct link opens the requested item with ${feature}`, async ({ page, baseURL }) => {
    const url = new URL("/#/item/kiln-inspection", baseURL);
    url.port = String(Number(url.port) + offset);
    const errors: string[] = [];
    page.on("pageerror", error => errors.push(error.message));
    page.on("request", request => {
      if (request.method() !== "GET" || !request.url().startsWith(url.origin + "/")) errors.push(request.url());
    });
    await page.clock.setFixedTime(new Date("2026-03-18T07:12:00-03:00"));
    await page.goto(url.href);
    await expect(page.locator("#card-title")).toContainText("kiln inspection");
    await expect(page.locator("#card-title")).toBeVisible();
    await expect(page.getByRole("navigation", { name: "Desk" })).toBeVisible();
    expect(errors).toEqual([]);
  });
}
