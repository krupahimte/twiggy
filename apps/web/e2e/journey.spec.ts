import { expect, PASSWORD, signUp, test } from "./fixtures";

test("sign up, onboard, see the empty chat, and see a new token once", async ({
  page,
  context,
}) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto("/");
  await page.getByRole("link", { name: "Create an account" }).click();
  const email = await signUp(page);

  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(page.getByText("Choose one to go on.")).toBeVisible();
  await page.getByRole("radio", { name: "Jain" }).check();
  await page.getByRole("button", { name: "Next", exact: true }).click();

  // Skipping the allergy question must not count as "no allergies".
  await expect(page.getByRole("heading", { name: "Anything you're allergic to?" })).toBeFocused();
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(page.getByText("Choose your allergies, or say that you have none.")).toBeVisible();
  await page.getByRole("checkbox", { name: "Peanuts" }).check();
  await page.getByRole("checkbox", { name: "Dairy" }).check();
  await page.getByRole("button", { name: "Next", exact: true }).click();

  await page.getByRole("button", { name: "Finish" }).click();
  await expect(page.getByText("Choose your city.")).toBeVisible();
  await page.getByLabel("City").selectOption("Pune");
  await page.getByLabel("Delivery address").fill("12 MG Road, Camp, 411001");
  await page.getByLabel("Usual budget per order").fill("1,200");
  const saving = page.waitForRequest("**/api/v1/me/profile");
  await page.getByRole("button", { name: "Finish" }).click();
  expect((await saving).postDataJSON()).toEqual({
    diet: "jain",
    allergens: ["peanut", "dairy"],
    city: "Pune",
    address: "12 MG Road, Camp, 411001",
    default_budget_paise: 120_000,
  });

  await page.waitForURL("/chat");
  await expect(page.getByRole("heading", { name: "What do you feel like eating?" })).toBeVisible();
  const cart = page.getByRole("complementary", { name: "Cart" });
  await expect(cart.getByText("Your cart is empty. Tell Genie what you'd like.")).toBeVisible();
  await expect(page.getByText(email)).toBeVisible();

  await page.getByRole("link", { name: "Settings" }).click();
  await page.getByRole("link", { name: "Access tokens" }).click();
  await expect(page.getByText("Generate a bearer token to use Genie")).toBeVisible();
  await page.getByRole("button", { name: "Generate new" }).click();
  await page.getByLabel("Name").fill("claude-desktop");
  await page.getByRole("button", { name: "Generate", exact: true }).click();

  const field = page.getByRole("textbox", { name: "Your token" });
  await expect(field).toHaveValue(/^twg_[\w-]{43}$/);
  const raw = await field.inputValue();
  await page.getByRole("button", { name: "Copy" }).click();
  await expect(page.getByRole("button", { name: "Copied" })).toBeVisible();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(raw);

  // A stray key or click must not throw the only copy away.
  await page.keyboard.press("Escape");
  await page.mouse.click(5, 5);
  await expect(field).toBeVisible();
  await page.getByRole("button", { name: "Done" }).click();
  await expect(page.getByText("claude-desktop", { exact: true })).toBeVisible();
  expect(await page.content()).not.toContain(raw);
  await page.reload();
  await expect(page.getByText("claude-desktop", { exact: true })).toBeVisible();
  expect(await page.content()).not.toContain(raw);

  await page.getByRole("button", { name: "Revoke claude-desktop" }).click();
  await page.getByRole("button", { name: "Revoke", exact: true }).click();
  await expect(page.getByText("Generate a bearer token to use Genie")).toBeVisible();
});

test("sign out, fail to sign in, then sign in", async ({ page }) => {
  const email = await signUp(page);
  await page.goto("/chat");
  await expect(page.getByText("Finish your profile so Genie can order safely")).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();
  await page.waitForURL("/");
  expect(await page.context().cookies()).toEqual([]);

  await page.goto("/chat");
  await page.waitForURL("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("wrong");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("Email or password is incorrect.")).toBeVisible();
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL("/chat");
});

test("signup problems appear next to the field they are about", async ({ page }) => {
  const email = await signUp(page);
  await page.goto("/signup");
  const submit = page.getByRole("button", { name: "Create account" });
  await submit.click();
  await expect(page.getByLabel("Email")).toBeFocused();
  await expect(page.getByLabel("Email")).toHaveAccessibleDescription(/doesn't look like an email/);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("alllowercaseletters");
  await submit.click();
  await expect(page.getByLabel("Password")).toHaveAccessibleDescription(/with 3 of.*with 3 of/s);
  await page.getByLabel("Password").fill(PASSWORD);
  await submit.click();
  await expect(page.getByLabel("Email")).toHaveAccessibleDescription(/already exists/);
});
