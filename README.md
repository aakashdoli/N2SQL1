# N2SQL — Agentic SQL + Document RAG Workspace

A Streamlit application combining **Text-to-SQL with ChromaDB Schema RAG**, **PDF Document RAG with file & page citations**, a **Smart Query Router**, and a **30-question Evaluation Benchmark** powered by Google Gemini.

![Python](https://img.shields.io/badge/Python-3.10+-blue)
![Streamlit](https://img.shields.io/badge/Streamlit-1.45+-red)
![ChromaDB](https://img.shields.io/badge/VectorDB-ChromaDB-purple)
![License](https://img.shields.io/badge/License-MIT-green)

## What's Inside

- **Schema RAG (ChromaDB)** — Indexes each SQLite table's description, columns, and sample values in ChromaDB. For every question, retrieves only the top-K relevant tables and passes those to Gemini, cutting schema prompt tokens by **~68%** on the 10-table enterprise database.
- **Document RAG (PDF + ChromaDB)** — Dedicated **📄 Documents** tab and sidebar uploader to upload one or more PDFs (or use the bundled 8-page operations handbook), preview extracted pages, search PDFs offline or with AI synthesis, and get exact **`[filename, p. N]`** citations.
- **Smart Query Router (SQL / PDF / Hybrid)** — Automatically classifies each question as **SQL** (structured database analytics), **Document** (PDF policies, SLAs, rules, guidelines), or **Hybrid** (combining database metrics with PDF policy thresholds), plus a **None (PDFs only)** mode.
- **30-Question Evaluation Suite** — Built-in benchmark (`eval/benchmark_30.json`) with **15 SQL questions** (comparing **SQL Accuracy With Schema RAG vs Without Schema RAG**, Table Recall@K, and Prompt Token Reduction) and **15 Document questions** (measuring **Page Hit@1**, **Page Hit@K**, **MRR**, and grounded answer accuracy), plus **Router Accuracy** across all 30 questions.
- **Enforced Read-Only SQL Safety** — Multi-layer protection: single-statement `SELECT`/`WITH` validation, SQLite read-only URI mode (`mode=ro`), SQLite `set_authorizer` blocking writes/DDL/PRAGMA/ATTACH, and upload/identifier sanitization.

## Benchmark Results (30 Questions · Offline Retrieval & Router Baseline)

| Metric | Score |
|--------|-------|
| Router Accuracy (30 questions) | **100.0%** |
| Schema RAG Table Recall@3 (15 SQL questions, 10 tables) | **100.0%** |
| Avg Prompt Token Reduction (Schema RAG vs Full Schema) | **68.3%** |
| Document RAG Page Hit@1 (15 PDF questions, 8 pages) | **100.0%** |
| Document RAG Page Hit@3 / MRR | **100.0% / 1.000** |

Run the **Full Live Gemini Eval** from the **📊 Evaluation** tab (or `python -m src.evaluation --live`) with your Gemini API key to compare live **SQL Execution Accuracy With RAG vs Without RAG** side-by-side.

## Architecture

```
                         User Question (English)
                                    │
                                    ▼
                       ┌────────────────────────┐
                       │   Smart Query Router   │
                       │  (SQL vs Document PDF) │
                       └──────┬──────────┬──────┘
                              │          │
                   SQL Route  │          │  Document Route
                              ▼          ▼
             ┌────────────────────┐  ┌─────────────────────────┐
             │  ChromaDB Schema   │  │   ChromaDB Document     │
             │  RAG (Top-K Tables)│  │   RAG (Top-K PDF Chunks)│
             └─────────┬──────────┘  └────────────┬────────────┘
                       ▼                          ▼
             ┌────────────────────┐  ┌─────────────────────────┐
             │  Gemini NL → SQL   │  │  Gemini Grounded Answer │
             │ (Filtered Schema)  │  │  with [file.pdf, p. N]  │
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

### 2. Set up your API key

Get a free API key from [Google AI Studio](https://aistudio.google.com/apikey):

```bash
cp .env.example .env
# Edit .env and paste your GOOGLE_API_KEY
```

*(You can also enter the key directly in the sidebar, or run the offline Retrieval & Router benchmark without a key.)*

### 3. Seed demo datasets (optional — app auto-seeds on launch)

```bash
python -m src.seed_enterprise   # 10-table QuickBite enterprise DB
python -m src.seed_docs         # 8-page QuickBite operations handbook PDF
python -m src.seed_db           # McDonald's consumer survey demo DB
```

### 4. Run the app

```bash
streamlit run app.py
```

Open `http://localhost:8501` — use **💬 Chat (SQL + PDFs)** to ask SQL, PDF, or hybrid questions, **📄 Documents** to upload/browse/search PDFs directly, and **📊 Evaluation (30 Questions)** to run the benchmark dashboard.

## Running Evaluation & Tests from CLI

```bash
# Install pytest
pip install -r requirements-dev.txt

# Run full unit test suite
python -m pytest tests/ -v

# Run 30-question offline Retrieval + Router benchmark (instant & free)
python -m src.evaluation

# Run full 30-question live Gemini benchmark (SQL With RAG vs Without RAG)
python -m src.evaluation --live
```

## Project Structure

```
N2SQL1/
├── app.py                     # Streamlit UI (Chat + Evaluation Dashboard tabs)
├── src/
│   ├── __init__.py
│   ├── database.py            # Read-only SQLite execution, schema & upload validation
│   ├── llm.py                 # Google GenAI integration (NL→SQL, result summary)
│   ├── router.py              # SQL vs Document query router (Gemini + heuristic)
│   ├── evaluation.py          # 30-question benchmark runner (With vs Without RAG)
│   ├── seed_db.py             # McDonald's survey CSV cleaner & SQLite seeder
│   ├── seed_enterprise.py     # 10-table enterprise demo SQLite generator
│   ├── seed_docs.py           # 8-page operations handbook PDF generator
│   └── rag/
│       ├── __init__.py
│       ├── embeddings.py      # ChromaDB embeddings (Local + Gemini gemini-embedding-001)
│       ├── schema_rag.py      # ChromaDB table-level Schema RAG
│       └── doc_rag.py         # PDF page extraction, chunking & ChromaDB Document RAG
├── eval/
│   └── benchmark_30.json      # 30 benchmark questions (15 SQL + 15 PDF)
├── tests/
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
