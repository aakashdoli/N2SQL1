# N2SQL — Ask Databases and PDFs in Plain English

![.NET 10](https://img.shields.io/badge/.NET-10%20LTS-512BD4)
![Angular 19](https://img.shields.io/badge/Angular-19-dd0031)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB)
![License: MIT](https://img.shields.io/badge/License-MIT-green)

N2SQL lets you ask plain-English questions about a database or uploaded PDF files and get a clear answer with proof. It writes safe **SQL** (Structured Query Language — the language used to read data from database tables), searches PDF pages, and tracks whether users mark each answer as right or wrong. It helps analysts, support teams, and developers check numbers and policy documents without writing SQL queries or reading long handbooks by hand.

> **Note:** The default pension database (`200` synthetic customers named `Customer 001` to `Customer 200`, amounts in SEK, no personal numbers) and the sample restaurant handbook (`data/company_handbook.pdf`) are completely made up. **This is a personal portfolio project with no link to any bank.**

---

## How it works, step by step

### 1. Start page with the pension data

Open the web app and the made-up pension database (`pension.db`, 5 tables) is already loaded and ready. Sample buttons give you quick questions to try, and the status badge shows that both backends are connected.

![Start page with pension data](docs/screenshots/01-start-page.png)

### 2. Ask a database question and inspect the SQL

Type a question in plain English, such as asking for the top five customers by approved claim payout by name. The app returns a clear written answer, the exact read-only SQL it ran, and the full result table.

![Database question, answer, SQL, and table](docs/screenshots/02-sql-answer.png)

### 3. Upload a PDF and get answers with page numbers

Upload a PDF file (here, the made-up restaurant handbook [`data/company_handbook.pdf`](data/company_handbook.pdf)) and ask a policy question. The app automatically switches to document search, answers from the matching text, and lists the exact file name and page number.

![PDF question with answer and page number](docs/screenshots/03-pdf-answer.png)

### 4. Rate an answer and pick a reason when it is wrong

Under every successful answer, you can click **Correct** or **Wrong**. Clicking **Wrong** opens a short list of reasons (`Wrong SQL`, `Wrong answer`, `Wrong PDF source`, `Incomplete`, `Other`) so you can review or cancel before saving.

![Correct and Wrong buttons with reason list open](docs/screenshots/04-feedback-reasons.png)

### 5. Review past questions and accuracy on the History page

The **History** page shows every question newest first, along with its route, status, generated SQL, local timestamp, and your rating. The summary cards at the top calculate total questions, successful vs. failed runs, percent marked correct, and median response time.

![History page with live accuracy summary](docs/screenshots/05-history-summary.png)

### 6. Check automated AI test scores in the Evaluation view

The optional Streamlit app (`app.py`) includes an **Evaluation** tab that displays saved benchmark runs. This screen shows the `2026-12-09` run on the 10-table restaurant database and 8-page handbook, comparing SQL accuracy and token savings with and without table search alongside PDF page-finding scores.

![Streamlit Evaluation tab showing 2026-12-09 benchmark results](docs/screenshots/06-streamlit-evaluation.png)

### 7. Use the app on a phone

The interface adapts cleanly to a 390 px mobile screen with no sideways page scrolling and works with a keyboard alone.

![Mobile 390 px phone view](docs/screenshots/07-phone-view.png)

---

## Features

- **Database answers with table search:** Uses **RAG** (Retrieval-Augmented Generation — searching for only the most relevant information first, then sending only that to the AI), called Schema RAG. Each table's structure and sample values are stored in a vector index, so only the top matching tables are sent to the AI for each question.
- **PDF answers with page numbers (Document RAG):** Extracts text page by page from uploaded PDFs, splits it into overlapping chunks, searches for the closest passages, and cites the exact file name and page number.
- **Questions that use both database and PDF (Hybrid mode):** Can run a SQL query on the database and look up matching PDF rules in the same turn, then combine both into one answer.
- **Automatic choice between database and PDF (Smart Router):** Decides on its own whether a question belongs to `SQL`, `Document`, or `Hybrid` (combining both), using AI classification with a rule-based fallback. Users can also pick a mode manually.
- **Read-only SQL safety (four layers):**
  1. Strips comments and blocks anything other than a single `SELECT` or `WITH` statement (no `INSERT`, `UPDATE`, `DELETE`, `DROP`, `PRAGMA`, or `ATTACH`).
  2. Opens SQLite databases in read-only URI mode (`?mode=ro`).
  3. Attaches a SQLite authorizer that permits only read operations at the database engine level.
  4. Validates uploaded file extensions, SQLite file headers, table names, and a 10 MB upload limit.
- **Privacy-safe history and feedback:** Saves question metadata (timestamp in UTC, question text, route, generated SQL, success or failure, response time, and user rating) in a local SQLite database. Never stores database answer rows, AI keys, or raw error stack traces. Failed questions are logged and blocked from receiving ratings (`HTTP 409`).
- **Custom file uploads:** Upload your own SQLite database (`.db`, `.sqlite`, `.sqlite3`), CSV spreadsheet (`.csv`), or PDF files (`.pdf`), and remove them at any time.
- **Clear connection status:** Checks the `.NET` **API** (Application Programming Interface — a web service that lets different programs talk to each other over HTTP) and the Python AI service separately and displays three clear states: `Connected`, `AI service offline`, or `.NET API offline`.
- **Two AI providers:** Uses Google Gemini (`gemini-2.5-flash` by default) via `google-genai`, and optionally supports Anthropic Claude on AWS Bedrock via `boto3`.
- **Optional extra interfaces:** Includes an optional Node.js webhook for Google Dialogflow ES/CX chat widgets and an optional Streamlit app with a visual Evaluation tab.

---

## How a question moves through the app

N2SQL splits its work across three main services so the browser never touches AI keys or the database directly:

```text
  Browser — Angular 19 (:4200)
       │  HTTP JSON (no AI keys in browser)
       ▼
  Gateway & History — .NET 10 Web API (:5050) ────► SQLite History DB (/data/history.db)
       │  Single typed HttpClient (60s timeout)       • Saves time, question, route, SQL, ms, feedback
       ▼                                              • Never saves answer rows, keys, or stack traces
  AI & Data Engine — Python FastAPI (:8001)
       │  Router + ChromaDB (Schema RAG & Document RAG)
       ├──────────────────────────────────────────► Google Gemini API (or optional AWS Bedrock)
       └──────────────────────────────────────────► Read-only SQLite DB (pension.db / uploads)
```

**What happens step by step when you ask a question:**

1. You type a question in Angular (`/chat`) and click **Send**. Angular sends `POST /api/chat` to the `.NET API`.
2. The `.NET API` checks that the question is between `1` and `2,000` characters, starts a timer, and forwards the request to the Python API (`POST /api/query`) using one typed `HttpClient` with a 60-second timeout.
3. The Python **Router** checks what data is loaded (SQLite tables, uploaded PDFs, or both) and picks `sql`, `document`, or `hybrid`.
4. **If `sql`:** Schema RAG searches ChromaDB for the top matching tables, asks Gemini (or optional AWS Bedrock) for a read-only SQL query, checks it through the safety validator, runs it against the read-only SQLite database, and asks the AI for a short plain-English explanation.
5. **If `document`:** Document RAG searches ChromaDB for the closest PDF chunks and asks the AI to answer using only those chunks, keeping exact file names and page numbers.
6. **If `hybrid`:** Python runs both steps and combines the database numbers with the PDF rules into one answer.
7. The `.NET API` receives the result, saves the metadata (never answer rows or keys) into its SQLite history database via Entity Framework Core, attaches the new `historyId`, and returns the response to Angular. Even if saving history fails, you still receive your answer.
8. Angular displays the answer, the SQL and result table (or PDF source drawer), and the **Correct / Wrong** buttons linked to that `historyId`.

---

## Technologies

| Technology | What it does | Main or Optional |
| --- | --- | --- |
| **Angular 19** (TypeScript, Standalone Components) | Web interface with `/chat`, `/history`, upload panel, rating buttons, and mobile layout | Main |
| **.NET 10 / ASP.NET Core Web API** (C#) | Backend gateway, input validation, upload limits, CORS, history, and feedback API | Main |
| **Entity Framework Core + SQLite** | Stores query history and feedback in `history.db` with schema migrations | Main |
| **Python 3.12 + FastAPI** | AI engine for routing, Schema RAG, Document RAG, read-only SQL execution, and benchmarks | Main |
| **ChromaDB** | Local vector database used for table search (Schema RAG) and PDF search (Document RAG) | Main |
| **Google Gemini (`google-genai`)** | Default AI model (`gemini-2.5-flash`) for routing, SQL generation, and explanations | Main |
| **`pypdf`** | Reads uploaded PDFs page by page so every citation keeps its true page number | Main |
| **Docker Compose + Nginx** | Runs Angular (served by Nginx), `.NET`, and Python together in one command as non-root users | Main |
| **GitHub Actions** | Runs all automated tests, Angular bundle build, and Docker smoke tests on every PR and push | Main |
| **AWS Bedrock (`boto3`)** | Alternative AI provider for Anthropic Claude models and Titan v2 embeddings | Optional |
| **Node.js (Express) + Dialogflow ES/CX** | Webhook service (`dialogflow-webhook/`) connecting a Google Dialogflow chat bot to Python | Optional |
| **Streamlit (`app.py`)** | Earlier all-in-one Python UI with Chat, Documents, and the visual Evaluation tab | Optional |

---

## .NET API addresses

Angular calls only the `.NET API` (default `http://localhost:5050`):

| Method | Path | What it does |
| --- | --- | --- |
| `GET` | `/healthz` | Checks that the `.NET API` itself is running (does not call Python) |
| `GET` | `/api/status` | Gets active database name, tables, and indexed PDFs from the Python API |
| `POST` | `/api/chat` | Validates the question (`1`–`2,000` chars), calls Python, saves history, and returns the answer with `historyId` |
| `GET` | `/api/history` | Returns saved questions newest first, paginated (`page`, `pageSize` max `50`), with UTC timestamps |
| `POST` | `/api/history/{id}/feedback` | Saves `correct` or `wrong` (plus optional reason for `wrong`); returns `404` if missing and `409` on failed questions |
| `GET` | `/api/history/summary` | Returns total, successful, failed, rated count, percent correct (or `"not measured yet"`), and median response time |
| `POST` | `/api/documents/upload` | Uploads a `.pdf` file (max `10 MB`) and sends it to Python for indexing |
| `DELETE` | `/api/documents/{sourceName}` | Removes one indexed PDF from Python |
| `POST` | `/api/database/upload` | Uploads a `.csv`, `.db`, `.sqlite`, or `.sqlite3` file (max `10 MB`) to Python |
| `DELETE` | `/api/database` | Unloads the active database in Python |

---

## Start in 3 steps

Requires Docker Desktop (or Docker Engine with Compose) and an optional [Google Gemini API key](https://aistudio.google.com/apikey).

1. **Clone the repository:**
   ```bash
   git clone https://github.com/aakashdoli/N2SQL1.git
   cd N2SQL1
   ```
2. **Add your Gemini API key (optional — the app still starts without one):**
   ```bash
   cp .env.example .env
   # Put GOOGLE_API_KEY=your-key inside .env (never commit .env)
   ```
3. **Start Angular, `.NET`, and Python together:**
   ```bash
   docker compose up --build
   ```

Open **http://localhost:4200**. Only the Python container receives `GOOGLE_API_KEY`; no key is baked into any Docker image. Without a key, all three services still boot with `pension.db` loaded and show a clear message when you ask a question. Query history is kept in the `history-data` Docker volume across restarts.

> **Optional modes:**
> - Switch to the 10-table restaurant demo by setting `N2SQL_DEMO=restaurant` (with `N2SQL_LOAD_DEMO=true`).
> - Run the optional Streamlit app locally with `streamlit run app.py`.
> - See [`dialogflow/SETUP_GUIDE.md`](dialogflow/SETUP_GUIDE.md) to run the optional Node.js Dialogflow webhook (`dialogflow-webhook/`).

---

## Folder guide

| Path | What lives here |
| --- | --- |
| [`frontend-angular/`](frontend-angular/) | Angular 19 app (`chat`, `upload`, `history` components, services, Karma tests, `Dockerfile`) |
| [`backend-dotnet/`](backend-dotnet/) | `.NET 10` Web API (`N2Sql.Api`), EF Core SQLite migrations, xUnit tests (`N2Sql.Api.Tests`), `Dockerfile` |
| [`api/`](api/) | Python FastAPI HTTP layer (`api/main.py`) wrapping the RAG and SQL modules |
| [`src/`](src/) | Core Python engine: Schema RAG, Document RAG, Router, read-only SQLite safety, Gemini & Bedrock clients, Evaluation runner, and data seeders (`seed_pension.py`, `seed_enterprise.py`, `seed_docs.py`) |
| [`eval/`](eval/) | Benchmark questions (`benchmark_pension.json`, `benchmark_30.json`) and saved raw Gemini results (`pension_baseline.json`, `pension_run2.json`, `latest_results.json`) |
| [`docs/`](docs/) | Evaluation write-up ([`pension-evaluation.md`](docs/pension-evaluation.md)) and real app screenshots |
| [`data/`](data/) | Made-up sample files (`company_handbook.pdf`, `mcdonalds.csv`) |
| [`tests/`](tests/) | Offline Python pytest suite (`113` tests) |
| [`dialogflow-webhook/`](dialogflow-webhook/) | Optional Node.js Express webhook and tests for Google Dialogflow ES/CX |
| [`dialogflow/`](dialogflow/) | Optional Dialogflow agent blueprint, setup guide, and Cloud Run deploy script |
| [`app.py`](app.py) | Optional Streamlit UI (Chat, Documents, and Evaluation tabs) |
| [`Dockerfile`](Dockerfile) & [`docker-compose.yml`](docker-compose.yml) | Non-root Python API image and full 3-service Compose stack |

---

## Results

With table search, 29 of 30 answers matched across two runs of 15 questions. The one difference was a question with two possible meanings.

All numbers below come directly from the raw saved JSON files using `gemini-2.5-flash`. Full failure breakdown and methodology: [`docs/pension-evaluation.md`](docs/pension-evaluation.md).

### 15-Question Pension SQL Benchmark ([`eval/benchmark_pension.json`](eval/benchmark_pension.json))

Service errors (temporary Gemini HTTP `503` overload) are counted separately from wrong or different SQL:

| Run | Mode | Answered | Matched Reference | Wrong / Different SQL | Service Errors | Avg Schema Tokens |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Run 1 ([`pension_baseline.json`](eval/pension_baseline.json)) | With Schema RAG (`top_k=3`) | 15 / 15 | 15 / 15 (100.0%) | 0 | 0 | 472 (**34.9% fewer**) |
| Run 1 ([`pension_baseline.json`](eval/pension_baseline.json)) | Without Schema RAG (all 5 tables) | 14 / 15 | 13 / 14 answered | 1 (`P15`) | 1 (`P13`, `503`) | 724 |
| Run 2 ([`pension_run2.json`](eval/pension_run2.json)) | With Schema RAG (`top_k=3`) | 15 / 15 | 14 / 15 (93.3%) | 1 (`P15`) | 0 | 472 (**34.9% fewer**) |
| Run 2 ([`pension_run2.json`](eval/pension_run2.json)) | Without Schema RAG (all 5 tables) | 15 / 15 | 15 / 15 (100.0%) | 0 | 0 | 724 |

### 30-Question Restaurant + PDF Benchmark ([`eval/latest_results.json`](eval/latest_results.json), `2026-12-09`)

| Area | Dataset | Result |
| --- | --- | --- |
| **SQL with Schema RAG (`top_k=3`)** | 15 questions, 10-table restaurant DB | 15 / 15 (100.0%) matched, 100.0% Table Recall@3, **68.4% fewer schema tokens** |
| **SQL without Schema RAG** | 15 questions, 10-table restaurant DB | 15 / 15 (100.0%) matched |
| **PDF Document RAG** | 15 questions, 8-page handbook | 100.0% Page Hit@1 (MRR `1.000`), 11 / 15 (73.3%) strict keyword match |
| **Smart Router** | All 30 questions | 30 / 30 (100.0%) correct route |

**Safe conclusion:** Table search (Schema RAG) reliably cut schema prompt tokens (`34.9%` fewer on 5 tables and `68.4%` fewer on 10 tables). These small runs do **not** prove that Schema RAG increases SQL accuracy.

---

## Limits

- **Small test sets:** 15 pension SQL questions and 30 restaurant/PDF questions are too small to measure tiny accuracy differences (one question shifts a 15-question score by `6.7` points).
- **Clean made-up schemas:** Synthetic tables have clean names and guaranteed foreign keys, unlike messy real-world databases.
- **Ambiguous phrasing:** Question `P15` in the pension benchmark has two reasonable readings for customers with more than one plan, and Gemini alternated between them across the two runs.
- **Single-user local history:** History is stored in a single local SQLite file with no user login or multi-tenant separation.
- **Offline errors are surfaced clearly:** If the `.NET API` or Python AI service stops, the app shows a plain-English error message and a retry button instead of a blank screen or stack trace:

![Offline error message when the .NET API is unavailable](docs/screenshots/08-offline-error.png)

---

## Tests

All automated tests run offline with no AI key and run automatically in GitHub Actions ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) on every pull request and push to `main` (alongside a Docker Compose smoke test):

```bash
# .NET 10 xUnit tests (29 tests)
cd backend-dotnet && dotnet test N2Sql.sln

# Angular 19 unit tests (17 tests) and release build
cd frontend-angular && npm test && npm run build

# Python pytest suite (113 tests)
pytest tests/ -q

# Node.js Dialogflow webhook tests (4 tests)
npm --prefix dialogflow-webhook test
```

---

## How I used AI tools

AI coding tools wrote most of the code in this upgrade and helped review it. I set the goals, decided what to build and approved each change.

---

## License

MIT — see [LICENSE](LICENSE).
