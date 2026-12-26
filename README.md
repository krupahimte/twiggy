# Twiggy

Twiggy is a food ordering app with an assistant called Genie. Tell Genie what you feel like eating.
It searches the restaurants, respects your diet, allergens and budget, fills the cart, and places
the order once you have said yes to the total.

The restaurants and dishes are made up, and so are the deliveries. Nothing here takes real money.

## Run it

You need Docker, Node 24 and pnpm. Genie also needs a
[Gemini API key](https://aistudio.google.com/apikey). Put it in a file called `.env.local`:

```
GEMINI_API_KEY=your-key
```

Then start the API with its database, and the web app:

```
docker compose up --build --wait api
pnpm install
pnpm dev
```

Open http://localhost:3000.

## Evals

The eval plays the 40 requests in `packages/dataset/intents.json` against a real model. Each one
gets a new user and goes through the same agent code, API and rules as in the web app. A fixed
script answers for the user: it picks the first dish, and says yes to the total.

No model judges the result. Every dish that Genie shows, adds or orders is compared with the
dataset, and every order must follow a yes to its total.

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

- Latency covers the whole conversation, from one to several messages. It leaves out the time spent
  waiting for the free plan's rate limit.
- Cost is Google's list price for Genie's own calls. The review of each order by a second model call
  is not included. On the free plan, nothing is charged.
- Some requests ask for a dish that nobody in the user's city sells. They pass if Genie answers
  without breaking a rule. The report marks them with `"sold": false`.

To run it yourself, stop anything on ports 5432, 6379 and 8000 first. A full run takes about
25 minutes, because the free plan allows only a few calls per minute.

```
pnpm eval:up
pnpm eval
pnpm eval:down
```

`pnpm eval --only 1,8` plays only these requests, and `pnpm eval --fastest 10` those that were
fastest in the newest full run. The full report, with every conversation, goes to `evals/results/`.
The command fails if fewer than 80% of the requests pass (change this with `--min-success`), or if
any rule was broken.
