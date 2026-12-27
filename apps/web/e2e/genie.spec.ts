import type { Page } from "@playwright/test";
import { call, expect, readyUser, signUp, test } from "./fixtures";

// Each reply takes several calls to the API, and an order takes a few seconds to arrive.
test.describe.configure({ timeout: 90_000 });

const say = async (page: Page, text: string) => {
  await page.getByRole("textbox", { name: "Message Genie" }).fill(text);
  // The last card can be there a moment before Genie's turn is over.
  await expect(page.getByRole("button", { name: "Send" })).toBeVisible({ timeout: 20_000 });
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

const strip = (page: Page) => page.getByRole("article", { name: "Your order", exact: true });

/** Makes trouble in the test server, for one order or preview. */
async function trouble(page: Page, path: string) {
  expect((await page.request.post(`http://127.0.0.1:8100/test/${path}`)).ok()).toBe(true);
}

/** The preview on screen: asking again for the same cart gives the same one. */
const previewId = async (page: Page): Promise<string> =>
  (await (await call(page, "POST", "/orders/preview")).json()).confirmation_id;

for (const [name, seconds] of [
  ["a dropped connection", 0],
  ["an API that is down for a moment", 5],
] as const) {
  test(`${name} while the food is cooking loses no update`, async ({ page }) => {
    await readyUser(page);
    await toPreview(page);
    const connections: Promise<Record<string, string>>[] = [];
    page.on("request", (request) => {
      if (request.url().includes("/events/")) connections.push(request.allHeaders());
    });
    await cards(page).getByRole("button", { name: "Confirm" }).click();
    await expect(strip(page).getByText("Accepted by the restaurant")).toBeVisible(patient);
    const [{ id }] = await orders(page);
    await trouble(page, `cut/${id}/${seconds}`);
    // Sooner than the page asks for the order by itself, so these come from the connection.
    await expect(strip(page).getByText("Delivered")).toBeVisible(patient);
    // The first connection starts from nothing, and the browser says where the next one goes on.
    const resumed = (await Promise.all(connections)).map((headers) => headers["last-event-id"]);
    expect(resumed[0]).toBeUndefined();
    expect(resumed[1]).toBeTruthy();
  });
}

test("a preview that expired during a slow chat orders nothing by button", async ({ page }) => {
  await page.clock.install();
  await readyUser(page);
  await toPreview(page);
  await trouble(page, `expire/${await previewId(page)}`);
  // The card still thinks it has time left, but the API decides.
  await cards(page).getByRole("button", { name: "Confirm" }).click();
  const failed = page.getByRole("dialog", { name: "Your order was NOT placed" });
  await expect(failed).toBeVisible(patient);
  await failed.getByRole("button", { name: "Close" }).last().click();
  expect(await orders(page)).toEqual([]);

  await cards(page).getByRole("button", { name: "Preview again" }).click();
  await expect(cards(page)).toHaveCount(2, patient);
  const fresh = cards(page).last();
  await expect(fresh.getByRole("button", { name: "Confirm" })).toBeVisible();
  // And without a click, the card gives up by itself after two minutes.
  await page.clock.fastForward(120_000);
  await expect(fresh.getByRole("button", { name: "Preview again" })).toBeVisible();
  await expect(fresh.getByRole("button", { name: "Confirm" })).toHaveCount(0);
});

test("a yes to an expired preview gets a new preview, and its own yes orders", async ({ page }) => {
  await readyUser(page);
  await toPreview(page);
  await trouble(page, `expire/${await previewId(page)}`);
  await say(page, "yes");
  await expect(cards(page)).toHaveCount(2, patient);
  expect(await orders(page)).toEqual([]);
  await say(page, "yes");
  await expect(page.getByText("Your order is placed.")).toBeVisible(patient);
  expect(await orders(page)).toHaveLength(1);
});

test("a model that never finishes is stopped, and the chat goes on", async ({ page }) => {
  await readyUser(page);
  await say(page, "search for ever");
  await expect(page.getByText("I'm not finished. How shall I go on?")).toBeVisible(patient);
  // Eight steps, and the last one is for the answer.
  await expect(page.getByRole("log").locator("details")).toHaveCount(7);
  await say(page, "something nice");
  await expect(page.getByText("Sweet or savoury?")).toBeVisible(patient);
});

test("a new user is led from an empty profile to the first order", async ({ page }) => {
  await signUp(page);
  await page.goto("/chat");
  await expect(page.getByRole("link", { name: "Finish your profile" })).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Message Genie" })).toBeDisabled();
  // Genie knows no diet or allergies yet, so not even a request past the page may start it.
  const csrf = (await page.context().cookies()).find(({ name }) => name === "twg_csrf")?.value;
  const refused = await page.request.post("/api/agent/stream", {
    data: { messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }] },
    headers: { "X-CSRF-Token": csrf ?? "" },
  });
  expect(refused.status()).toBe(403);
  expect((await refused.json()).error.code).toBe("AUTH_PROFILE_REQUIRED");
  expect((await (await call(page, "GET", "/tokens")).json()).items).toEqual([]);

  // Only what the API insists on: no address and no budget.
  await call(page, "PATCH", "/me/profile", { diet: "veg", allergens: [], city: "Pune" });
  await page.goto("/chat");
  await say(page, "spicy paneer under ₹300");
  const second = page.getByRole("log").getByRole("button", { name: /^Add / }).nth(1);
  await second.click(patient);
  await expect(page.getByText("Add your delivery address in the settings first.")).toBeVisible(
    patient,
  );
  await expect(cartOf(page).getByText("1 item")).toBeVisible();
  await expect(cards(page)).toHaveCount(0);

  await call(page, "PATCH", "/me/profile", { address: "1 Test Street" });
  await say(page, "Preview my order");
  await cards(page).getByRole("button", { name: "Confirm" }).click(patient);
  await expect(cards(page).getByText("Order placed")).toBeVisible(patient);
  expect(await orders(page)).toHaveLength(1);
});

test("a delivered order is remembered in the next chat, until the user purges it", async ({
  page,
}) => {
  await readyUser(page);
  await toPreview(page);
  const dish = (await cards(page).getByRole("listitem").first().innerText()).split("\n")[1] ?? "";
  expect(dish).toBeTruthy();
  await cards(page).getByRole("button", { name: "Confirm" }).click();
  await expect(strip(page).getByText("Delivered")).toBeVisible(patient);

  const usual = async () => {
    await page.goto("/chat");
    await say(page, "my usual please");
    await expect(page.getByText(/^(Last time you had|I don't know your usual)/)).toBeVisible(
      patient,
    );
  };
  await usual();
  await expect(page.getByText(`Last time you had ${dish}.`)).toBeVisible();

  await page.goto("/settings/profile");
  await page.getByRole("button", { name: "Forget my past orders" }).click();
  const sure = page.getByRole("dialog", { name: "Forget your past orders?" });
  await sure.getByRole("button", { name: "Forget them" }).click();
  await expect(page.getByText("Genie has forgotten 1 order.")).toBeVisible();
  await usual();
  await expect(page.getByText("I don't know your usual yet.")).toBeVisible();
});
