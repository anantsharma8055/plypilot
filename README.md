# PlyPilot

- **Workflow:** At an Indian plywood and hardware dealer, the owner or a counter clerk reads each customer's WhatsApp text, voice note, handwritten chit or PDF order. They work out which products the customer means, turn a carpenter's cut list into a sheet count by hand, look up that customer's rates, stock and dues, and type the quote into their billing software.
- **Input:** WhatsApp texts in Hindi and Hinglish, Hindi voice notes, photos of handwritten cut lists, and PDF purchase orders.
- **Action:** PlyPilot matches every line to a catalogue SKU and works out how many sheets a cut list needs, with a cutting plan, edge banding and hardware. It then prices the order at the customer's own rates, applies the stock and credit rules, and writes a reply in the customer's language. The output is a quote ready for approval, a clarifying question, or a hold with a stated reason, plus structured JSON.
- **Proof:** Every line shows its match evidence and confidence. Every sheet count comes with a cutting diagram and the area lower bound. Every amount shows the calculation behind it. A guard checks every outgoing message, and no message that commits money is sent until a person approves it. The eval harness counts lines matched to the wrong product, with and without abstention.

> Superlinked has permission to republish this project as an example.

## What it does that a generic order desk doesn't

Carpenters often order **panels, not sheets**:

```
18mm BWP Kalptru
shutter 720x450 - 6 nos
side 720x560 - 4 nos
drawer front 860x180 - 3 nos
patti white, soft close kabza
```

PlyPilot turns this into a bill of materials. It fits the panels onto 8×4 sheets with guillotine packing, allowing for saw kerf and edge trim. It works out edge banding from the banded edges plus 10% wastage, hinges from each shutter's height, and channels and handles from the drawer and shutter counts. It shows the cutting plan for every sheet next to the quote. Arithmetic is plain Python. The model only interprets the text.

**Closest existing products:** plywood ERPs and billing apps such as Rebota, Tillo and Innoventry cover inventory, sheet and square-foot billing, and GST. WhatsApp order-capture tools such as Ordersnap extract orders. As far as we know, none of them reads a handwritten cut list and turns it into a checked sheet count and quote. *(Verify this against current versions before you claim it.)*

## How it decides

```
input ─► read (SIE: OCR / Whisper / docling) ─► interpret (Gemini or Claude, else offline rule parser)
      ─► cut list → packer → BOM
      ─► match each line (SIE embeddings + reranker over aliases; attribute filters)
            matched │ ambiguous → ask │ not found → say so
      ─► customer rates, stock (+ substitutes), credit rules
      ─► reply in customer's language ─► guard (amounts, script, SIE classifier)
      ─► dealer approves anything that commits money
```

- **It asks before guessing.** A line counts as matched only when exactly one SKU survives the attribute filters. Otherwise the agent asks the customer (for example, "18mm commercial" could be any of 3 brands) or says the item is not stocked (for example, "Century").
- **It uses customer history.** If a customer always buys Kalpataru marine, a message that leaves out the brand gets that brand, and the line says it was assumed.
- **It learns from corrections.** When the dealer picks the right SKU for an unclear line, the choice is stored per customer and material. The next order with the same wording matches directly.
- **It applies business rules.** No new credit is given if any bill is over 30 days overdue, or if the order would take the customer past their credit limit. Lines short on stock are partly filled and a substitute of the same grade is offered.
- **It guards every reply.** Every amount in a message must match a computed number, and the reply must be in the customer's script. An SIE classifier screens for rude wording, unapproved price promises and requests for bank details. Quotes wait for approval. Clarifying questions that commit no money may go out directly.

## SIE usage

Every specialist model runs on the Superlinked Inference Engine through the `sie-sdk` client in
[`app/sie.py`](app/sie.py), using `encode`, `score`, `extract` and `generate`. Gemini (or Claude) only turns
the text that SIE read into a structured order; finding, scoring, reading and checking are SIE's job.

| Step in the order flow | SIE call · model | Called from |
|---|---|---|
| Read a photo of a handwritten chit | `extract` · `zai-org/GLM-OCR` | `sie.ocr_image` ← `pipeline.read_input` |
| Transcribe a Hindi voice note (converted to 16 kHz WAV first) | `extract` · `openai/whisper-large-v3-turbo` | `sie.transcribe` ← `pipeline.read_input` |
| Parse a PDF purchase order into Markdown tables | `extract` · `docling` | `sie.pdf_to_text` ← `pipeline.read_input` |
| Pull thicknesses, sizes and quantities out as evidence | `extract` · `urchade/gliner_multi-v2.1` | `sie.entities` ← `pipeline.process` |
| Find the brand, grade, hardware item or learned alias (multilingual: "कलपतरू" finds Kalpataru) | `encode` · `BAAI/bge-m3` | `sie.embed` ← `matcher.match_ply`, `matcher.match_hardware` |
| Score candidates for the confidence and the "not found" margin | `score` · `Qwen/Qwen3-Reranker-0.6B` | `sie.rerank` ← `matcher` |
| Translate a Hindi/Hinglish reply to English before checking it | `generate` · `google/madlad400-3b-mt` | `sie.to_english` ← `replies.guard` |
| Safety-check every outgoing reply (asks for OTP/bank details, promises, etc.) | `extract` · `knowledgator/gliclass-instruct-large-v1.0` | `sie.classify` ← `replies.guard` |

