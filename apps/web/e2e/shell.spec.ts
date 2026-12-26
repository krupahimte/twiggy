import type { Page } from "@playwright/test";
import { addDish, call, expect, readyUser, test } from "./fixtures";

const cartOn = (page: Page, isMobile: boolean) =>
  page.getByRole(isMobile ? "dialog" : "complementary", { name: "Cart", exact: true });

test("the cart shows what an assistant put in it, and can be changed", async ({
  page,
  isMobile,
}) => {
  await readyUser(page);
  const dish = await addDish(page);
  await page.reload();
  if (isMobile) await page.getByRole("button", { name: /View cart.*2 items/ }).click();
  const cart = cartOn(page, isMobile);
  await expect(cart.getByText(dish.name, { exact: true })).toBeVisible();
  await expect(cart.getByText("2 items")).toBeVisible();

  const more = cart.getByRole("button", { name: `One more ${dish.name}` });
  await more.click();
  await expect(cart.getByText("3 items")).toBeVisible();
  await expect(more).toBeFocused();
  await expect
    .poll(async () => (await (await call(page, "GET", "/cart")).json()).items[0].quantity)
    .toBe(3);

  await cart.getByRole("button", { name: `Remove ${dish.name}` }).click();
  await expect(cart.getByText("Your cart is empty.")).toBeVisible();
  await expect(cart.getByRole("heading", { name: "Cart" })).toBeFocused();

  await addDish(page);
  await page.reload();
  if (isMobile) await page.getByRole("button", { name: /View cart/ }).click();
  await cart.getByRole("button", { name: "Clear" }).click();
  await page.getByRole("button", { name: "Clear cart" }).click();
  await expect(cart.getByText("Your cart is empty.")).toBeVisible();
});

test("a blocked change is explained in the cart", async ({ page, isMobile }) => {
  await readyUser(page);
  const dish = await addDish(page, ({ allergens }) => allergens.includes("dairy"));
  await call(page, "PATCH", "/me/profile", { allergens: ["dairy"] });
  await page.reload();
  if (isMobile) await page.getByRole("button", { name: /View cart/ }).click();
  const cart = cartOn(page, isMobile);
  await cart.getByRole("button", { name: `One more ${dish.name}` }).click();
  await expect(
    cart.getByText("This dish contains something your profile says you avoid."),
  ).toBeVisible();
  await expect(cart.getByText("2 items")).toBeVisible();
});

test("each profile setting is saved on its own", async ({ page }) => {
  await readyUser(page, ["peanut"]);
  await page.goto("/settings/profile");
  const saves = page.getByRole("button", { name: "Save" });
  await page.getByRole("checkbox", { name: "Peanuts" }).uncheck();
  await saves.nth(1).click();
  await expect(page.getByText("Choose your allergies, or say that you have none.")).toBeVisible();
  await page.getByRole("checkbox", { name: "Sesame" }).check();
  const saving = page.waitForRequest("**/api/v1/me/profile");
  await saves.nth(1).click();
  expect((await saving).postDataJSON()).toEqual({ allergens: ["sesame"] });
  await expect(page.getByText("Saved", { exact: true })).toBeVisible();

  await page.getByLabel("Delivery address").fill("2 New Street");
  await saves.nth(3).click();
  await expect(page.getByLabel("Delivery address")).toHaveValue("");
  await page.reload();
  await expect(page.getByRole("checkbox", { name: "Sesame" })).toBeChecked();
  expect(await page.content()).not.toContain("New Street");
});

test("a session that ended says so and leads to sign in", async ({ page }) => {
  await readyUser(page);
  // Signed out elsewhere, while this page still has its cookies.
  const cookies = await page.context().cookies();
  await call(page, "POST", "/auth/logout");
  await page.context().addCookies(cookies);
  await page.goto("/settings/tokens");
  await expect(page.getByText("You've been signed out")).toBeVisible();
  await page.waitForURL("/login");
});

test("a session that ends while the page is open is noticed", async ({ page }) => {
  await readyUser(page);
  await call(page, "POST", "/auth/logout");
  await page.getByRole("textbox", { name: "Message Genie" }).fill("something nice");
  await page.keyboard.press("Enter");
  await expect(page.getByText("You've been signed out")).toBeVisible();
});

test("an API that cannot be reached shows a banner, and the page recovers", async ({ page }) => {
  await readyUser(page);
  await page.route("**/api/v1/**", (route) => route.abort());
  await page.reload();
  await expect(page.getByText("We can't reach Genie right now.").first()).toBeVisible();
  // It tries again by itself for a while. After that the button works.
  const retry = page.getByRole("button", { name: "Try again" }).first();
  await expect(retry).toBeEnabled({ timeout: 15_000 });
  await page.unroute("**/api/v1/**");
  await retry.click();
  await expect(page.getByRole("heading", { name: "What do you feel like eating?" })).toBeVisible();
  await expect(page.getByText("We can't reach Genie right now.")).toBeHidden({ timeout: 10_000 });
});

test("nothing is wider than the screen", async ({ page }) => {
  await readyUser(page);
  for (const path of [
    "/",
    "/login",
    "/chat",
    "/settings/profile",
    "/settings/tokens",
    "/gallery",
  ]) {
    await page.goto(path);
    const extra = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(extra, path).toBe(0);
  }
});
