import { createWebhookApp } from "./server.js";

const PORT = Number(process.env.PORT || 8080);
const app = createWebhookApp();

app.listen(PORT, "0.0.0.0", () => {
  console.log(`N2SQL Dialogflow CX Webhook listening on port ${PORT}`);
});
