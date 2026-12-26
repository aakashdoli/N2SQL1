# N2SQL — Natural Language to SQL & Document Assistant

![.NET 10](https://img.shields.io/badge/.NET-10%20LTS-512BD4)
![Angular 19](https://img.shields.io/badge/Angular-19-dd0031)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB)
![License: MIT](https://img.shields.io/badge/License-MIT-green)

## What It Does

N2SQL lets you ask plain-English questions about a SQLite database or an uploaded PDF. It generates a read-only SQL query, runs it, explains the result, and saves each question (without answer rows or keys) so you can rate answers and track accuracy over time.

The default demo uses a made-up Swedish pension and insurance database (200 synthetic customers named `Customer 001` to `Customer 200`, amounts in SEK, no personal numbers). **This is a personal portfolio project with no link to any bank.**

## Screenshots

| Chat with SQL, result table, and rating buttons | Wrong-answer reason picker |
| --- | --- |
| ![Chat answer](docs/screenshots/01-chat-answer.png) | ![Wrong reason picker](docs/screenshots/02-chat-wrong-reasons.png) |

| Query history and accuracy summary | Clear error when `.NET API` is offline |
| --- | --- |
| ![History summary](docs/screenshots/03-history-summary.png) | ![Offline error](docs/screenshots/04-dotnet-offline-error.png) |

| Mobile Chat (390 px) | Mobile History (390 px) |
| --- | --- |
| ![Mobile chat](docs/screenshots/05-mobile-chat-390px.png) | ![Mobile history](docs/screenshots/06-mobile-history-390px.png) |

## How It Works

```text
  Angular 19 (:4200)
         │  HTTP JSON (no AI keys in browser)
         ▼
  .NET 10 Web API (:5050) ───────────► SQLite History DB (/data/history.db)
         │  Typed HttpClient (60s)      • Saves question, route, SQL, timing, feedback
         ▼                              • Never saves answer rows, keys, or error text
  Python FastAPI (:8001)
         │  ChromaDB Schema RAG + PDF RAG
         ├───────────────────────────► Google Gemini API (or AWS Bedrock)
         └───────────────────────────► Read-only SQLite DB (pension.db / uploads)
```

- **Angular 19 (`frontend-angular/`):** Talks only to the `.NET API`. Split into Chat (`/chat`), Upload, and History (`/history`) views.
- **.NET 10 API (`backend-dotnet/`):** Validates requests, proxies uploads and chat calls to Python, stores history and feedback via EF Core + SQLite migrations, and keeps AI keys off the browser.
- **Python FastAPI (`api/`, `src/`):** Retrieves relevant tables via ChromaDB Schema RAG, generates SQL with Gemini (or AWS Bedrock), runs read-only SQLite queries, and indexes uploaded PDFs.

## Start in 3 Steps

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
3. **Start Angular, .NET, and Python together:**
   ```bash
   docker compose up --build
   ```

Open **http://localhost:4200** in your browser. Without `GOOGLE_API_KEY`, all three services still boot with `pension.db` loaded and return a clear message when you ask a question. History persists in the `history-data` Docker volume across restarts.

## Evaluation Results

All numbers below come directly from the saved JSON files using `gemini-2.5-flash`.

### 15-Question Pension Benchmark (`eval/benchmark_pension.json`)

Full details and failure analysis: [docs/pension-evaluation.md](docs/pension-evaluation.md).

| Run | Mode | Answered | Matched Reference | Wrong / Different SQL | Service Errors | Avg Schema Tokens |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Run 1 ([`pension_baseline.json`](eval/pension_baseline.json)) | With Schema RAG (`top_k=3`) | 15 / 15 | 15 / 15 (100.0%) | 0 | 0 | 472 (**34.9% fewer**) |
| Run 1 ([`pension_baseline.json`](eval/pension_baseline.json)) | Without Schema RAG (5 tables) | 14 / 15 | 13 / 14 answered | 1 (`P15`) | 1 (`P13`, `503`) | 724 |
| Run 2 ([`pension_run2.json`](eval/pension_run2.json)) | With Schema RAG (`top_k=3`) | 15 / 15 | 14 / 15 (93.3%) | 1 (`P15`) | 0 | 472 (**34.9% fewer**) |
| Run 2 ([`pension_run2.json`](eval/pension_run2.json)) | Without Schema RAG (5 tables) | 15 / 15 | 15 / 15 (100.0%) | 0 | 0 | 724 |

### 30-Question Restaurant + PDF Benchmark ([`eval/latest_results.json`](eval/latest_results.json))

- **SQL (15 questions, 10 tables):** 15/15 (100.0%) With Schema RAG and 15/15 (100.0%) Without Schema RAG, with **68.4% fewer schema prompt tokens** and 100.0% Table Recall@3.
- **PDF Document RAG (15 questions, 8 pages):** 100.0% Page Hit@1 (MRR 1.000), 11/15 (73.3%) strict keyword match on generated answers.
- **Router (30 questions):** 30/30 (100.0%) route accuracy.

**Safe conclusion:** Schema RAG cut schema prompt tokens (34.9% on 5 tables, 68.4% on 10 tables). These runs do **not** prove that Schema RAG increases SQL accuracy.

## Limits

- Small benchmarks (15 pension SQL questions; 30 restaurant/PDF questions) with wide variance per question.
- Synthetic databases have clean column names and valid foreign keys, unlike messy legacy schemas.
- `P15` in the pension benchmark has two reasonable interpretations across multi-plan customers, and Gemini alternated between them across the two runs.
- Single-user local SQLite history with no authentication.

## Tests

All automated tests run offline without an API key, and run in GitHub Actions ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) on every pull request and push to `main`:

```bash
# .NET 10 xUnit tests (29 tests)
cd backend-dotnet && dotnet test N2Sql.sln

# Angular 19 unit tests (17 tests) and release bundle build
cd frontend-angular && npm test && npm run build

# Python pytest suite (113 tests)
pytest tests/ -q

# Node.js Dialogflow webhook tests (4 tests)
npm --prefix dialogflow-webhook test
```

## How I Used AI Tools

AI coding tools wrote most of the code in this upgrade and helped review it. I set the goals, decided what to build and approved each change.

---

## Other Interfaces (Optional)

- **Dialogflow webhook (`dialogflow-webhook/`):** Small Node.js Express webhook for Dialogflow ES/CX calling the Python API (`Dockerfile` at repo root builds the Python API).
- **Streamlit prototype (`app.py`):** Earlier all-in-one Python UI (`streamlit run app.py`) with Chat, Documents, and Evaluation tabs.
- **Switch demo dataset:** Set `N2SQL_DEMO=restaurant` (with `N2SQL_LOAD_DEMO=true`) to load the 10-table restaurant database instead of the default `pension.db`.

## License

MIT — see [LICENSE](LICENSE).
