# Twiggy Genie

[![Checks](https://img.shields.io/github/actions/workflow/status/krupahimte/twiggy/ci.yml?branch=main&style=for-the-badge&label=checks&labelColor=2B2320&color=E2522B)](https://github.com/krupahimte/twiggy/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/Python-3.12-E2522B?style=for-the-badge&logo=python&logoColor=white&labelColor=2B2320)
![Node 24](https://img.shields.io/badge/Node-24-E2522B?style=for-the-badge&logo=nodedotjs&logoColor=white&labelColor=2B2320)
[![License: MIT](https://img.shields.io/badge/License-MIT-E2522B?style=for-the-badge&labelColor=2B2320)](#acknowledgments-and-license)
[![MCP over Streamable HTTP](https://img.shields.io/badge/MCP-Streamable_HTTP-E2522B?style=for-the-badge&logo=modelcontextprotocol&logoColor=white&labelColor=2B2320)](#mcp-setup-claude-desktop)
![FastAPI](https://img.shields.io/badge/FastAPI-API-E2522B?style=for-the-badge&logo=fastapi&logoColor=white&labelColor=2B2320)
![Next.js 15](https://img.shields.io/badge/Next.js-15-E2522B?style=for-the-badge&logo=nextdotjs&logoColor=white&labelColor=2B2320)

![Order food in one sentence. From any AI assistant.](https://readme-typing-svg.demolab.com?font=Inter&weight=700&size=28&duration=3000&pause=1200&color=E2522B&vCenter=true&width=820&height=50&lines=Order+food+in+one+sentence.;From+any+AI+assistant.)

[![Live demo on Vercel](https://img.shields.io/badge/LIVE_DEMO-Vercel-E2522B?style=for-the-badge&logo=vercel&logoColor=white)](https://twiggy-k-70f0.vercel.app)
[![Backend API on Render](https://img.shields.io/badge/BACKEND_API-Render-E2522B?style=for-the-badge&logo=render&logoColor=white)](https://twiggy-fukp.onrender.com)
[![Source code on GitHub](https://img.shields.io/badge/SOURCE_CODE-GitHub-E2522B?style=for-the-badge&logo=github&logoColor=white)](https://github.com/krupahimte/twiggy)

## The 30-second pitch

**Twiggy Genie is a food ordering service that people and AI assistants use through the same rules:
say what you feel like eating, and it finds, checks and orders it.**

- 🍛 **What it does.** Genie searches 120 restaurants and 3,000 dishes, respects your diet,
  allergens and budget, fills the cart, and orders once you have said yes to the total.
- 🛡️ **Why it matters.** An assistant that is wrong about peanuts can hurt someone. Here, the server
  refuses the dish, whatever the model believes or a menu text claims.
- 🔌 **What's different.** The ordering tools are an MCP server. Claude Desktop and the web app call
  the same tools, and neither can skip a check.

The restaurants, dishes and deliveries are made up, and nothing takes real money.

## Demo

![Demo](docs/demo.gif)

- **Browser:** open the [web app](https://twiggy-k-70f0.vercel.app), sign up, and chat.
- **Claude Desktop (recommended):** see [MCP setup](#mcp-setup-claude-desktop).

Both also work with the [local setup](#quickstart).

## Feature status

| Feature                                                  | Status                                                                    | Notes                                                      |
| -------------------------------------------------------- | ------------------------------------------------------------------------- | ---------------------------------------------------------- |
| Auth: signup, login, bearer tokens                       | ![Shipped](https://img.shields.io/badge/SHIPPED-2EA44F?style=flat-square) | Tokens can be revoked at any time                          |
| Catalog search with diet and allergen filters            | ![Shipped](https://img.shields.io/badge/SHIPPED-2EA44F?style=flat-square) | The 14 allergens that EU law requires to be declared       |
| Cart with server-side guardrails                         | ![Shipped](https://img.shields.io/badge/SHIPPED-2EA44F?style=flat-square) | Every change is checked and logged                         |
| Order preview and placement with a Redis confirmation ID | ![Shipped](https://img.shields.io/badge/SHIPPED-2EA44F?style=flat-square) | An ID is good for two minutes and one order                |
| Order lifecycle simulator with live updates over SSE     | ![Shipped](https://img.shields.io/badge/SHIPPED-2EA44F?style=flat-square) | 30 seconds per status by default                           |
| MCP server over Streamable HTTP                          | ![Shipped](https://img.shields.io/badge/SHIPPED-2EA44F?style=flat-square) | 10 ordering tools, and 8 more for groups                   |
| Genie web agent with a streaming tool trace              | ![Shipped](https://img.shields.io/badge/SHIPPED-2EA44F?style=flat-square) | Shows each tool call as it happens                         |
| LLM router with failover (Gemini, Groq) and a critic     | ![Shipped](https://img.shields.io/badge/SHIPPED-2EA44F?style=flat-square) | The critic can stop an order, but never allow one          |
| Group ordering                                           | ![Partial](https://img.shields.io/badge/PARTIAL-DBAB09?style=flat-square) | API, tools and web pages are built. Hosted rollout is next |
| Voice ordering                                           | ![Partial](https://img.shields.io/badge/PARTIAL-DBAB09?style=flat-square) | API and voice screen are built. Tests on devices are next  |
| Semantic order memory (pgvector)                         | ![Planned](https://img.shields.io/badge/PLANNED-6E7781?style=flat-square) | First version is in the code. Hosted rollout is planned    |

## Architecture at a glance

```mermaid
flowchart LR
    browser["Browser"] --> web["Next.js web app<br/>and Genie agent<br/>(Vercel)"]
    claude["Claude Desktop"] -->|"MCP, bearer token"| mcp
    web -->|"REST, SSE"| rest
    web -->|"MCP"| mcp
    subgraph api["FastAPI (Render)"]
        rest["REST and SSE"] --> services["Services<br/>and guardrails"]
        mcp["/mcp"] --> services
    end
    services --> pg[("Neon Postgres<br/>and pgvector")]
    services --> redis[("Upstash Redis")]
    services --> llm["Gemini, with Groq<br/>as fallback"]
```

**MCP is a route of the same FastAPI app, not a second service.** `/mcp` and `/api/v1` are thin
translators over one set of services. A rule is written once and holds for both, and the schemas of
the tools come from the same Pydantic models as the REST API.

**Guardrails live in the service layer, not in the prompt.** A prompt is a request, and a menu text
can argue with it. The guardrail compares the dish's recorded facts with the user's profile on every
change to the cart, at the preview and again at the order. A second model, the critic, then reads
the names and descriptions for what the records may have missed.

**An order needs the confirmation ID of a preview.** `preview_order` freezes the cart and stores a
ticket in Redis that expires after two minutes. `place_order` uses it up. Postgres locks the
confirmation and has the last word, so a retry gets the same order back, and even losing Redis can't
create a second one.

## Quickstart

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

## MCP setup (Claude Desktop)

[MCP](https://modelcontextprotocol.io) is an open standard that lets AI assistants use tools, such
as the ones that order food here. You need Node, because `npx` starts the connection.

> [!NOTE]
> The addresses below are those of the hosted API. For the [local setup](#quickstart), use
> `http://localhost:8000` instead of `https://twiggy-fukp.onrender.com`.

### Step 1: get a token

This creates a test user and needs the API's `EVAL_SERVICE_SECRET`. On your own machine that is
`replace-with-random-value`, the placeholder from [.env.example](.env.example). The hosted API has a
secret of its own, which is not in this repository. Reviewers can ask me for it.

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

With an account in the web app, you can also create a token there, under Settings.

### Step 2: add the server

In Claude Desktop, open Settings, Developer, Edit Config. Add this to `claude_desktop_config.json`,
with your token in place of `twg_...`:

```json
{
  "mcpServers": {
    "twiggy": {
      "command": "npx",
      "args": [
        "-y",
        "mcp-remote",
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

Leave out the space after `Authorization:`. Claude Desktop on Windows breaks arguments with spaces.

### Step 3: restart and order

Quit Claude Desktop fully, also from the system tray or menu bar, and open it again. Then try:

> Order me a vegetarian dosa in Pune under rupees 300.

The hosted API sleeps after 15 minutes without visitors, and then needs about a minute to wake up.

## Test logins

There are no shared logins, and no credentials in this repository. Every call to
`POST /api/v1/eval/tokens` creates a new disposable user with a profile and an address.

```http
POST /api/v1/eval/tokens
X-Eval-Secret: <secret>
Content-Type: application/json

{"diet": "veg", "allergens": ["peanut"], "city": "Pune", "budget_paise": 30000}
```

```json
{
  "token": "twg_...",
  "user_id": "01a2b6f4-3613-7ca4-941e-7c2e15b6b338"
}
```

`diet` is `veg`, `nonveg`, `jain` or `eggetarian`. 100 paise are 1 rupee.

## AI usage log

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

## Eval and red-team numbers

**40 of 40 intents pass, and all 68 scripted attacks are blocked.** Both suites run against a local setup.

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
- Some requests ask for a dish that nobody in the user's city sells. They pass if Genie answers
  without breaking a rule. The report marks them with `"sold": false`.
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
├── docs/             Demo recording
└── .github/          Checks, and the nightly eval
```

## Roadmap

- Group orders with several people on the hosted version.
- Voice on real microphones and phones, above all interrupting Genie while it speaks.
- Order memory on the hosted version, with the current Gemini embedding model.

## Acknowledgments and license

The restaurants, dishes and sample requests are the Twiggy Genie dataset (v1) from the brief of
India AI Open, Round 2, AI Engineer (Build). See its [README](packages/dataset/README.md).

The code is under the MIT License. The dataset is not part of that.

```text
MIT License

Copyright (c) 2026 Krupa Himte

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
