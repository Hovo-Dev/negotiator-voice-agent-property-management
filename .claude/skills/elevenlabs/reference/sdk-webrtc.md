# SDKs, WebRTC & WebSocket

Packages: `@elevenlabs/client` (vanilla JS/TS) and `@elevenlabs/react` (React hook).
Python: `elevenlabs` SDK for server-side (tokens, TTS/STT, agent management).

## Two connection types — don't cross them
- **WebRTC** (voice, recommended for agents): auth with a **conversation token**.
  `GET /v1/convai/conversation/token?agent_id=…` (server, `xi-api-key`) → `{ token }`.
- **WebSocket** (text-only, or lower-level): auth with a **signed URL**.
  `GET /v1/convai/conversation/get-signed-url?agent_id=…` (server) → `{ signed_url }`.

The SDK infers the type from the mode; voice → WebRTC. Pass `connectionType: "webrtc"`
explicitly to be safe. **Never** fetch these from the browser with the API key — mint them
on your server and hand the client the short-lived token/URL.

## startSession (vanilla JS)
```js
import { Conversation } from "@elevenlabs/client";

const conversation = await Conversation.startSession({
  // ---- auth (choose one) ----
  conversationToken,              // WebRTC
  // signedUrl,                    // WebSocket
  // agentId,                      // only for public agents, no auth

  connectionType: "webrtc",
  dynamicVariables: { job_id: "…", phase: "leverage", best_prior_quote_total: 677 },

  clientTools: {                  // see tools.md — handlers return strings
    log_quote: async (p) => JSON.stringify(await postQuote(p)),
  },

  // ---- lifecycle callbacks ----
  onConnect:   () => {},
  onDisconnect: () => {},         // fires on hang-up — resolve your flow here
  onMessage:   (m) => {           // m.source is "ai" | "user"; m.message is the text
    render(m.source === "ai" ? "agent" : "user", m.message);
  },
  onError:     (err) => console.error(err),
  onModeChange: (mode) => {},     // speaking / listening
});

// later:
await conversation.endSession();
```

Notes:
- The browser prompts for **microphone** permission (getUserMedia) on start.
- Collect the transcript from `onMessage` if you want it client-side (no post-call webhook).
- To run several calls sequentially, `await` a promise that resolves in `onDisconnect`,
  then start the next session.

## React
```jsx
import { useConversation } from "@elevenlabs/react";
const conversation = useConversation({ onMessage, clientTools });
await conversation.startSession({ conversationToken, connectionType: "webrtc", dynamicVariables });
```

## Embed widget (lowest-code)
Drop-in custom element for a public agent:
```html
<elevenlabs-convai agent-id="agent_…"></elevenlabs-convai>
<script src="https://unpkg.com/@elevenlabs/convai-widget-embed" async></script>
```
To inject client tools with the widget, listen for the `elevenlabs-convai:call` event and
attach your handlers. For full control (dynamic variables per call, sequencing), prefer the
SDK `startSession` path above.

Docs: https://elevenlabs.io/docs/agents-platform/libraries
