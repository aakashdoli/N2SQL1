# Dialogflow (ES Free Tier or CX + Cloud Run) Setup Guide

The Node.js Express webhook (`dialogflow-webhook/`) automatically supports **both**:
- **Option A — 100% Free, No Credit Card Required:** **Dialogflow ES** + local Node.js webhook exposed via a free HTTPS tunnel (`cloudflared` or `localtunnel`).
- **Option B — Cloud Deployment:** **Dialogflow CX** + **Google Cloud Run** (requires a linked GCP Billing Account).

---

## Option A — 100% Free Setup (Dialogflow ES · No Billing Account Needed)

### 1. Run Python FastAPI + Node.js Webhook locally
```bash
# Terminal 1: Python FastAPI (with demo 10-table DB enabled for testing)
export GOOGLE_API_KEY="your-gemini-key"
N2SQL_LOAD_DEMO=true .venv/bin/uvicorn api.main:app --host 127.0.0.1 --port 8001 --reload

# Terminal 2: Node.js Express Webhook
npm --prefix dialogflow-webhook start
```

### 2. Expose your Node.js Webhook with a Free Instant HTTPS URL
```bash
# Terminal 3 (free, no signup, no credit card):
brew install cloudflared
cloudflared tunnel --url http://127.0.0.1:8080
```
Copy the printed `https://xxxx.trycloudflare.com` URL. Your webhook URL is `https://xxxx.trycloudflare.com/webhook`.

### 3. Create a Free Dialogflow ES Agent (3 minutes)
1. Open [Dialogflow ES Console](https://dialogflow.cloud.google.com/) and click **Create Agent** → name it **`N2SQL-Assistant`** → link to your existing GCP project (`e-commerce-482111` — **no billing required** for Dialogflow ES!).
2. Go to **Fulfillment** (left menu):
   - Toggle **Webhook** → **ENABLED**
   - **URL:** `https://xxxx.trycloudflare.com/webhook`
   - Click **Save** (bottom).
3. Go to **Intents** and create 3 intents (enable **"Enable webhook call for this intent"** under Fulfillment at the bottom of each):
   - `ask_about_data` — Action: `query_sql` (training phrases from `cx-agent-blueprint.json`)
   - `ask_about_document` — Action: `query_document`
   - `help` — Action: `help`
4. Open **Default Fallback Intent** → enable **"Enable webhook call for this intent"** (Action: `auto_query`) → **Save**!
5. Test directly in the **"Try it now"** simulator on the right (or enable **Integrations → Web Demo** for a shareable web chat link)!

---

## Option B — Google Cloud Run + Dialogflow CX (Requires Linked Billing Account)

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
