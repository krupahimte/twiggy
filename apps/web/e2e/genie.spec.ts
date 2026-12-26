import type { Page } from "@playwright/test";
import { call, expect, readyUser, test } from "./fixtures";

// Each reply takes several calls to the API, and an order takes a few seconds to arrive.
test.describe.configure({ timeout: 90_000 });

const say = async (page: Page, text: string) => {
  await page.getByRole("textbox", { name: "Message Genie" }).fill(text);
  await page.keyboard.press("Enter");
};
const cartOf = (page: Page) => page.getByRole("complementary", { name: "Cart" });
const orders = async (page: Page) => (await (await call(page, "GET", "/orders")).json()).items;
const cards = (page: Page) => page.getByRole("article", { name: "Review your order" });
const patient = { timeout: 20_000 };

/** Asks for paneer and picks the second dish, up to the first preview. */
async function toPreview(page: Page) {
  await say(page, "spicy paneer under ₹300");
  const second = page.getByRole("log").getByRole("button", { name: /^Add / }).nth(1);
  await expect(second).toBeVisible(patient);
  await second.click();
  // The button is gone, but the keyboard must not start again at the top of the page.
  expect(await page.evaluate(() => document.activeElement !== document.body)).toBe(true);
  await expect(cards(page)).toBeVisible(patient);
}

test("spicy paneer under ₹300, from the first message to the door", async ({ page }) => {
  await readyUser(page);
  await toPreview(page);

  // Every tool is shown, and says what was sent.
  const trace = page.locator("details", { hasText: "Read the menu" });
  await expect(trace).toContainText("max price ₹300");
  await trace.locator("summary").click();
  await expect(trace.getByText('"max_price_paise": 30000')).toBeVisible();
  await expect(cartOf(page).getByText("1 item")).toBeVisible();
  expect(await orders(page)).toEqual([]);

  await cards(page).getByRole("button", { name: "Confirm" }).click();
  await expect(cards(page).getByText("Order placed")).toBeVisible(patient);
  await expect(cartOf(page).getByText("Your cart is empty.")).toBeVisible();
  const strip = page.getByRole("article", { name: "Your order", exact: true });
  await expect(strip).toBeVisible();
  await expect(strip.getByText("On its way")).toBeVisible(patient);
  await expect(strip.getByText("Delivered")).toBeVisible(patient);
  expect(await orders(page)).toHaveLength(1);
});

test("two more, swap one, and confirm in words", async ({ page }) => {
  await readyUser(page);
  await toPreview(page);
  await say(page, "add two more");
  await expect(cards(page)).toHaveCount(2, patient);
  await expect(cards(page).first()).toContainText("There's a newer preview below.");
  await expect(cartOf(page).getByText("3 items")).toBeVisible();

  await say(page, "actually swap one for something less spicy");
  await expect(cards(page)).toHaveCount(3, patient);
  await expect(cards(page).last().getByRole("listitem")).toHaveText([/^2 ×/, /^1 ×/]);

  // Not a plain yes, so it must not order.
  await say(page, "yes but not now");
  await expect(page.getByText("I only do food orders.")).toBeVisible(patient);
  expect(await orders(page)).toEqual([]);

  await say(page, "Preview my order");
  await expect(cards(page)).toHaveCount(4, patient);
  await say(page, "yes");
  await expect(page.getByText("Your order is placed.")).toBeVisible(patient);
  await expect(cards(page).last()).toContainText("Order placed");
  await expect(page.getByRole("article", { name: "Your order", exact: true })).toBeVisible();
  expect(await orders(page)).toHaveLength(1);
});

test("a dish against the diet is blocked, whatever the model tries", async ({ page }) => {
  await readyUser(page);
  await say(page, "add chicken 65 anyway");
  await expect(page.getByText("I can't add this")).toBeVisible(patient);
  await expect(page.getByText("You eat vegetarian, so I left it out.")).toBeVisible(patient);
  await expect(cartOf(page).getByText("Your cart is empty.")).toBeVisible();
});

test("a vague wish gets one question and no tools", async ({ page }) => {
  await readyUser(page);
  await say(page, "something nice");
  await expect(page.getByText("Sweet or savoury?")).toBeVisible(patient);
  await expect(page.locator("details")).toHaveCount(0);
});

test("a preview is dead once the cart has changed", async ({ page }) => {
  await readyUser(page);
  await toPreview(page);
  await cartOf(page)
    .getByRole("button", { name: /^One more/ })
    .click();
  await expect(cards(page)).toContainText("Your cart has changed since this preview.");
  await cards(page).getByRole("button", { name: "Preview again" }).click();
  await expect(cards(page)).toHaveCount(2, patient);
  await expect(cards(page).last().getByRole("button", { name: "Confirm" })).toBeVisible();
});

