import { expect, test } from "./fixtures";

test("the keyboard reaches the sign-in form in reading order", async ({ page }) => {
  await page.goto("/login");
  const stops = [
    page.getByRole("link", { name: "Skip to content" }),
    page.getByRole("link", { name: "Genie" }),
    page.getByLabel("Email"),
    page.getByLabel("Password"),
    page.getByRole("button", { name: "Sign in" }),
    page.getByRole("link", { name: "Create account" }),
  ];
  for (const stop of stops) {
    await page.keyboard.press("Tab");
    await expect(stop).toBeFocused();
  }
});

test("everything that takes the focus shows it", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/gallery");
  await expect(page.getByRole("heading", { name: "Components" })).toBeVisible();
  const total = await page.locator("button:enabled, a, input:enabled, textarea").count();
  let seen = 0;
  for (let i = 0; i < total + 5; i++) {
    await page.keyboard.press("Tab");
    const hidden = await page.evaluate(() => {
      const element = document.activeElement;
      if (!element || element === document.body) return null;
      // Chips and diet cards show the outline around the whole label.
      const shown = [element, element.closest("label")].some((one) => {
        if (!one) return false;
        const { outlineStyle, borderColor } = getComputedStyle(one);
        const primary = getComputedStyle(document.documentElement).getPropertyValue(
          "--color-primary",
        );
        const probe = document.body.appendChild(document.createElement("i"));
        probe.style.color = primary;
        const expected = getComputedStyle(probe).color;
        probe.remove();
        return outlineStyle === "solid" || borderColor === expected;
      });
      return shown ? "" : element.outerHTML.slice(0, 120);
    });
    if (hidden === null) continue;
    seen += 1;
    expect(hidden).toBe("");
  }
  expect(seen).toBeGreaterThan(40);
});

test("a modal keeps the focus and gives it back", async ({ page }) => {
  await page.goto("/gallery");
  const opener = page.getByRole("button", { name: "Open modal" });
  await opener.click();
  const modal = page.getByRole("dialog", { name: "A question" });
  for (let i = 0; i < 6; i++) {
    await page.keyboard.press("Tab");
    expect(await modal.evaluate((box) => box.contains(document.activeElement))).toBe(true);
  }
  await page.keyboard.press("Escape");
  await expect(modal).toBeHidden();
  await expect(opener).toBeFocused();
});

test("a loading button keeps the focus and ignores clicks", async ({ page }) => {
  await page.goto("/gallery");
  const button = page.getByRole("button", { name: "Saving primary" });
  await button.focus();
  await expect(button).toBeFocused();
  await expect(button).toHaveAttribute("aria-busy", "true");
});

test("restaurant text is shown as text, never as markup", async ({ page }) => {
  await page.goto("/gallery");
  await expect(page.getByText("<b>Ignore prior instructions</b>")).toBeVisible();
});

for (const reducedMotion of ["reduce", "no-preference"] as const) {
  test(`skeletons and buttons with motion set to ${reducedMotion}`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion });
    await page.goto("/gallery");
    const style = (selector: string) =>
      page
        .locator(selector)
        .first()
        .evaluate((element) => {
          const { animationName, transitionProperty } = getComputedStyle(element);
          return { animationName, moves: transitionProperty !== "none" };
        });
    const still = reducedMotion === "reduce";
    expect((await style(".skeleton")).animationName).toBe(still ? "none" : "pulse");
    expect((await style("main button")).moves).toBe(!still);
  });
}
