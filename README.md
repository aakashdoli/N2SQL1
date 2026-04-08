# N2SQL — Chat with Your SQL Database

A Streamlit application that lets you query any SQL database using plain English. Type a question, and N2SQL converts it to SQL using Google Gemini, runs the query, and explains the results.

![Python](https://img.shields.io/badge/Python-3.10+-blue)
![Streamlit](https://img.shields.io/badge/Streamlit-1.32+-red)
![License](https://img.shields.io/badge/License-MIT-green)

## Features

- **Natural language to SQL** — Ask questions in plain English; Gemini generates the SQL query
- **Automatic schema detection** — The app reads your database schema and passes it as context to the LLM
- **Result explanation** — AI-generated plain-English summary of query results
- **Multiple data sources** — Upload a CSV, upload a SQLite `.db` file, or use the built-in demo dataset
- **Chat history** — Keeps a scrollable history of your questions and results in-session
- **Safe by design** — Read-only queries only; the LLM prompt forbids destructive SQL statements

## Demo

The project includes a McDonald's consumer survey dataset (1,453 rows) with columns like `yummy`, `convenient`, `spicy`, `healthy`, `Age`, `Gender`, and `VisitFrequency`. Example questions:

- "How many people find the food both tasty and healthy?"
- "What is the average age of frequent visitors?"
- "Show the gender distribution of people who think the food is expensive"
- "Which visit frequency group has the most people who dislike greasy food?"

## Quick Start

### 1. Clone and install

```bash
git clone https://github.com/aakashdoli/chat-with-sql.git
cd chat-with-sql
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Set up your API key

Get a free API key from [Google AI Studio](https://aistudio.google.com/apikey).

```bash
cp .env.example .env
# Edit .env and paste your key
```

Or enter the key directly in the app sidebar.

### 3. Seed the demo database

```bash
python -m src.seed_db
```

### 4. Run the app

```bash
streamlit run app.py
```

The app opens at `http://localhost:8501`.

## Project Structure

```
chat-with-sql/
├── app.py                 # Streamlit UI — main entry point
├── src/
│   ├── __init__.py
│   ├── database.py        # SQLite operations (query, schema, CSV loading)
│   ├── llm.py             # Gemini integration (NL→SQL, result explanation)
│   └── seed_db.py         # Script to create demo database from CSV
├── tests/
│   ├── test_database.py   # 14 unit tests for database module
│   └── test_llm.py        # 7 unit tests for SQL cleaning logic
├── data/
│   └── mcdonalds.csv      # Demo dataset (McDonald's consumer survey)
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md
```

## How It Works

```
User question (English)
        │
        ▼
┌─────────────────────┐
│   Schema Detection   │  ← Reads tables, columns, sample rows from SQLite
└─────────┬───────────┘
          │
          ▼
┌─────────────────────┐
│   Google Gemini      │  ← Converts question + schema → SQL query
│   (gemini-1.5-flash) │
└─────────┬───────────┘
          │
          ▼
┌─────────────────────┐
│   SQLite Execution   │  ← Runs the generated SQL safely
└─────────┬───────────┘
          │
          ▼
┌─────────────────────┐
│   Result Explanation │  ← Gemini summarises the data in plain English
└─────────────────────┘
```

## Tech Stack

| Component | Technology |
|-----------|-----------|
| Frontend | Streamlit |
| LLM | Google Gemini 1.5 Flash |
| Database | SQLite (via Python `sqlite3`) |
| Data handling | Pandas |
| Testing | Pytest (21 tests) |

## Running Tests

```bash
pip install pytest
python -m pytest tests/ -v
```

## Using Your Own Data

**Option A — CSV upload**: Click "Upload CSV" in the sidebar, choose your file, and name the table. The app creates a SQLite database automatically.

**Option B — SQLite upload**: If you already have a `.db` file, upload it directly.

**Option C — Programmatic**: Place your CSV in `data/` and modify `src/seed_db.py` to load it.

## License

MIT
