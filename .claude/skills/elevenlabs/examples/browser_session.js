// Start a browser WebRTC voice session with dynamic variables + client tools.
// The API key stays on the server; the browser only ever sees the short-lived token.
import { Conversation } from "@elevenlabs/client";

async function startCall({ jobId, phase, bestPriorTotal }) {
  // 1) get a token from YOUR backend (which calls ElevenLabs with xi-api-key)
  const ctx = await fetch("/api/live-call/start", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ jobId, phase }),
  }).then((r) => r.json()); // { token, dynamic_variables }

  const turns = [];

  const conversation = await Conversation.startSession({
    conversationToken: ctx.token,
    connectionType: "webrtc",
    dynamicVariables: ctx.dynamic_variables, // e.g. { job_id, phase, best_prior_quote_total }

    // client tools run HERE in the browser; handlers must return a STRING
    clientTools: {
      get_price_benchmark: async ({ category, region }) => {
        const r = await fetch("/tools/get_price_benchmark", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ category, region }),
        });
        return JSON.stringify(await r.json());
      },
      log_quote: async (params) => {
        const r = await fetch("/tools/log_quote", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ...params, job_id: jobId }),
        });
        return JSON.stringify(await r.json());
      },
    },

    onMessage: (m) => {
      // m.source: "ai" | "user"; m.message: text
      if (m.message) turns.push({ speaker: m.source === "ai" ? "agent" : "vendor", text: m.message });
    },
    onDisconnect: async () => {
      // no post-call webhook needed — send the client-captured transcript to your backend
      await fetch("/api/live-call/transcript", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ call_id: ctx.call_id, turns }),
      });
    },
    onError: (e) => console.error("session error", e),
  });

  return conversation; // conversation.endSession() to hang up
}
