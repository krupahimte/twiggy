import AxeBuilder from "@axe-core/playwright";
import type { Browser, Page } from "@playwright/test";
import { call, expect, readyUser, test } from "./fixtures";

interface Dish {
  id: string;
  name: string;
  is_veg: boolean;
  is_available: boolean;
}

test.describe.configure({ timeout: 90_000 });

/** The phone shows the cart only when asked, so these tests use the desktop's column. */
const cartOf = (page: Page) => page.getByRole("complementary", { name: "Group cart" });

async function startGroup(page: Page): Promise<string> {
  await readyUser(page, []);
  await call(page, "PATCH", "/me/profile", { diet: "nonveg" });
  await page.getByRole("textbox", { name: "Message Genie" }).fill("Start a group order for 4");
  await page.keyboard.press("Enter");
  const link = page.getByRole("textbox", { name: "Link to the group" });
  await expect(link).toHaveValue(/\/join\/[\w-]{22}$/, { timeout: 20_000 });
  const url = await link.inputValue();
  await page.getByRole("link", { name: "Open the group" }).click();
  await expect(page.getByRole("heading", { name: /Group order · 1 person/ })).toBeVisible();
  return url;
}

async function friend(browser: Browser): Promise<Page> {
  return (await browser.newContext()).newPage();
}

async function joinAs(page: Page, url: string, name: string, diet: string, allergen?: string) {
  await page.goto(url);
  await page.getByLabel("Your name").fill(name);
  await page.getByRole("radio", { name: diet, exact: true }).check();
  await page.getByRole("checkbox", { name: allergen ?? "I have no allergies" }).check();
  await page.getByRole("button", { name: "Join", exact: true }).click();
  await expect(cartOf(page).getByText(`${name} (You)`)).toBeVisible();
}

/** Dishes that can be ordered. A menu may hold two dishes with one name, which tests can't tell apart. */
async function menuOf(page: Page): Promise<Dish[]> {
  const id = page.url().split("/").at(-1);
  const answer = await call(page, "GET", `/groups/${id}/menu?limit=100`);
  const items = (await answer.json()).items as Dish[];
  const named = (name: string) => items.filter((one) => one.name === name).length;
  return items.filter((dish) => dish.is_available && named(dish.name) === 1);
}

const add = (page: Page, dish: Dish) =>
  page.getByRole("button", { name: `Add ${dish.name}`, exact: true }).click();

async function passesAxe(page: Page, where: string) {
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"])
    .analyze();
  const found = violations.map(({ id, nodes }) => `${id}: ${nodes.map((n) => n.target).join(" ")}`);
  expect(found, where).toEqual([]);
}