**Seeing it work:** every SIE call is written to the order's trace with model, mode and latency. The order
screen's **Models used** card lists them, and the sidebar shows "Powered by SIE" when the live engine is in use.
A typical photo order makes about 17 SIE calls across 7 models.

**Why translate before guarding:** on live SIE, the classifier scored a harmless Hindi hold message ("our accounts team will call you about the pending balance") at 0.99 as "asks for bank details". After translation it scores 0.00, and a real OTP request still scores 0.98.

With no `SIE_API_KEY` set, the app runs **offline**, using deterministic stand-ins: a trigram embedder, a word-overlap reranker, and the `.txt` transcript stored next to each demo file instead of OCR or ASR. The UI badge and every trace entry say which mode ran.

## Run it

```bash
uv sync
uv run python demo/make_cases.py      # builds the 5 demo inputs (macOS: uses `say` for the Hindi voice note)
uv run uvicorn app.main:app --port 8765
# open http://localhost:8765 and try a sample on Home
```

### The dealer dashboard

A desktop web app for the shop owner. PlyPilot does the reading in the background; the screens are ordinary forms and tables.

| Screen | What the dealer does there |
|---|---|
| **Home** | Shares an order: WhatsApp text, voice note, image or PDF (browse or drop). Sees recent orders and stock alerts. |
| **Order review** | Original message beside what PlyPilot read. Each line shows its catalogue match and a confidence bar; when PlyPilot isn't sure it shows the alternatives instead of guessing. Thickness, quantity, product, customer and cut-list sizes are editable, and every edit re-runs the same rules (re-pack sheets, recount hinges, re-price, re-check stock and credit). Right side: quote with GST, stock, credit meter and message-safety checks. **Approve Quote** opens a confirmation and is disabled while a rule holds the order; **Request Clarification** opens an editable message in the customer's language; **Save Draft**. |
| **Orders** | Search by order number or customer; filter Pending / Draft / Approved / On hold. |
| **Catalogue** | Search and filter Plywood / Laminates / Hardware / Others; add or edit products, including the words customers use for them ("kabza"). |
| **Inventory** | In godown, reserved by approved quotes, available; low-stock flags; update stock per product. |
| **Settings** | Business details, GST, customer discounts, credit rules and limits, reply language, team and who can approve. |

Approved quotes reserve stock, so the next quote sees only free stock. Picking a product for an unclear line teaches PlyPilot that customer's wording for next time.

Optional environment variables:

Put keys in `.env` (copy `.env.example`; it is git-ignored):

```
SIE_API_KEY=sk-sie-...     # SIE Serverless (US-region key)
GEMINI_API_KEY=...         # Gemini reads the messages (GEMINI_MODEL, default gemini-3.5-flash; Flash-Lite when out of quota)
ANTHROPIC_API_KEY=...      # used instead if no Gemini key; with neither, the rule parser runs
```

If the LLM call fails, PlyPilot falls back to the rule parser and records the error in the order's trace.

### Use a real shop's database (optional)

PlyPilot grew out of a billing app built for a family plywood shop (Express + Supabase Postgres). Put the same connection string in `.env` as `DATABASE_URL` and PlyPilot connects to that database:

- **Products and stock come from the shop's existing `products` table**: name, brand, thickness, size, area (₹/sq ft) or unit pricing, purchase price, quantity. Area-priced plywood becomes brand × grade × thickness × size, so "18mm commercial" can be matched; laminates, boards and hardware are grouped separately. Stock is re-read before each quote, so a sale billed at the counter shows up at once.
- **PlyPilot's own data goes into separate tables** it creates: `plypilot_orders` (each order record as JSONB), `plypilot_aliases` (wordings learned from the dealer's picks), `plypilot_kv` (settings, customers) and `plypilot_product_meta` (customer words like "kabza", low-stock level, unit). It never changes the structure of the billing app's tables.
- **Dashboard edits are shared**: adding a product, changing a price or updating stock writes to the `products` table, so the billing app sees it too. Approving a quote only reserves stock; the billing app still deducts it when the bill is made.
- **No database, no problem**: without `DATABASE_URL`, or if it can't be reached (free Supabase projects pause after a week idle), PlyPilot runs on local JSON files and the demo catalogue. The sidebar says which: "Live shop data", "Database offline · local files" or "Demo data". The five demo cases are written for the demo catalogue; set `PLYPILOT_DATA=demo` to run them even when a database is configured.

Use Supabase's session pooler or direct connection string; the transaction pooler (port 6543) also works.

Tests and eval:

