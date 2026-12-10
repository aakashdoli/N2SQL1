import cors from "cors";
import express from "express";

import {
  buildDialogflowResponse,
  extractUserUtterance,
  formatN2SQLForDialogflow,
  isDialogflowES,
  resolveAction,
} from "./dialogflow.js";

/**
 * Create the Express application for Dialogflow CX webhook + Angular chat proxy.
 * @param {object} [config]
 * @param {string} [config.n2sqlApiUrl]
 * @param {string} [config.webhookAuthToken]
 * @param {string} [config.defaultProvider]
 * @param {typeof fetch} [config.fetchImpl]
 */
export function createWebhookApp({
  n2sqlApiUrl = process.env.N2SQL_API_URL || "http://127.0.0.1:8001",
  webhookAuthToken = process.env.WEBHOOK_AUTH_TOKEN || "",
  defaultProvider = process.env.N2SQL_PROVIDER || "gemini",
  fetchImpl = globalThis.fetch,
} = {}) {
  const app = express();
  const baseUrl = n2sqlApiUrl.replace(/\/+$/, "");

  app.use(cors());
  app.use(express.json({ limit: "2mb" }));

  // Cloud Run readiness & liveness probe
  app.get("/health", (_req, res) => {
    res.json({
      status: "ok",
      service: "n2sql-dialogflow-webhook",
      n2sql_api_url: baseUrl,
    });
  });

  // Status proxy for Angular frontend
  app.get("/api/status", async (_req, res) => {
    try {
      const upstream = await fetchImpl(`${baseUrl}/health`);
      const data = await upstream.json();
      res.status(upstream.status).json(data);
    } catch (err) {
      res.status(502).json({
        error: "Unable to reach N2SQL Python API",
        detail: String(err.message || err),
      });
    }
  });

  // Chat endpoint for Angular frontend -> N2SQL Python API
  app.post("/api/chat", async (req, res) => {
    const {
      question,
      mode = "auto",
      provider = defaultProvider,
      model = null,
      api_key = null,
    } = req.body || {};
    if (!question || typeof question !== "string" || !question.trim()) {
      return res.status(400).json({ error: "Field 'question' is required." });
    }

    try {
      const upstream = await fetchImpl(`${baseUrl}/api/query`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question: question.trim(),
          mode,
          provider,
          model,
          api_key,
        }),
      });
      const data = await upstream.json();
      return res.status(upstream.status).json(data);
    } catch (err) {
      return res.status(502).json({
        error: "Failed to reach N2SQL Python API",
        detail: String(err.message || err),
      });
    }
  });

  // Dialogflow CX Fulfillment Webhook endpoint
  app.post("/webhook", async (req, res) => {
    // Optional shared-secret validation (configure in Dialogflow CX Webhook headers)
    if (webhookAuthToken) {
      const provided =
        req.get("x-webhook-token") ||
        (req.get("authorization") || "").replace(/^Bearer\s+/i, "");
      if (provided !== webhookAuthToken) {
        return res.status(401).json({ error: "Unauthorized webhook caller." });
      }
    }

    const body = req.body || {};
    const esFormat = isDialogflowES(body);
    const tag = esFormat
      ? body.queryResult?.action || ""
      : body.fulfillmentInfo?.tag || "";
    const intentName = esFormat
      ? body.queryResult?.intent?.displayName || ""
      : body.intentInfo?.displayName || "";
    const action = resolveAction(tag, intentName);

    // Handle Help / Capabilities intent
    if (action === "help") {
      try {
        const healthRes = await fetchImpl(`${baseUrl}/health`);
        const info = healthRes.ok ? await healthRes.json() : {};
        const tables = Array.isArray(info.tables) ? info.tables : [];
        const docs = Array.isArray(info.documents)
          ? info.documents.map((d) => d.source)
          : [];

        const tableSummary =
          tables.length > 0
            ? `Available SQL tables (${tables.length}): ${tables.join(", ")}.`
            : "No SQL database loaded yet.";
        const docSummary =
          docs.length > 0
            ? `Indexed PDFs: ${docs.join(", ")}.`
            : "No PDF documents uploaded yet.";

        return res.json(
          buildDialogflowResponse(
            `I can answer questions about your SQL database or uploaded PDFs. ${tableSummary} ${docSummary}`,
            { esFormat }
          )
        );
      } catch {
        return res.json(
          buildDialogflowResponse(
            "Ask me any question about your SQL database (e.g., revenue by region, top items) or uploaded PDF documents.",
            { esFormat }
          )
        );
      }
    }

    const question = extractUserUtterance(body);
    if (!question) {
      return res.json(
        buildDialogflowResponse(
          "Please ask a question about your database or uploaded PDF documents.",
          { esFormat }
        )
      );
    }

    try {
      const upstream = await fetchImpl(`${baseUrl}/api/query`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question,
          mode: action,
          provider: defaultProvider,
        }),
      });

      const data = await upstream.json();
      if (!upstream.ok) {
        const detail = data?.detail || "Unable to process your question right now.";
        return res.json(
          buildDialogflowResponse(`Sorry, I couldn't complete that request: ${detail}`, { esFormat })
        );
      }

      return res.json(formatN2SQLForDialogflow(data, { esFormat }));
    } catch (err) {
      return res.json(
        buildDialogflowResponse(
          "Sorry, the N2SQL backend is temporarily unreachable. Please try again in a moment.",
          { esFormat }
        )
      );
    }
  });

  return app;
}
