/**
 * Dialogflow CX WebhookRequest parsing & WebhookResponse formatting helpers.
 * Spec: https://cloud.google.com/dialogflow/cx/docs/reference/rest/v3/WebhookRequest
 */

/**
 * Extract the user's natural-language utterance from a Dialogflow CX WebhookRequest.
 * @param {Record<string, any>} body
 * @returns {string}
 */
export function extractUserUtterance(body = {}) {
  const candidates = [
    body.text,
    body.transcript,
    body.sessionInfo?.parameters?.question,
    body.intentInfo?.parameters?.question?.resolvedValue,
    body.intentInfo?.parameters?.question?.originalValue,
  ];
  for (const val of candidates) {
    if (typeof val === "string" && val.trim()) {
      return val.trim();
    }
  }
  return "";
}

/**
 * Map a Dialogflow CX fulfillment tag or intent display name to an N2SQL action.
 * @param {string} tag
 * @param {string} intentName
 * @returns {"help" | "sql" | "document" | "auto"}
 */
export function resolveAction(tag = "", intentName = "") {
  const normTag = String(tag).toLowerCase().trim();
  const normIntent = String(intentName).toLowerCase().trim();

  if (
    normTag === "help" ||
    normTag === "list_capabilities" ||
    normIntent.includes("help")
  ) {
    return "help";
  }
  if (
    normTag === "query_sql" ||
    normIntent.includes("ask_about_data") ||
    normIntent.includes("ask about data")
  ) {
    return "sql";
  }
  if (
    normTag === "query_document" ||
    normIntent.includes("ask_about_document") ||
    normIntent.includes("ask about pdf") ||
    normIntent.includes("ask about a pdf")
  ) {
    return "document";
  }
  return "auto";
}

/**
 * Build a Dialogflow CX WebhookResponse payload (compatible with Dialogflow Messenger).
 * @param {string} text
 * @param {object} [options]
 * @param {Array<Array<Record<string, any>>>} [options.richContent]
 * @param {Record<string, any>} [options.parameters]
 * @returns {Record<string, any>}
 */
export function buildDialogflowResponse(text, { richContent, parameters } = {}) {
  const messages = [{ text: { text: [text] } }];

  if (Array.isArray(richContent) && richContent.length > 0) {
    messages.push({
      payload: {
        richContent,
      },
    });
  }

  const response = {
    fulfillmentResponse: {
      messages,
    },
  };

  if (parameters && Object.keys(parameters).length > 0) {
    response.sessionInfo = { parameters };
  }

  return response;
}

/**
 * Format an N2SQL API QueryResponse into a Dialogflow CX WebhookResponse
 * with Dialogflow Messenger rich cards (SQL accordion or PDF source card).
 * @param {Record<string, any>} n2sqlResult
 * @returns {Record<string, any>}
 */
export function formatN2SQLForDialogflow(n2sqlResult) {
  const answer = n2sqlResult.answer || "I could not find an answer.";
  const richContent = [];

  if (n2sqlResult.sql) {
    const tablesNote =
      Array.isArray(n2sqlResult.tables_used) && n2sqlResult.tables_used.length > 0
        ? `Tables: ${n2sqlResult.tables_used.join(", ")}`
        : "SQL Query";
    const rowNote =
      typeof n2sqlResult.row_count === "number"
        ? ` (${n2sqlResult.row_count} row${n2sqlResult.row_count === 1 ? "" : "s"})`
        : "";

    richContent.push([
      {
        type: "accordion",
        title: `Generated SQL${rowNote}`,
        subtitle: tablesNote,
        text: n2sqlResult.sql,
      },
    ]);
  }

  if (Array.isArray(n2sqlResult.citations) && n2sqlResult.citations.length > 0) {
    const top = n2sqlResult.citations[0];
    richContent.push([
      {
        type: "info",
        title: `Source: ${top.source} (Page ${top.page})`,
        subtitle: top.text.slice(0, 180) + (top.text.length > 180 ? "..." : ""),
      },
    ]);
  }

  return buildDialogflowResponse(answer, {
    richContent,
    parameters: {
      last_route: n2sqlResult.route || "auto",
      last_sql: n2sqlResult.sql || "",
      last_source:
        n2sqlResult.citations?.[0]
          ? `${n2sqlResult.citations[0].source} p.${n2sqlResult.citations[0].page}`
          : "",
    },
  });
}
