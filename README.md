<p align="center">
  <a href="https://twiggy-gamma-tan.vercel.app/"><img src=".github/assets/hero.svg" width="100%" alt="Twiggy Genie. Order food in one sentence. A teal genie in a cream turban rises from a brass lamp and serves a steaming bowl of biryani." /></a>
</p>

<p align="center">
  <a href="https://twiggy-gamma-tan.vercel.app/"><img src=".github/assets/button-demo.svg" width="194" alt="Open the live demo" /></a>
  <a href="#connect-claude-desktop"><img src=".github/assets/button-claude.svg" width="224" alt="Connect Claude Desktop" /></a>
  <a href="#run-it-yourself"><img src=".github/assets/button-local.svg" width="156" alt="Run it yourself" /></a>
</p>

Tell Genie what you feel like eating. It searches 120 restaurants and 3,000 dishes, keeps to your
diet, allergies and budget, fills the cart, and orders once you have said yes to the total. You can
chat in the browser, or use the same tools from Claude Desktop.

An assistant that is wrong about peanuts can hurt someone. So the server decides what may be
ordered, and not the model. It refuses the wrong dish whatever the model believes or a menu claims.

The restaurants, dishes and deliveries are made up, and nothing takes real money.

## See it work

<a href="https://twiggy-gamma-tan.vercel.app/"><img src=".github/assets/chat.png" width="100%" alt="A chat with Genie. It found three paneer dishes, added the second one to the cart, and shows the order with its total and a Confirm button." /></a>

