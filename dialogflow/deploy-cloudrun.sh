#!/usr/bin/env bash
# Deploy N2SQL Python API + Node.js Dialogflow CX Webhook to Google Cloud Run (free tier)
#
# Prerequisites:
#   1. gcloud auth login
#   2. gcloud config set project <YOUR_GCP_PROJECT_ID>
#   3. export GOOGLE_API_KEY="your-gemini-api-key"
#   4. export WEBHOOK_AUTH_TOKEN="choose-a-random-secret"   # optional

set -euo pipefail

REGION="${GCP_REGION:-us-central1}"
API_SERVICE="n2sql-api"
WEBHOOK_SERVICE="n2sql-dialogflow-webhook"

echo "==> 1/2 Deploying N2SQL Python FastAPI service to Cloud Run (${REGION})..."
gcloud run deploy "${API_SERVICE}" \
  --source . \
  --dockerfile Dockerfile.api \
  --region "${REGION}" \
  --platform managed \
  --allow-unauthenticated \
  --memory 1Gi \
  --set-env-vars "GOOGLE_API_KEY=${GOOGLE_API_KEY:-},N2SQL_LOAD_DEMO=true"

API_URL=$(gcloud run services describe "${API_SERVICE}" --region "${REGION}" --format 'value(status.url)')
echo "N2SQL Python API URL: ${API_URL}"

echo "==> 2/2 Deploying Node.js Dialogflow CX Webhook to Cloud Run (${REGION})..."
gcloud run deploy "${WEBHOOK_SERVICE}" \
  --source ./dialogflow-webhook \
  --region "${REGION}" \
  --platform managed \
  --allow-unauthenticated \
  --memory 256Mi \
  --set-env-vars "N2SQL_API_URL=${API_URL},WEBHOOK_AUTH_TOKEN=${WEBHOOK_AUTH_TOKEN:-}"

WEBHOOK_URL=$(gcloud run services describe "${WEBHOOK_SERVICE}" --region "${REGION}" --format 'value(status.url)')
echo ""
echo "Deployment complete!"
echo "  Python API:         ${API_URL}"
echo "  Dialogflow Webhook: ${WEBHOOK_URL}/webhook"
echo ""
echo "Paste '${WEBHOOK_URL}/webhook' into your Dialogflow CX Webhook URL."
