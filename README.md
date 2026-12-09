# N2SQL — Agentic SQL + Document RAG Workspace

A Streamlit application combining **Text-to-SQL with ChromaDB Schema RAG**, **PDF Document RAG with file & page citations**, a **Smart Query Router**, and a **30-question Evaluation Benchmark** — supporting both **Google Gemini (`google-genai`)** and **AWS Bedrock (Anthropic Claude via `boto3` Converse API)**.

![Python](https://img.shields.io/badge/Python-3.10+-blue)
![Angular](https://img.shields.io/badge/Angular-19-dd0031)
![Node.js](https://img.shields.io/badge/Node.js-Express%20Webhook-339933)
![Dialogflow CX](https://img.shields.io/badge/GCP-Dialogflow%20CX%20%2B%20Cloud%20Run-4285F4)
![AWS Bedrock](https://img.shields.io/badge/AWS%20Bedrock-Claude%20%2B%20Boto3-orange)
![ChromaDB](https://img.shields.io/badge/VectorDB-ChromaDB-purple)
![License](https://img.shields.io/badge/License-MIT-green)

## What's Inside

- **Dialogflow CX + Node.js (Express) Cloud Run Webhook** — Full Dialogflow CX fulfillment webhook (`dialogflow-webhook/`) with intent routing (`ask_about_data`, `ask_about_document`, `help`, smart fallback), Dialogflow Messenger rich cards (SQL accordion + PDF page source cards), shared-secret auth, Cloud Run `Dockerfile`, and deployment script (`dialogflow/deploy-cloudrun.sh`).
- **Angular 19 Web Chat UI** — Standalone TypeScript Angular frontend (`frontend-angular/`) calling the Node.js gateway (`HttpClient` + Signals) with SQL result tables, PDF upload & source drawers, Gemini/Bedrock switching, and a built-in **Dialogflow CX Messenger** widget launcher.
- **FastAPI REST Backend** — Production HTTP API (`api/main.py` + `Dockerfile.api`) exposing N2SQL's Schema RAG, Document RAG, and Router to Node.js, Dialogflow CX, and Angular.
- **Multi-Provider LLM Engine (Google Gemini & AWS Bedrock Claude)** — Switch seamlessly between Google Gemini (`gemini-2.5-flash` / `2.5-pro`) and **Anthropic Claude on AWS Bedrock** (`claude-3-5-haiku`, `claude-3-7-sonnet`, `claude-sonnet-4`) powered by the `boto3` `bedrock-runtime` **Converse API**, plus optional **AWS Bedrock Titan Text Embeddings v2** (`amazon.titan-embed-text-v2:0`).

- **Schema RAG (ChromaDB)** — Indexes each SQLite table's description, columns, and sample values in ChromaDB. For every question, retrieves only the top-K relevant tables and passes those to Gemini, cutting schema prompt tokens by **~68%** on the 10-table enterprise database.
- **Document RAG (PDF + ChromaDB)** — Dedicated **📄 Documents** tab and sidebar uploader to upload one or more PDFs (or use the bundled 8-page operations handbook), preview extracted pages, search PDFs offline or with AI synthesis, and get exact **`[filename, p. N]`** citations.
- **Smart Query Router (SQL / PDF / Hybrid)** — Automatically classifies each question as **SQL** (structured database analytics), **Document** (PDF policies, SLAs, rules, guidelines), or **Hybrid** (combining database metrics with PDF policy thresholds), plus a **None (PDFs only)** mode.
- **30-Question Evaluation Suite** — Built-in benchmark (`eval/benchmark_30.json`) with **15 SQL questions** (comparing **SQL Accuracy With Schema RAG vs Without Schema RAG**, Table Recall@K, and Prompt Token Reduction) and **15 Document questions** (measuring **Page Hit@1**, **Page Hit@K**, **MRR**, and grounded answer accuracy), plus **Router Accuracy** across all 30 questions.
- **Enforced Read-Only SQL Safety** — Multi-layer protection: single-statement `SELECT`/`WITH` validation, SQLite read-only URI mode (`mode=ro`), SQLite `set_authorizer` blocking writes/DDL/PRAGMA/ATTACH, and upload/identifier sanitization.

## Benchmark Results (30 Questions · Live Gemini 2.5 Flash Run)

Full results saved in [`eval/latest_results.json`](eval/latest_results.json) (15 SQL questions across 10 tables + 15 PDF questions across 8 pages):

| Metric | Score |
|--------|-------|
| **SQL Execution Accuracy — With Schema RAG** | **100.0%** (15/15) |
| **SQL Execution Accuracy — Without Schema RAG (Full 10-table Schema)** | **100.0%** (15/15) |
| **Avg Schema Prompt Token Reduction (RAG vs. No-RAG)** | **68.4% fewer tokens** |
| **Schema RAG Table Recall@3** | **100.0%** (15/15) |
| **Router Accuracy (SQL vs. Document across 30 Qs)** | **100.0%** (30/30) |
| **Document RAG Page Hit@1 / Hit@3 (MRR)** | **100.0% / 100.0% (MRR 1.000)** |
| **Document Grounded Answer Strict Keyword Match** | **73.3%** (11/15 strict; concise direct answers) |

> **Key takeaway:** Schema RAG matched **100.0% SQL execution accuracy** against the full-schema baseline (**100.0% vs. 100.0%**) while cutting schema prompt tokens by **68.4%** per query — demonstrating lossless accuracy with a ~3× reduction in schema context cost.

Run the **Full Live Eval** anytime from the **Evaluation** tab or CLI (`python -m src.evaluation --live --provider gemini` or `--provider bedrock`).

## Architecture

```
      Angular 19 Web Chat / Dialogflow CX Messenger / Streamlit UI
                                    │
                                    ▼
              ┌─────────────────────────────────────────┐
              │  Dialogflow CX Agent (Intents/Fallback) │
              │    → Node.js Express Webhook (Cloud Run)│
              └────────────────────┬────────────────────┘
                                   │ POST /api/query
                                   ▼
              ┌─────────────────────────────────────────┐
              │  N2SQL Python FastAPI + Smart Router    │
              └──────────┬─────────────────────┬────────┘
                         │ SQL Route           │ Document Route
                         ▼                     ▼
             ┌────────────────────┐  ┌─────────────────────────┐
             │  ChromaDB Schema   │  │   ChromaDB Document     │
             │  RAG (Top-K Tables)│  │   RAG (Top-K PDF Chunks)│
             └─────────┬──────────┘  └────────────┬────────────┘
                       ▼                          ▼
             ┌────────────────────┐  ┌─────────────────────────┐
             │ Gemini / AWS       │  │ Gemini / AWS Bedrock    │
             │ Bedrock (Claude)   │  │ Grounded Answer         │
             └─────────┬──────────┘  └─────────────────────────┘
                       ▼
             ┌────────────────────┐
             │ Read-Only SQLite   │
             │ Execution + Summary│
             └────────────────────┘
```

## Quick Start

### 1. Clone and install

```bash
git clone https://github.com/aakashdoli/N2SQL1.git
cd N2SQL1
python3 -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure an LLM provider (Google Gemini or AWS Bedrock)

Copy `.env.example` to `.env`:

```bash
cp .env.example .env
```

- **Google Gemini:** Paste your free key from [Google AI Studio](https://aistudio.google.com/apikey) into `GOOGLE_API_KEY` (or enter it directly in the sidebar).
- **AWS Bedrock (Claude via Boto3):** Set `AWS_REGION` (e.g. `us-east-1`) and configure credentials via `~/.aws/credentials`, an IAM role, `.env` (`AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY`), or directly in the sidebar, and ensure Claude model access is enabled in your AWS Bedrock console.

### 3. Seed demo datasets (optional — app auto-seeds on launch)

```bash
python -m src.seed_enterprise   # 10-table QuickBite enterprise DB
python -m src.seed_docs         # 8-page QuickBite operations handbook PDF
python -m src.seed_db           # McDonald's consumer survey demo DB
```

### 4. Run the Streamlit app (all-in-one)

```bash
streamlit run app.py
```

Open `http://localhost:8501` — use **Chat**, **Documents**, and **Evaluation**.

### 5. Run the Full Stack (Python FastAPI + Node.js Dialogflow Webhook + Angular 19)

```bash
# Terminal 1: N2SQL Python FastAPI backend (:8001)
uvicorn api.main:app --host 127.0.0.1 --port 8001 --reload

# Terminal 2: Node.js Express Dialogflow CX Webhook & Chat Gateway (:8080)
cd dialogflow-webhook && npm install && npm start

# Terminal 3: Angular 19 Chat Frontend (:4200)
cd frontend-angular && npm install && npm start
```

See [`dialogflow/SETUP_GUIDE.md`](dialogflow/SETUP_GUIDE.md) and [`dialogflow/deploy-cloudrun.sh`](dialogflow/deploy-cloudrun.sh) to deploy to **Google Cloud Run** and connect your **Dialogflow CX** agent in 5 minutes.

## Running Evaluation & Tests from CLI

```bash
# Install pytest
pip install -r requirements-dev.txt

# Run full unit test suite
python -m pytest tests/ -v

# Run 30-question offline Retrieval + Router benchmark (instant & free)
python -m src.evaluation

# Run full 30-question live benchmark with Gemini (SQL With RAG vs Without RAG)
python -m src.evaluation --live --provider gemini

# Run full 30-question live benchmark with AWS Bedrock (Claude via Boto3)
python -m src.evaluation --live --provider bedrock --region us-east-1
```

## Project Structure

```
N2SQL1/
├── app.py                     # Streamlit UI (Chat, Documents & Evaluation tabs)
├── .streamlit/config.toml     # Modern dark slate/indigo theme
├── src/
│   ├── __init__.py
│   ├── bedrock.py             # AWS Bedrock Runtime client (Claude Converse API & Titan via boto3)
│   ├── database.py            # Read-only SQLite execution, schema & upload validation
│   ├── llm.py                 # Unified Gemini + AWS Bedrock generation (NL→SQL, summary)
│   ├── router.py              # SQL / Document / Hybrid query router
│   ├── evaluation.py          # 30-question benchmark runner (With vs Without RAG)
│   ├── seed_db.py             # McDonald's survey CSV cleaner & SQLite seeder
│   ├── seed_enterprise.py     # 10-table enterprise demo SQLite generator
│   ├── seed_docs.py           # 8-page operations handbook PDF generator
│   └── rag/
│       ├── __init__.py
│       ├── embeddings.py      # ChromaDB embeddings (Local, Gemini & AWS Bedrock Titan v2)
│       ├── schema_rag.py      # ChromaDB table-level Schema RAG
│       └── doc_rag.py         # PDF page extraction, chunking & ChromaDB Document RAG
├── eval/
│   └── benchmark_30.json      # 30 benchmark questions (15 SQL + 15 PDF)
├── tests/
│   ├── test_bedrock.py
│   ├── test_database.py
│   ├── test_llm.py
│   ├── test_seed_db.py
│   ├── test_schema_rag.py
│   ├── test_doc_rag.py
│   ├── test_router.py
│   └── test_evaluation.py
├── data/
│   ├── mcdonalds.csv
│   └── company_handbook.pdf
├── requirements.txt
├── requirements-dev.txt
├── .env.example
├── .gitignore
└── README.md
```

## License

MIT
