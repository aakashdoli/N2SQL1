# Dialogflow CX + Google Cloud Run Setup Guide

This guide wires a real **Dialogflow CX** virtual agent (free tier / trial) to N2SQL through the **Node.js (Express) webhook** deployed on **Google Cloud Run**.

## Architecture

```
Dialogflow Messenger (Web Widget / Angular App)
   │
   ▼
Dialogflow CX Agent (Intents: ask_about_data, ask_about_document, help, fallback)
   │  WebhookRequest (POST /webhook)
   ▼
Node.js + Express Webhook (Google Cloud Run)
   │  POST /api/query
   ▼
N2SQL Python FastAPI (Schema RAG + Read-Only SQLite + Document RAG + Gemini/Bedrock)
   │
   ▼
WebhookResponse (Answer + SQL Accordion / PDF Page Source Card) → Chat Widget
```

## 1. Deploy Both Services to Google Cloud Run

```bash
gcloud auth login
gcloud config set project YOUR_GCP_PROJECT_ID
export GOOGLE_API_KEY="your-gemini-key"
export WEBHOOK_AUTH_TOKEN="any-secret-token"

chmod +x dialogflow/deploy-cloudrun.sh
./dialogflow/deploy-cloudrun.sh
```

Copy the printed **Dialogflow Webhook URL** (`https://n2sql-dialogflow-webhook-xxxx.a.run.app/webhook`).

## 2. Create the Dialogflow CX Agent (5 minutes in GCP Console)

1. Open **Dialogflow CX Console** (`https://dialogflow.cloud.google.com/cx`) and create an agent named **`N2SQL Virtual Assistant`**.
2. Go to **Manage → Webhooks → + Create**:
   - **Display name:** `n2sql-cloudrun-webhook`
   - **Webhook URL:** `https://<your-cloud-run-url>/webhook`
   - **Custom Headers (optional):** `x-webhook-token: <your WEBHOOK_AUTH_TOKEN>`
   - **Timeout:** `30` seconds
3. Go to **Manage → Intents** and add the 3 intents from [`cx-agent-blueprint.json`](cx-agent-blueprint.json):
   - `ask_about_data` (tag: `query_sql`)
   - `ask_about_document` (tag: `query_document`)
   - `help` (tag: `help`)
4. On **Default Start Flow → Start Page**:
   - Add routes for each intent enabling **Call webhook → `n2sql-cloudrun-webhook`** with tags `query_sql`, `query_document`, and `help`.
   - Edit **Event handlers → `sys.no-match-default`** to call `n2sql-cloudrun-webhook` with tag **`auto_query`** (smart fallback to N2SQL's automatic router!).

## 3. Enable Dialogflow Messenger & Embed in Angular

1. In Dialogflow CX, go to **Manage → Integrations → Dialogflow Messenger → Connect**.
2. Copy your `project-id` and `agent-id` (and `location`, e.g. `global` or `us-central1`).
3. Open the Angular app (`frontend-angular/`) and paste those IDs into the **Dialogflow CX Widget** drawer to chat with your live Dialogflow CX agent directly inside the Angular UI!