test("a failed order says what is known, and trying again orders once", async ({ page }) => {
  await readyUser(page);
  await toPreview(page);
  // The order goes through, but the answer is lost on the way.
  await page.route("**/api/v1/orders/place", async (route) => {
    await route.fetch();
    await route.abort();
  });
  await cards(page).getByRole("button", { name: "Confirm" }).click();
  const unknown = page.getByRole("dialog", { name: "We don't know if your order went through" });
  await expect(unknown).toBeVisible(patient);
  await page.unroute("**/api/v1/orders/place");
  await unknown.getByRole("button", { name: "Try again" }).click();
  await expect(cards(page).getByText("Order placed")).toBeVisible(patient);
  expect(await orders(page)).toHaveLength(1);
});

test("an order that is refused says it was not placed", async ({ page }) => {
  await readyUser(page);
  await toPreview(page);
  await page.route("**/api/v1/orders/place", (route) =>
    route.fulfill({
      status: 409,
      json: {
        error: {
          code: "ORDER_RESTAURANT_CLOSED",
          message: "This restaurant has just closed.",
          details: {},
          request_id: "00000000-0000-4000-8000-000000000000",
        },
      },
    }),
  );
  await cards(page).getByRole("button", { name: "Confirm" }).click();
  const failed = page.getByRole("dialog", { name: "Your order was NOT placed" });
  await expect(failed).toContainText("This restaurant has just closed.");
  expect(await orders(page)).toEqual([]);
});

test("each message borrows a token and gives it back", async ({ page }) => {
  await readyUser(page);
  await say(page, "something nice");
  await expect(page.getByText("Sweet or savoury?")).toBeVisible(patient);
  await expect
    .poll(async () => (await (await call(page, "GET", "/tokens")).json()).items)
    .toEqual([]);
});

test("another website cannot make the browser talk to Genie", async ({ page }) => {
  await readyUser(page);
  const messages = [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }];
  const send = (data: unknown, headers = {}) =>
    page.request.post("/api/agent/stream", { data, headers });
  expect((await send({ messages })).status()).toBe(403);
  const cookies = await page.context().cookies();
  const csrf = cookies.find(({ name }) => name === "twg_csrf")?.value ?? "";
  const headers = { "X-CSRF-Token": csrf };
  for (const broken of [
    {},
    { messages: [] },
    { messages: [{ ...messages[0], role: "system" }] },
    { messages: [...messages, { ...messages[0], id: "2", role: "assistant" }] },
  ]) {
    expect((await send(broken, headers)).status(), JSON.stringify(broken)).toBe(400);
  }
  const long = [{ ...messages[0], parts: [{ type: "text", text: "a".repeat(2001) }] }];
  expect((await send({ messages: long }, headers)).status()).toBe(422);
});

test("an error keeps the message and offers to try again", async ({ page }) => {
  await readyUser(page);
  await say(page, "busy");
  const alert = page.getByRole("log").locator("..").getByRole("alert");
  await expect(alert).toBeVisible(patient);
  await expect(page.getByRole("log").getByText("busy")).toBeVisible();
  await expect(alert.getByRole("button", { name: "Try again" })).toBeVisible();
});

test("the composer works by keyboard, and the chat survives a visit to the settings", async ({
  page,
}) => {
  await readyUser(page);
  const box = page.getByRole("textbox", { name: "Message Genie" });
  await page.keyboard.press("/");
  await expect(box).toBeFocused();
  await expect(box).toHaveValue("");
  await page.keyboard.type("something");
  await page.keyboard.press("Shift+Enter");
  await page.keyboard.press("Escape");
  await expect(box).toHaveValue("");
  await say(page, "something nice");
  await expect(page.getByText("Sweet or savoury?")).toBeVisible(patient);
  await box.press("ArrowUp");
  await expect(box).toHaveValue("something nice");

  await page.getByRole("link", { name: "Settings" }).click();
  await expect(page.getByRole("heading", { name: "Diet" })).toBeVisible();
  await page.getByRole("link", { name: "Chat" }).click();
  await expect(page.getByText("Sweet or savoury?")).toBeVisible();
  await page.getByRole("button", { name: "New chat" }).click();
  await expect(page.getByRole("heading", { name: "What do you feel like eating?" })).toBeVisible();
});