test("three people fill one cart, and the host orders for all", async ({ page, browser }) => {
  const url = await startGroup(page);
  const [asha, dev] = [await friend(browser), await friend(browser)];
  await joinAs(asha, url, "Asha", "Vegetarian");
  await joinAs(dev, url, "Dev", "Non-vegetarian", "Peanuts");
  await expect(page.getByRole("heading", { name: /Group order · 3 people/ })).toBeVisible();

  const menu = await menuOf(page);
  const veg = menu.find((dish) => dish.is_veg) as Dish;
  const meat = menu.find((dish) => !dish.is_veg) as Dish;

  // The same dish is fine for one and refused for the other.
  await add(page, meat);
  await expect(cartOf(asha).getByText(meat.name, { exact: true })).toBeVisible();
  await add(asha, meat);
  await expect(asha.getByRole("alert").getByText("This can't be added").first()).toBeVisible();
  await asha.getByRole("button", { name: "OK" }).first().click();
  await add(asha, veg);
  await expect(cartOf(page).getByText(veg.name, { exact: true })).toBeVisible();

  // Sharing it is refused too, and says because of whom.
  await page.getByRole("button", { name: `Add ${meat.name} for everyone` }).click();
  await expect(cartOf(page).getByText("This doesn't fit Asha's diet: Vegetarian.")).toBeVisible();

  // Guests change their own dishes only. The host changes any.
  const more = (who: Page, dish: Dish) =>
    cartOf(who).getByRole("button", { name: `One more ${dish.name}` });
  await expect(more(asha, veg)).toBeVisible();
  await expect(more(asha, meat)).toHaveCount(0);
  await expect(more(page, veg)).toBeVisible();
  await expect(asha.getByRole("button", { name: /Close group/ })).toHaveCount(0);

  await cartOf(page).getByRole("button", { name: "Asha" }).click();
  await expect(cartOf(page).getByText(meat.name, { exact: true })).toHaveCount(0);
  await cartOf(page).getByRole("button", { name: "Everyone" }).click();

  await page.getByRole("button", { name: "Close group and preview" }).click();
  await expect(page.getByText("Who pays what")).toBeVisible();
  await expect(cartOf(asha).getByText(/host has closed the group/)).toBeVisible();
  await expect(asha.getByRole("button", { name: `Add ${veg.name}`, exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(cartOf(page).getByText(/You can follow it in the chat/)).toBeVisible();
  await expect(cartOf(asha).getByText("The host has ordered for everyone.")).toBeVisible();
  await expect(cartOf(dev).getByText("The host has ordered for everyone.")).toBeVisible();

  const orders = (await (await call(page, "GET", "/orders")).json()).items;
  expect(orders).toHaveLength(1);
  await page.getByRole("link", { name: "Follow the order" }).click();
  await expect(page.getByRole("article", { name: "Your order" })).toBeVisible();
  for (const one of [asha, dev]) await one.context().close();
});

test("everyone sees a change within a second", async ({ page, browser }) => {
  const url = await startGroup(page);
  const others = [await friend(browser), await friend(browser)];
  await joinAs(others[0] as Page, url, "Asha", "Vegetarian");
  await joinAs(others[1] as Page, url, "Dev", "Vegetarian");
  const dish = (await menuOf(page)).find((one) => one.is_veg) as Dish;
  const everyone = [page, ...others];
  const id = page.url().split("/").at(-1);
  const taken: number[] = [];
  const { item } = await (
    await call(page, "POST", `/groups/${id}/items`, { dish_id: dish.id, quantity: 1 })
  ).json();
  // From the host pressing a button to the others seeing the new number.
  for (let quantity = 2; quantity <= 31; quantity++) {
    const seen = everyone.map((one) =>
      one.waitForFunction(
        (text) => document.querySelector("aside")?.textContent?.includes(text),
        one === page ? `${dish.name}: ${quantity}` : `${quantity} ×`,
        { polling: 20 },
      ),
    );
    const start = performance.now();
    const arrived = seen.map((one) => one.then(() => taken.push(performance.now() - start)));
    await call(page, "PATCH", `/groups/${id}/items/${item.id}`, { quantity });
    await Promise.all(arrived);
  }
  taken.sort((a, b) => a - b);
  const p95 = taken[Math.ceil(taken.length * 0.95) - 1] as number;
  console.log(`sync: ${taken.length} samples, p95 ${Math.round(p95)} ms`);
  expect(p95).toBeLessThan(1000);
  for (const one of others) await one.context().close();
});

test("a link works until it is revoked, and only once per person", async ({ page, browser }) => {
  const url = await startGroup(page);
  const asha = await friend(browser);
  await asha.goto(url);
  await asha.getByRole("button", { name: "Join", exact: true }).click();
  await expect(asha.getByText("Tell the others your name.")).toBeVisible();
  await expect(asha.getByText("Choose your allergies, or say that you have none.")).toBeVisible();
  await joinAs(asha, url, "Asha", "Vegetarian");

  // Opening it again leads back into the group, not into a second place.
  await asha.goto(url);
  await asha.waitForURL(/\/group\//);
  await expect(page.getByRole("heading", { name: /2 people/ })).toBeVisible();
  await expect(page.getByText(/1 of 3 joined/)).toBeVisible();

  await page.getByRole("button", { name: "Revoke link" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Revoke link" }).click();
  await expect(page.getByText("The link is revoked. Nobody new can join.")).toBeVisible();
  const late = await friend(browser);
  await late.goto(url);
  await expect(late.getByText("This link doesn't work any more.")).toBeVisible();
  await expect(asha.getByRole("heading", { name: /2 people/ })).toBeVisible();

  // A guest is nobody outside of the group.
  await asha.goto("/chat");
  await asha.waitForURL("/login");
  for (const one of [asha, late]) await one.context().close();
});

test("someone with an account signs in and joins as themselves", async ({ page, browser }) => {
  const url = await startGroup(page);
  const ravi = await friend(browser);
  await ravi.setExtraHTTPHeaders({ "X-Real-IP": "10.99.0.7" });
  const email = await readyUser(ravi, ["dairy"]);
  await ravi.getByRole("button", { name: "Sign out" }).click();
  await ravi.waitForURL("/");
  await ravi.goto(url);
  await ravi.getByRole("link", { name: "Sign in instead" }).click();
  await ravi.getByLabel("Email").fill(email);
  await ravi.getByLabel("Password").fill("Correct-horse-9-battery");
  await ravi.getByRole("button", { name: "Sign in" }).click();
  await ravi.waitForURL(url);
  await expect(ravi.getByText("Your saved diet and allergies apply.")).toBeVisible();
  await ravi.getByLabel("Your name").fill("Ravi");
  await ravi.getByRole("button", { name: "Join", exact: true }).click();
  await expect(cartOf(page).getByText("Dairy")).toBeVisible();
  await ravi.context().close();
});

for (const colorScheme of ["light", "dark"] as const) {
  test(`the group pages pass axe in ${colorScheme}`, async ({ page, browser }) => {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    const url = await startGroup(page);
    const phone = await browser.newContext({
      viewport: { width: 390, height: 800 },
      colorScheme,
      reducedMotion: "reduce",
    });
    const asha = await phone.newPage();
    await asha.goto(url);
    await expect(asha.getByLabel("Your name")).toBeVisible();
    await asha.getByRole("button", { name: "Join", exact: true }).click();
    await passesAxe(asha, "joining, with errors");
    await asha.getByLabel("Your name").fill("Asha Rao");
    await asha.getByRole("radio", { name: "Vegetarian", exact: true }).check();
    await asha.getByRole("checkbox", { name: "Peanuts" }).check();
    await asha.getByRole("button", { name: "Join", exact: true }).click();
    await expect(asha.getByRole("heading", { name: /2 people/ })).toBeVisible();
    const menu = await menuOf(page);
    await add(page, menu.find((dish) => !dish.is_veg) as Dish);
    await add(asha, menu.find((dish) => dish.is_veg) as Dish);
    await expect(cartOf(page).getByText("Nothing yet")).toHaveCount(0);
    await passesAxe(asha, "the menu on a phone");
    await asha.getByRole("button", { name: /View cart/ }).click();
    await passesAxe(asha, "the cart on a phone");
    const extra = await asha.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(extra, "wider than the screen").toBe(0);
    await passesAxe(page, "the host's view");
    if (process.env.SHOTS) {
      await page.screenshot({ path: `${process.env.SHOTS}/host-${colorScheme}.png` });
      await asha.screenshot({ path: `${process.env.SHOTS}/guest-${colorScheme}.png` });
    }
    await page.getByRole("button", { name: "Close group and preview" }).click();
    await expect(page.getByText("Who pays what")).toBeVisible();
    await passesAxe(page, "the preview");
    if (process.env.SHOTS)
      await page.screenshot({ path: `${process.env.SHOTS}/preview-${colorScheme}.png` });
    await phone.close();
  });
}
