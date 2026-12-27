import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";
import { addDish, expect, readyUser, signUp, test } from "./fixtures";
import { fakeVoice, openVoice, overlay, speak } from "./voice-fakes";

async function check(page: Page, where: string) {
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"])
    .analyze();
  const found = violations.map(({ id, nodes }) => `${id}: ${nodes.map((n) => n.target).join(" ")}`);
  expect(found, where).toEqual([]);
}

/** For looking at them: SHOTS=<folder> keeps pictures. */
async function shot(page: Page, name: string) {
  const { SHOTS } = process.env;
  const width = page.viewportSize()?.width;
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}-${width}.png` });
}

// A scan of one page takes seconds on a slow machine.
test.describe.configure({ timeout: 60_000 });

for (const colorScheme of ["light", "dark"] as const) {
  test.describe(colorScheme, () => {
    // Without motion, so nothing is measured while it is still half transparent.
    test.use({ colorScheme, contextOptions: { reducedMotion: "reduce" } });
    // Dark mode changes only colors, which are the same on a phone.
    test.skip(({ isMobile }) => isMobile && colorScheme === "dark");

    for (const path of ["/", "/login", "/gallery", "/no-such-page"]) {
      test(`${path} passes axe`, async ({ page }) => {
        await page.goto(path);
        await check(page, path);
      });
    }

    test("signup errors pass axe", async ({ page }) => {
      await page.goto("/signup");
      await page.getByRole("button", { name: "Create account" }).click();
      await expect(page.getByText("Enter your password.")).toBeVisible();
      await check(page, "/signup");
    });

    test("onboarding passes axe", async ({ page }) => {
      await signUp(page);
      await check(page, "diet");
      await page.getByRole("radio", { name: "Vegetarian", exact: true }).check();
      await page.getByRole("button", { name: "Next", exact: true }).click();
      await page.getByRole("checkbox", { name: "I have no allergies" }).check();
      await check(page, "allergens");
      await page.getByRole("button", { name: "Next", exact: true }).click();
      await page.getByRole("button", { name: "Finish" }).click();
      await check(page, "delivery with errors");
    });

    test("the chat passes axe", async ({ page, isMobile }) => {
      await readyUser(page);
      await check(page, "empty cart");
      await addDish(page);
      await page.reload();
      await expect(page.getByText(/2 items/).filter({ visible: true })).toBeVisible();
      if (isMobile) await page.getByRole("button", { name: /View cart/ }).click();
      await check(page, "full cart");
    });

    test("a conversation passes axe", async ({ page }) => {
      await readyUser(page);
      await page.getByRole("textbox", { name: "Message Genie" }).fill("paneer under ₹300");
      await page.keyboard.press("Enter");
      const add = page.getByRole("log").getByRole("button", { name: /^Add / });
      await expect(add.nth(1)).toBeVisible({ timeout: 20_000 });
      await page.locator("summary").first().click();
      await check(page, "dishes to pick from");
      await add.nth(1).click();
      const confirm = page.getByRole("button", { name: "Confirm" });
      await expect(confirm).toBeEnabled({ timeout: 20_000 });
      await check(page, "the preview");
      const extra = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      expect(extra, "wider than the screen").toBe(0);
    });

    test("the profile settings pass axe", async ({ page }) => {
      await readyUser(page);
      await page.goto("/settings/profile");
      await expect(page.getByRole("heading", { name: "Diet" })).toBeVisible();
      await check(page, "/settings/profile");
    });

    test("voice mode and its settings pass axe", async ({ page }) => {
      await fakeVoice(page);
      await readyUser(page);
      await addDish(page);
      await openVoice(page);
      await check(page, "listening");
      await shot(page, `voice-listening-${colorScheme}`);
      await speak(page, "preview my order", /Say confirm/);
      await expect(overlay(page).getByRole("region", { name: "Confirm?" })).toBeVisible();
      await check(page, "asking");
      await shot(page, `voice-asking-${colorScheme}`);
      await page.goto("/settings/voice");
      await expect(page.getByText("place order", { exact: true })).toBeVisible();
      await check(page, "/settings/voice");
      await shot(page, `voice-settings-${colorScheme}`);
    });

    test("the token settings pass axe", async ({ page }) => {
      await readyUser(page);
      await page.goto("/settings/tokens");
      await page.getByRole("button", { name: "Generate new" }).click();
      await page.getByLabel("Name").fill("axe");
      await check(page, "generate");
      await page.getByRole("button", { name: "Generate", exact: true }).click();
      await expect(page.getByRole("textbox", { name: "Your token" })).toBeVisible();
      await check(page, "the new token");
      await page.getByRole("button", { name: "Done" }).click();
      await page.getByRole("button", { name: "Revoke axe" }).click();
      await check(page, "revoke");
    });
  });
}
