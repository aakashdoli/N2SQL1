import assert from "node:assert/strict";
import http from "node:http";
import test from "node:test";

import {
  extractUserUtterance,
  formatN2SQLForDialogflow,
  resolveAction,
} from "../src/dialogflow.js";
import { createWebhookApp } from "../src/server.js";

function startServer(app) {
  return new Promise((resolve) => {
    const server = http.createServer(app);
    server.listen(0, "127.0.0.1", () => {
      const { port } = server.address();
      resolve({ server, baseUrl: `http://127.0.0.1:${port}` });
    });
  });
}

test("extractUserUtterance reads text, transcript, and parameters", () => {
  assert.equal(extractUserUtterance({ text: "  Count stores  " }), "Count stores");
  assert.equal(extractUserUtterance({ transcript: "Show revenue" }), "Show revenue");
  assert.equal(
    extractUserUtterance({ sessionInfo: { parameters: { question: "Refund window?" } } }),
    "Refund window?"
  );
  assert.equal(extractUserUtterance({}), "");
});

test("resolveAction maps Dialogflow CX tags and intents", () => {
  assert.equal(resolveAction("query_sql", ""), "sql");
  assert.equal(resolveAction("query_document", ""), "document");
  assert.equal(resolveAction("help", ""), "help");
  assert.equal(resolveAction("", "Ask About Data"), "sql");
  assert.equal(resolveAction("", "Ask About a PDF"), "document");
  assert.equal(resolveAction("auto_query", "Default Fallback"), "auto");
});

test("formatN2SQLForDialogflow attaches SQL accordion and PDF source card", () => {
  const sqlRes = formatN2SQLForDialogflow({
    route: "sql",
    answer: "There are 12 stores.",
    sql: "SELECT COUNT(*) FROM stores;",
    row_count: 1,
    tables_used: ["stores"],
  });
  assert.equal(sqlRes.fulfillmentResponse.messages[0].text.text[0], "There are 12 stores.");
  assert.equal(sqlRes.fulfillmentResponse.messages[1].payload.richContent[0][0].type, "accordion");
  assert.equal(sqlRes.sessionInfo.parameters.last_route, "sql");

  const docRes = formatN2SQLForDialogflow({
    route: "document",
    answer: "Within 48 hours.",
    citations: [{ source: "policy.pdf", page: 2, score: 0.9, text: "Refunds within 48 hours." }],
  });
  assert.equal(docRes.fulfillmentResponse.messages[1].payload.richContent[0][0].title, "Source: policy.pdf (Page 2)");
});

test("POST /webhook handles SQL intent, Help intent, auth check, and /api/chat proxy", async () => {
  const calls = [];
  const mockFetch = async (url, opts) => {
    calls.push({ url, opts });
    if (url.endsWith("/health")) {
      return {
        ok: true,
        status: 200,
        json: async () => ({
          status: "ok",
          tables: ["orders", "stores"],
          documents: [{ source: "policy.pdf", page_count: 2, chunk_count: 4 }],
        }),
      };
    }
    return {
      ok: true,
      status: 200,
      json: async () => ({
        route: "sql",
        confidence: 0.95,
        reason: "SQL aggregation",
        answer: "Total revenue is $12,450.",
        sql: "SELECT SUM(total_usd) FROM orders;",
        columns: ["sum"],
        rows: [{ sum: 12450 }],
        row_count: 1,
        tables_used: ["orders"],
        citations: [],
      }),
    };
  };

  const app = createWebhookApp({
    n2sqlApiUrl: "http://n2sql-api.local",
    webhookAuthToken: "secret-123",
    fetchImpl: mockFetch,
  });

  const { server, baseUrl } = await startServer(app);
  try {
    // 1. Health check
    const health = await fetch(`${baseUrl}/health`);
    assert.equal(health.status, 200);

    // 2. Unauthorized webhook rejected
    const unauth = await fetch(`${baseUrl}/webhook`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: "hi" }),
    });
    assert.equal(unauth.status, 401);

    // 3. Help intent via Dialogflow CX WebhookRequest
    const helpRes = await fetch(`${baseUrl}/webhook`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "x-webhook-token": "secret-123",
      },
      body: JSON.stringify({
        fulfillmentInfo: { tag: "help" },
        text: "What can you do?",
      }),
    });
    assert.equal(helpRes.status, 200);
    const helpJson = await helpRes.json();
    assert.match(helpJson.fulfillmentResponse.messages[0].text.text[0], /orders, stores/);
    assert.match(helpJson.fulfillmentResponse.messages[0].text.text[0], /policy\.pdf/);

    // 4. SQL intent via Dialogflow CX WebhookRequest
    const sqlRes = await fetch(`${baseUrl}/webhook`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "x-webhook-token": "secret-123",
      },
      body: JSON.stringify({
        fulfillmentInfo: { tag: "query_sql" },
        intentInfo: { displayName: "ask_about_data" },
        text: "What is total revenue?",
      }),
    });
    assert.equal(sqlRes.status, 200);
    const sqlJson = await sqlRes.json();
    assert.equal(sqlJson.fulfillmentResponse.messages[0].text.text[0], "Total revenue is $12,450.");
    assert.equal(sqlJson.sessionInfo.parameters.last_sql, "SELECT SUM(total_usd) FROM orders;");

    // 5. Dialogflow ES (free tier) WebhookRequest format
    const esRes = await fetch(`${baseUrl}/webhook`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "x-webhook-token": "secret-123",
      },
      body: JSON.stringify({
        queryResult: {
          queryText: "What is total revenue?",
          action: "query_sql",
          intent: { displayName: "ask_about_data" },
        },
      }),
    });
    assert.equal(esRes.status, 200);
    const esJson = await esRes.json();
    assert.equal(esJson.fulfillmentText, "Total revenue is $12,450.");
    assert.equal(esJson.fulfillmentMessages[0].text.text[0], "Total revenue is $12,450.");

    // 6. Angular /api/chat proxy
    const chatRes = await fetch(`${baseUrl}/api/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question: "What is total revenue?", mode: "sql" }),
    });
    assert.equal(chatRes.status, 200);
    const chatJson = await chatRes.json();
    assert.equal(chatJson.row_count, 1);
  } finally {
    server.close();
  }
});
