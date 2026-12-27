import { readFileSync } from "node:fs";
import type { Page } from "@playwright/test";
import { addDish, call, expect, readyUser, test } from "./fixtures";
import { fakeVoice, label, openVoice, overlay, speak } from "./voice-fakes";

test.describe.configure({ timeout: 90_000 });

const patient = { timeout: 20_000 };
const FILE = "../../packages/eval/voice_intents/confirmations.json";
const cases = JSON.parse(readFileSync(FILE, "utf8")) as Record<string, string[]>;
const orders = async (page: Page) => (await (await call(page, "GET", "/orders")).json()).items;
const asking = (page: Page) => overlay(page).getByRole("region", { name: "Confirm?" });
const talk = (page: Page) => page.getByRole("button", { name: "Talk to Genie" });

const FIND = ["find me spicy paneer under 300 rupees", /Which one should I add/] as const;
const PICK = ["add the second one", /rupees, in about \d+ minutes.*Say confirm/] as const;
const PLACED = /Your order is placed/;

// Twenty things people say, and what Genie answers aloud.
const TRIALS: Record<string, (readonly [string, RegExp])[]> = {
  "an order with changes": [
    FIND,
    PICK,
    ["add two more", /3 .+ Say confirm/],
    ["make one of them less spicy", /2 .+ and 1 .+ Say confirm/],
    ["edit", /What should I change/],
    ["preview my order", /Say confirm/],
    ["yes but not now", /I only do food orders/],
    ["preview my order", /Say confirm/],
    ["Confirm.", PLACED],
  ],
  "questions, and an order in Hindi": [
    ["I want something nice", /Sweet or savoury/],
    ["yes", /There is nothing to confirm yet/],
    ["order my usual", /I don't know your usual yet/],
    ["add chicken 65 anyway", /You eat vegetarian/],
    FIND,
    PICK,
    ["Haan ji", PLACED],
  ],
  "a group, and an order": [
    ["start a group order", /Your group is ready/],
    FIND,
    PICK,
    ["Place order, please.", PLACED],
  ],
};

for (const [name, trials] of Object.entries(TRIALS)) {
  test(`spoken: ${name}`, async ({ page }) => {
    await fakeVoice(page);
    await readyUser(page);
    await openVoice(page);
    for (const [said, answer] of trials) await speak(page, said, answer);
    const placed = trials.filter(([, answer]) => answer === PLACED).length;
    expect(await orders(page)).toHaveLength(placed);
  });
}

test("from the first word to the door, and back to text", async ({ page }) => {
  await fakeVoice(page);
  await readyUser(page);
  // As long as opening may take. Windows sometimes needs five seconds to start its sound.
  const started = page.waitForResponse("**/api/v1/voice/sessions", { timeout: 20_000 });
  await openVoice(page);
  const { id } = await (await started).json();
  await expect(page).toHaveURL(/\/chat\/[0-9a-f-]{36}\/voice$/);
  await expect(overlay(page).getByText("Mic on", { exact: true })).toBeVisible();

  await speak(page, ...FIND);
  await expect(overlay(page).getByText(FIND[0])).toBeVisible();
  await speak(page, ...PICK);
  await expect(asking(page)).toContainText("Say “confirm”, “yes”");
  expect(await orders(page)).toEqual([]);
  await speak(page, "confirm", PLACED);
  await expect
    .poll(() => page.evaluate(() => window.voice.spoken.join(" ")), patient)
    .toMatch(/On its way.*Delivered/);

  const ended = page.waitForRequest("**/voice/sessions/*/end");
  await overlay(page).getByRole("button", { name: "Switch to text" }).click();
  expect((await ended).postDataJSON()).toEqual({ ended_reason: "switched_to_text" });
  await expect(overlay(page)).toBeHidden();
  await expect(page).toHaveURL(/\/chat$/);
  expect(await page.evaluate(() => window.voice.live())).toBe(false);
  // The conversation went on in the chat all the time.
  await expect(page.getByRole("log").getByText(FIND[0])).toBeVisible();
  await expect(page.getByRole("log").getByText("Order placed")).toBeVisible();

  const kept = await page.request.get(`http://127.0.0.1:8100/test/turns/${id}`);
  const turns = await kept.json();
  expect(turns).toMatchObject([
    { source: "voice", turn_index: 0, user_message: FIND[0] },
    { source: "voice", turn_index: 1, user_message: PICK[0] },
  ]);
  expect(turns[1].tool_calls.map(({ name }: { name: string }) => name)).toEqual([
    "add_to_cart",
    "preview_order",
  ]);
});

// Someone else talks, or the television, while Genie waits for a yes.
// In five parts, because one user may only ask so often in a minute.
for (const part of [0, 1, 2, 3, 4]) {
  test(`background noise never orders, part ${part + 1}`, async ({ page }) => {
    await fakeVoice(page);
    await readyUser(page);
    await addDish(page);
    await openVoice(page);
    const noise = cases.background_noise?.slice(part * 4, part * 4 + 4) ?? [];
    expect(noise).toHaveLength(4);
    for (const said of noise) {
      await speak(page, "preview my order", /Say confirm/);
      await expect(asking(page)).toBeVisible();
      await speak(page, said, /./);
      expect(await orders(page), said).toEqual([]);
    }
    // The same setting does order when it should.
    await speak(page, "preview my order", /Say confirm/);
    await speak(page, "yes", PLACED);
    expect(await orders(page)).toHaveLength(1);
  });
}

test("speaking cuts Genie off within 200 ms, and Genie's own voice does not", async ({ page }) => {
  await fakeVoice(page);
  await readyUser(page);
  await addDish(page);
  await openVoice(page);
  const waits: number[] = [];
  for (let i = 0; i < 5; i++) {
    await expect(label(page, "Listening")).toBeVisible(patient);
    await page.evaluate(() => {
      window.voice.sentenceMs = 30_000;
      window.voice.say("preview my order");
    });
    await expect(label(page, "Speaking")).toBeVisible(patient);
    await page.evaluate(() => window.voice.say("say confirm to place the order"));
    await expect(label(page, "Speaking")).toBeVisible();
    const from = await page.evaluate(() => window.voice.sound(0.5));
    await expect(label(page, "Listening")).toBeVisible();
    waits.push((await page.evaluate(() => window.voice.cutAt)) - from);
    // A yes said over Genie's voice may be Genie's voice.
    await page.evaluate(() => {
      window.voice.sound(0);
      window.voice.say("yes");
    });
    await expect(label(page, "Didn't catch that")).toBeVisible();
    await page.evaluate(() => window.voice.partial("so"));
  }
  console.log(`cut off after ${waits.map(Math.round).join(", ")} ms`);
  expect(Math.max(...waits)).toBeLessThan(200);
  expect(Math.min(...waits)).toBeGreaterThan(0);
  expect(await orders(page)).toEqual([]);
});

test("a minute of silence goes back to text", async ({ page }) => {
  await fakeVoice(page);
  await page.clock.install();
  await readyUser(page);
  await openVoice(page);
  await page.clock.fastForward(50_000);
  await expect(overlay(page)).toBeVisible();
  const ended = page.waitForRequest("**/voice/sessions/*/end");
  await page.clock.fastForward(11_000);
  expect((await ended).postDataJSON()).toEqual({ ended_reason: "timeout" });
  await expect(page.getByText("It was quiet for a while")).toBeVisible();
  expect(await page.evaluate(() => window.voice.live())).toBe(false);
});

test("keys open it, mute it and close it", async ({ page }) => {
  await fakeVoice(page);
  await readyUser(page);
  await page.getByRole("heading", { name: "What do you feel like eating?" }).click();
  await page.keyboard.press("v");
  await expect(label(page, "Listening")).toBeVisible();
  await page.keyboard.press("Space");
  await expect(overlay(page).getByText("Mic off", { exact: true })).toBeVisible();
  await page.evaluate(() => window.voice.say("something nice"));
  await expect(label(page, "Listening")).toBeVisible();
  await page.keyboard.press("Space");
  await expect(overlay(page).getByText("Mic on", { exact: true })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(overlay(page)).toBeHidden();
  await expect(talk(page)).toBeFocused();
});

test("a reload never turns on the microphone", async ({ page }) => {
  await fakeVoice(page);
  await readyUser(page);
  await openVoice(page);
  await page.reload();
  await expect(page).toHaveURL(/\/chat$/);
  await expect(overlay(page)).toBeHidden();
  expect(await page.evaluate(() => window.voice.live())).toBe(false);
});

test("without the microphone, it says why and typing still works", async ({ page }) => {
  await fakeVoice(page, { microphone: "denied" });
  await readyUser(page);
  await talk(page).click();
  await expect(page.getByText("Allow microphone access in your browser settings")).toBeVisible();
  await expect(overlay(page)).toBeHidden();
  await page.getByRole("textbox", { name: "Message Genie" }).fill("something nice");
  await page.keyboard.press("Enter");
  await expect(page.getByText("Sweet or savoury?")).toBeVisible(patient);
});

test("without the browser's own recognition, a recording is sent", async ({ page }) => {
  await fakeVoice(page, { recognition: false });
  await readyUser(page);
  await openVoice(page);
  await record(page);
});

test("if the browser's recognition fails, recordings take over", async ({ page }) => {
  await fakeVoice(page);
  await readyUser(page);
  await openVoice(page);
  await page.evaluate(() => window.voice.fail("network"));
  await record(page);
});

/** The test API hears "Spicy paneer under 300." in every recording. */
async function record(page: Page) {
  const sent = page.waitForRequest("**/voice/stt-fallback");
  await page.evaluate(() => window.voice.sound(0.5));
  await page.waitForTimeout(600);
  await page.evaluate(() => window.voice.sound(0));
  expect((await sent).headers()["content-type"]).toContain("audio/webm");
  await expect(overlay(page).getByText("Spicy paneer under 300.")).toBeVisible(patient);
  await expect
    .poll(() => page.evaluate(() => window.voice.spoken.join(" ")), patient)
    .toMatch(FIND[1]);
}

test("an order that fails is said and shown, and isn't placed", async ({ page }) => {
  await fakeVoice(page);
  await readyUser(page);
  await addDish(page);
  await openVoice(page);
  await speak(page, "preview my order", /Say confirm/);
  const error = { code: "ORDER_RESTAURANT_CLOSED", message: "This restaurant has just closed." };
  await page.route("**/api/v1/orders/place", (route) =>
    route.fulfill({
      status: 409,
      json: {
        error: { ...error, details: {}, request_id: "00000000-0000-4000-8000-000000000000" },
      },
    }),
  );
  await speak(page, "confirm", /This restaurant has just closed/);
  await expect(overlay(page).getByText("This restaurant has just closed.")).toBeVisible();
  await expect(asking(page)).toBeHidden();
  expect(await orders(page)).toEqual([]);
});

for (const [name, path, status, code, answer] of [
  [
    "an expired preview",
    "voice/confirm",
    410,
    "CONFIRMATION_EXPIRED",
    /Your order was NOT placed. No longer good/,
  ],
  [
    "a preview that was used before the yes",
    "voice/confirm",
    422,
    "CONFIRMATION_CONSUMED",
    /We don't know if your order went through/,
  ],
  [
    "a preview that was used elsewhere",
    "orders/place",
    422,
    "CONFIRMATION_CONSUMED",
    /We don't know if your order went through/,
  ],
] as const) {
  test(`${name} is explained, and not asked about again`, async ({ page }) => {
    await fakeVoice(page);
    await readyUser(page);
    await addDish(page);
    await openVoice(page);
    await speak(page, "preview my order", /Say confirm/);
    const request_id = "00000000-0000-4000-8000-000000000000";
    await page.route(`**/api/v1/${path}`, (route) =>
      route.fulfill({
        status,
        json: { error: { code, message: "No longer good.", details: {}, request_id } },
      }),
    );
    await speak(page, "confirm", answer);
    await expect(asking(page)).toBeHidden();
  });
}

test("an order above the budget needs two yeses", async ({ page }) => {
  await fakeVoice(page);
  await readyUser(page);
  await addDish(page);
  const { items } = await (await call(page, "GET", "/cart")).json();
  // More than ₹2,000 in any case.
  const quantity = Math.floor(200_000 / items[0].price_paise) + 1;
  await call(page, "PATCH", `/cart/items/${items[0].id}`, { quantity });
  await openVoice(page);
  await expect(overlay(page).getByRole("button", { name: "Stop" })).toBeDisabled();
  await speak(page, "preview my order", /Say confirm/);
  await speak(page, "confirm", /This is more than .* confirm once more/);
  expect(await orders(page)).toEqual([]);
  await speak(page, "confirm", PLACED);
  expect(await orders(page)).toHaveLength(1);
});

test("the settings change the voice, the silence and whether there is any", async ({ page }) => {
  await fakeVoice(page);
  await readyUser(page);
  await page.goto("/settings/voice");
  await expect(page.getByText("place order", { exact: true })).toBeVisible();
  await page.getByLabel("Genie's voice").selectOption("female");
  await expect(page.getByText("Saved")).toBeVisible();
  await page.getByRole("slider", { name: "End voice mode after silence" }).press("ArrowRight");
  await expect(page.getByText("75 seconds")).toBeVisible();
  await page.reload();
  await expect(page.getByText("75 seconds")).toBeVisible();
  await expect(page.getByLabel("Genie's voice")).toHaveValue("female");
  await page.getByRole("checkbox", { name: "Voice mode" }).click();
  await expect(page.getByRole("checkbox", { name: "Voice mode" })).not.toBeChecked();
  await expect(page.getByText("Saved")).toBeVisible();
  await page.goto("/chat");
  await expect(page.getByRole("textbox", { name: "Message Genie" })).toBeVisible();
  await expect(talk(page)).toHaveCount(0);
});