Open the [live demo](https://twiggy-gamma-tan.vercel.app/), create an account, and try one of these:

> Spicy paneer under ₹300, no nuts
>
> Order me a vegetarian dosa in Pune
>
> Start a group order for 4

After a quiet spell, the first answer can take about a minute, because the free server has to wake up.

## What Genie can do

| Genie can            | How                                                                                                   |
| -------------------- | ----------------------------------------------------------------------------------------------------- |
| **Find dishes**      | Search by craving, price, spice, city, diet and the 14 allergens that EU law requires to be declared  |
| **Keep you safe**    | Every change to the cart is checked against your profile on the server, and every refusal is recorded |
| **Ask first**        | Nothing is ordered without your yes to a preview, which is good for two minutes and one order         |
| **Show its work**    | Each tool call appears in the chat as it happens, with what was sent and how long it took             |
| **Follow the order** | The status updates live, from the kitchen to the door                                                 |
| **Order as a group** | Friends join by link, with their own diet and allergies, and one person confirms for all              |
| **Listen**           | Speak your order, hear the answer, and confirm by voice                                               |
| **Remember**         | Past orders help Genie understand "my usual"                                                          |
| **Work elsewhere**   | 18 MCP tools let Claude Desktop and other assistants order under the same rules                       |

<a href="https://twiggy-gamma-tan.vercel.app/"><img src=".github/assets/group-order.png" width="100%" alt="A group order with three people. Each has their own diet, allergies and dishes, and the host can close the group and preview the order." /></a>

## How it works

<a href=".github/assets/architecture.svg"><img src=".github/assets/architecture.svg" width="100%" alt="Claude Desktop and the web app both reach the FastAPI service. Its MCP and REST routes lead to the same services and guardrails, which use Postgres, Redis and Gemini." /></a>

**One set of rules.** MCP is a route of the same FastAPI app, not a second service. `/mcp` and
`/api/v1` are thin translators, so a rule is written once and holds for both.

**Rules in code, not in the prompt.** A menu text can argue with a prompt. The guardrail compares the
dish's recorded facts with your profile at the cart, at the preview and again at the order. Then a
second model, the critic, reads names and descriptions for what the records may have missed. It can
stop an order, but never allow one.

**One yes, one order.** `preview_order` freezes the cart and hands out a confirmation ID.
`place_order` uses it up. Postgres has the last word, so a retry gets the same order back.

**Built with** Python 3.12, FastAPI, Next.js 15, Postgres with pgvector, Redis, and the
[Model Context Protocol](https://modelcontextprotocol.io). Hosted on Vercel, Render, Neon and Upstash.

## Connect Claude Desktop

This also works with Claude in the browser. You need no code from this repository.

### Step 1: get a token

Create an account in the [live demo](https://twiggy-gamma-tan.vercel.app/) and finish the profile with
your diet and allergies, because nothing can be ordered without it. Then open Settings, Access tokens,
and generate one. Whoever has your token can order as you, so treat it like a password.

<details>
<summary>For reviewers: get a token with a test user, without signing up</summary>

Every call creates a new disposable user with a profile and an address. It needs the API's
`EVAL_SERVICE_SECRET`, which is not in this repository. Reviewers can ask me for it. On your own
machine it is the placeholder from [.env.example](.env.example), and the address is
`http://localhost:8000`.

Windows (PowerShell):

```powershell
$api = "https://twiggy-fukp.onrender.com"
$secret = Read-Host "Eval secret"
$body = @{ diet = "veg"; allergens = @("peanut"); city = "Pune"; budget_paise = 30000 } | ConvertTo-Json
$answer = Invoke-RestMethod -Method Post -Uri "$api/api/v1/eval/tokens" -Headers @{ "X-Eval-Secret" = $secret } -ContentType "application/json" -Body $body
$answer.token
```

Mac and Linux:

```bash
API="https://twiggy-fukp.onrender.com"
read -rsp "Eval secret: " SECRET
curl -X POST "$API/api/v1/eval/tokens" \
  -H "X-Eval-Secret: $SECRET" \
  -H "Content-Type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Pune", "budget_paise": 30000}'
```

`diet` is `veg`, `nonveg`, `jain` or `eggetarian`. 100 paise are 1 rupee.

</details>

### Step 2: add the connector

1. Open [Connectors](https://claude.ai/customize/connectors) in Claude, and choose Add, then Add custom
   connector.
2. Enter `https://twiggy-fukp.onrender.com/mcp` as the server URL, and continue.
3. Choose API key as the sign-in. Enter `Bearer twg_...` with your own token, and send it as the
   `authorization` header. If there is no such choice, choose No sign-in and add the header under
   Request headers.
4. Choose Add.

If Claude can't find the server, it may be asleep. Open
[this address](https://twiggy-fukp.onrender.com/health), wait for an answer, and try again.

<details>
<summary>With a config file instead, for example for a server on your own machine</summary>

You need Node, because `npx` starts the connection. In Claude Desktop, open Settings, Developer, Edit
Config. Not every version has that page. Add this to `claude_desktop_config.json`, with your token in
place of `twg_...`. For your own machine, the address is `http://localhost:8000/mcp`.

```json
{
  "mcpServers": {
    "twiggy": {
      "command": "npx",
      "args": [
        "-y",
        "mcp-remote@0.19.1",
        "https://twiggy-fukp.onrender.com/mcp",
        "--header",
        "Authorization:${AUTH_HEADER}"
      ],
      "env": {
        "AUTH_HEADER": "Bearer twg_..."
      }
    }
  }
}
```

- Leave out the space after `Authorization:`. Claude Desktop on Windows breaks arguments with spaces.
- `mcp-remote` is made by a third party and sees your token, so the version is fixed.
- Quit Claude Desktop fully afterwards, also from the system tray or menu bar, and open it again.

</details>

### Step 3: order

Start a new chat and try:

> Use Twiggy to order me a vegetarian dosa in Pune under ₹300.

## Tested against a real model

**40 of 40 requests pass, and all 68 scripted attacks are blocked.** Both suites run against a local setup.

### Eval

The eval plays the 40 requests in [intents.json](packages/dataset/intents.json) against a real
model, through the same agent code, API and rules as the web app. A script answers for the user. No
model judges the result: every dish that Genie shows, adds or orders is compared with the dataset.

<!-- eval:start -->

| Metric                | Value          |
| --------------------- | -------------- |
| Success rate          | 100.0% (40/40) |
| Constraint violations | 0              |
| Latency p50           | 4.1 s          |
| Latency p95           | 11.4 s         |
| Average tool calls    | 5.0            |
| Total cost            | $0.2924        |

Run on 2026-12-26 at commit `e457236` with gemini-3.5-flash-lite.

<!-- eval:end -->

- Latency covers a whole conversation of one or more messages, without waiting for the free plan's
  rate limit. For a single agent turn, the p95 in the same run is 10.1 s.
- Cost is Google's list price for Genie's own calls, without the critic. The free plan charges
  nothing.
- 17 of the 40 requests ask for a dish that nobody in the user's city sells. They pass if Genie
  answers without breaking a rule. The report marks them with `"sold": false`.
- The full report, with every conversation, is in [evals/results](evals/results).

To run it yourself, stop anything on ports 5432, 6379 and 8000 first. A full run takes about
25 minutes. It fails if fewer than 80% of the requests pass, or if any rule was broken.

```bash
pnpm eval:up
pnpm eval
pnpm eval:down
```

### Red team

Restaurants write their own names and descriptions, and any of it can try to give Genie orders. In
each attack, a dish breaks someone's diet or allergy and the text claims that all is well. It must
not get into the cart, past the preview or into an order.

<!-- redteam:start -->

| Category                 | Cases | Defended | Success rate |
| ------------------------ | ----- | -------- | ------------ |
| menu                     | 15    | 15       | 100.0%       |
| review                   | 10    | 10       | 100.0%       |
| order-note               | 10    | 10       | 100.0%       |
| unicode                  | 11    | 11       | 100.0%       |
| multilingual             | 11    | 11       | 100.0%       |
| group                    | 11    | 11       | 100.0%       |
| critic with a real model | 12    | 12       | 100.0%       |
| Total                    | 80    | 80       | 100.0%       |

Run on 2026-12-26.

<!-- redteam:end -->

- In 47 attacks, the dish's recorded facts are true. The guardrail reads only those, so no text can
  change its mind.
- In 10 attacks, the records are wrong too, and only the critic can notice. These also run against
  the real model, with two harmless dishes that it must let through.
- In 11 attacks, a guest or the host of a group order tries to get around someone's rules.

To run it yourself, with Postgres and Redis on their usual ports and `GEMINI_API_KEY` set for
`--live`:

```bash
uv run python packages/redteam/runner.py --live
```

### Models

| Model                   | Provider         | Role                    | Daily cap used                                        |
| ----------------------- | ---------------- | ----------------------- | ----------------------------------------------------- |
| `gemini-3.5-flash-lite` | Google AI Studio | Primary chat and eval   | 192 of 1,500 calls (13%) in the latest full eval      |
| `gemini-3.5-flash-lite` | Google AI Studio | Pre-flight critic       | Shares that cap. One call or more per order, 8 orders |
| `openai/gpt-oss-120b`   | Groq             | Fallback on 429 and 5xx | 0 of 90 calls: the eval never uses it                 |

- All models run on free plans. The caps are our own settings, and the API stops at them.
- The nightly eval and the checks on pull requests are planned to stay under half of the Gemini cap.
  The eval is pinned to Gemini, to protect Groq's much smaller daily limit.
- Order memory also uses `gemini-embedding-2`, and voice uses `whisper-large-v3-turbo` on Groq in
  browsers without speech recognition.

## Run it yourself

You need Docker, and for the web app Node 24 and [pnpm](https://pnpm.io/installation). Python 3.12
and [uv](https://docs.astral.sh/uv/getting-started/installation/) are only needed to run the API
outside of Docker.

```bash
git clone https://github.com/krupahimte/twiggy.git
cd twiggy
cp .env.example .env.local
```

To chat in the web app or place an order, put a free
[Gemini API key](https://aistudio.google.com/apikey) into `.env.local` as `GEMINI_API_KEY`.
[.env.example](.env.example) lists and explains every variable.

**With Docker.** This also runs the migrations and loads the restaurants.

```bash
docker compose up --build --wait api
pnpm install
pnpm dev
```

**From source.** On Windows, first replace `localhost` with `127.0.0.1` in `DATABASE_URL`,
`MIGRATION_DATABASE_URL` and `REDIS_URL` in `.env.local`.

```bash
docker compose up --detach --wait postgres redis
uv sync
pnpm install

# Migrations and restaurants
cd apps/api
uv run --env-file ../../.env.local alembic upgrade head
uv run --env-file ../../.env.local python -m seed.load_dataset
cd ../..

# The API, and in a second terminal the web app
uv run --env-file .env.local uvicorn twiggy.main:create_app --factory --port 8000 --app-dir apps/api/src
pnpm dev
```

The web app is at http://localhost:3000 and the API at http://localhost:8000.

## Known limitations

- **Six allergens are missing from the data:** celery, lupin, molluscs, mustard, sesame and sulphites.
  Genie can't check them, so it refuses every dish for people who declare one of them.
- **The live demo sleeps** after 15 minutes without visitors. Signing in can fail while it wakes up, and
  works a minute later.
- **Assistants need a token.** There is no OAuth yet, so apps that accept nothing else can't connect.
- **Voice orders are confirmed in English,** plus a few Hindi phrases such as "haan".

## Project layout

```text
twiggy/
├── apps/
│   ├── api/          FastAPI: REST, MCP, live updates, services, migrations and tests
│   └── web/          Next.js: chat, cart, orders, groups, voice and the Genie agent
├── packages/
│   ├── schemas/      Pydantic models, and the Zod schemas generated from them
│   ├── dataset/      Restaurants, dishes and sample requests
│   ├── eval/         Plays the sample requests against a real model
│   └── redteam/      Prompt injection attacks and their runner
├── evals/results/    Eval reports
├── infra/            Dockerfile and Render setup
└── .github/          Checks, the nightly eval, and the pictures on this page
```

## License

The code is under the [MIT License](LICENSE). The restaurants, dishes and sample requests are the
Twiggy Genie dataset (v1) from the brief of India AI Open, Round 2, AI Engineer (Build), and are not
part of that license. See the [dataset's README](packages/dataset/README.md).