```bash
uv run pytest -q
uv run python eval/run_eval.py
uv run python eval/run_eval.py --no-abstain   # baseline that always takes the top candidate
uv run python demo/reset.py                    # clear local orders, learned aliases and dashboard edits (never touches a database)
```

## Sign-in and roles

Everyone signs in with their own username and password; nothing in the app or its API works without it.
On a fresh install the first screen creates the **owner** login (there is no default password). The owner then
adds the team in **Settings › Team**.

| | Owner | Staff |
|---|---|---|
| Read orders, edit lines, ask customers questions, save drafts | yes | yes |
| Adjust stock | yes | yes |
| Approve and send a quote | yes | only if the owner allows it |
| Prices and products, customers' credit and discounts, settings, team | yes | no |

* Approvals and edits are recorded under the signed-in person's name; nobody can approve as someone else.
* Passwords are stored as salted scrypt hashes. Sessions are signed HttpOnly cookies that last 14 days.
  Resetting a password or turning a member off signs them out everywhere.
* Five wrong passwords in five minutes locks that sign-in for a while. Changes to data also need a custom
  request header, so another website can't act through a signed-in browser.
* A member who forgets their password asks the owner to reset it. If the only owner forgets theirs, delete the
  `users` row in `plypilot_kv` (or `app/data/users.json`) and the setup screen comes back.

**Public deployments:** do the owner setup straight after deploying (or locally, against the same database)
so nobody else gets to the setup screen first.

## Deploy on Vercel

Import the repo in Vercel; it finds the FastAPI app in `app/main.py` and installs from `pyproject.toml`/`uv.lock`.
`vercel.json` gives the function up to 300 s, since reading a real order with the models takes about 70 s.
Add these under Project > Settings > Environment Variables, then redeploy: `DATABASE_URL`, `SIE_API_KEY`,
`GEMINI_API_KEY` and, optionally, `ANTHROPIC_API_KEY`.

**`DATABASE_URL` is required on Vercel.** Vercel runs many short-lived copies of the app, each with its own
`/tmp`, so logins and orders kept in files would exist on one copy only. Without it the hosted app shows
"No shop database" instead of running. Use Supabase's **Transaction pooler** string (Connect > Transaction pooler,
port 6543): serverless functions open many connections, and the direct or session connection runs out of them.
Run the app locally with demo data if you don't have a database.

## The five demo cases

| # | Input | Language | Shows | Result |
|---|---|---|---|---|
| 1 | Photo of a handwritten cut list | Hinglish | messy brand "Kalptru", cut list → 3 sheets (equal to the lower bound) + BOM | quote ready for approval |
| 2 | Voice note | Hindi | brand in Devanagari transliterated and matched, generic "kabza" resolved by "soft close" | quote ready for approval |
| 3 | PDF purchase order | English | one line short on stock → partial fill + substitute | partial |
| 4 | WhatsApp text | Hinglish | "18mm commercial" fits 3 brands → asks instead of guessing | clarification |
| 5 | WhatsApp text | Hindi | bill 47 days overdue → held by the credit rule, reply in Hindi | hold |

## Measured results (read the caveat)

Results on `eval/orders.jsonl`: 24 synthetic orders.

| | Live: SIE + Gemini 3.1 Flash-Lite, abstention on | Live, baseline: always take top candidate | Offline: rule parser, abstention on |
|---|---|---|---|
| decision accuracy | 23/24 | 20/24 | 24/24 |
| correct abstentions | 6/6 | 1/6 | 6/6 |
| **lines matched to the wrong product** | **0** | **6** | **0** |
| median time per order | 4.0 s | 3.8 s | <1 ms |

The one live miss (e12) failed safely: Gemini dropped the brand, so the agent asked instead of guessing.

**Caveat:** the parser was tuned on these same 24 orders, so they are a development set and the high scores mean little on their own. The useful number is the gap between abstention on and off. Before submitting, add **30–50 real, anonymised dealer orders as a held-out set**, run it in SIE mode with Claude, and report those numbers, failures included.

## Known limits

- Every SIE call has been run against SIE Serverless. Hindi handwriting OCR on **real** chits is still untested: the demo chit is printed in a handwriting font. Try 10 real chits first.
- The demo voice note is macOS text-to-speech. Whisper mishears it ("बारह एमएम" became "बादय एमेम"), so live case 2 may ask which thickness instead of quoting. That is the intended behaviour for unclear audio; a real recording will transcribe better.
- Gemini's free tier allows only a few requests per day per model. PlyPilot switches to `gemini-3.1-flash-lite` when the main model's quota runs out, then to the rule parser. The order's trace records each switch. Enable billing before demo day.
- All catalogue, price, stock and customer data is synthetic and lives in `app/catalogue.py`. Replace it with a real dealer's export.
- The packer is a heuristic. It always reports the lower bound, so you can see how far it is from optimal, but it does not guarantee the minimum.

## Licence

MIT. See `LICENSE`.
