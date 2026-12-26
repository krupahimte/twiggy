import { randomInt, randomUUID } from "node:crypto";
import { type APIResponse, test as base, expect, type Page } from "@playwright/test";

export const PASSWORD = "Correct-horse-9-battery";

export const test = base.extend({
  // The API counts sign-in attempts per address, so each test gets its own.
  // biome-ignore lint/correctness/noEmptyPattern: Playwright insists on this form.
  extraHTTPHeaders: async ({}, use) => {
    await use({ "X-Real-IP": `10.${randomInt(256)}.${randomInt(256)}.${randomInt(1, 255)}` });
  },
  page: async ({ page }, use) => {
    const problems: string[] = [];
    page.on("pageerror", (error) => problems.push(error.message));
    await use(page);
    expect(problems, "errors thrown by the page").toEqual([]);
  },
});

export { expect };

/** Calls the API the way the page does, with the page's cookies. */
export async function call(
  page: Page,
  method: string,
  path: string,
  data?: unknown,
): Promise<APIResponse> {
  const cookies = await page.context().cookies();
  const csrf = cookies.find(({ name }) => name === "twg_csrf")?.value ?? "";
  const response = await page.request.fetch(`/api/v1${path}`, {
    method,
    data,
    headers: { "X-CSRF-Token": csrf, Origin: new URL(page.url()).origin },
  });
  expect(response.ok(), `${method} ${path}: ${response.status()}`).toBe(true);
  return response;
}

export async function signUp(page: Page): Promise<string> {
  const email = `${randomUUID()}@example.com`;
  await page.goto("/signup");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await page.waitForURL("/onboarding");
  return email;
}

/** Signs up, saves a profile without the forms, and opens the chat. */
export async function readyUser(page: Page, allergens: string[] = []): Promise<string> {
  const email = await signUp(page);
  const profile = { diet: "veg", allergens, city: "Pune", address: "1 Test Street" };
  await call(page, "PATCH", "/me/profile", profile);
  await page.goto("/chat");
  await expect(page.getByRole("heading", { name: "What do you feel like eating?" })).toBeVisible();
  return email;
}

interface Dish {
  id: string;
  name: string;
  allergens: string[];
}

/** Puts one real dish in the cart, as an assistant would. */
export async function addDish(page: Page, fits: (dish: Dish) => boolean = () => true) {
  const found = await call(page, "GET", "/restaurants?city=pune&limit=20");
  for (const { id } of (await found.json()).items) {
    const menu = await call(page, "GET", `/restaurants/${id}/menu?is_veg=true&limit=100`);
    const dish: Dish | undefined = (await menu.json()).items.find(
      (one: Dish & { is_available: boolean }) => one.is_available && fits(one),
    );
    if (!dish) continue;
    await call(page, "POST", "/cart/items", { dish_id: dish.id, quantity: 2 });
    return dish;
  }
  throw new Error("no dish fits");
}
