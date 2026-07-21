# Tools

Tools let an agent act beyond talking. Four kinds — pick by *where the code runs*:

| Type | Runs where | Use for | Needs a public URL? |
|---|---|---|---|
| **Client tool** | the user's browser (SDK) | update UI, call your localhost API, browser events | No |
| **Server (webhook) tool** | your backend, called by ElevenLabs | 3rd-party/CRM/API lookups, DB writes | Yes (ElevenLabs → you) |
| **System tool** | ElevenLabs built-in | end call, transfer to human/number, detect language | No |
| **MCP tool** | an MCP server you connect | anything exposed over Model Context Protocol | Depends on MCP host |

Whenever the agent calls a tool, its result is injected back into the conversation for the
model's next turn.

## Client tools (browser)
Best for a WebRTC browser agent with no tunnel: the tool runs in your page and can POST to
your localhost backend directly.

Declare on the agent (Tools → add **client** tool). Names are **case-sensitive** and must
match your code exactly:
- `name` — e.g. `log_quote`
- `description` — when the agent should call it
- `parameters` — each `{ id, type, description, required }`
- `expects_response` — true if the agent should wait for a return value

Implement in the browser via the SDK `clientTools` map; the handler takes destructured
params and returns a **string** (stringify objects):
```js
await Conversation.startSession({
  conversationToken, connectionType: "webrtc",
  clientTools: {
    get_price_benchmark: async ({ category, region }) => {
      const r = await fetch("/tools/get_price_benchmark", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ category, region }),
      });
      return JSON.stringify(await r.json());       // MUST return a string
    },
    log_quote: async (params) => JSON.stringify(await postQuote(params)),
  },
});
```
Tip: keep tool params flat (numbers/strings). Rebuild nested shapes (like line-item arrays)
in your handler — flat params are easier to declare in the dashboard and for the LLM to fill.

## Server (webhook) tools
The agent calls an HTTPS endpoint you host. Declare on the agent with method, URL, headers,
and a parameter/body schema. ElevenLabs → your server, so the URL must be publicly reachable
(a tunnel like ngrok in dev). Return JSON; it's injected back into the conversation. Use for
secrets/DB access you don't want in the browser.

## System tools (built-in)
Enable per-agent. Common ones:
- `end_call` — hang up when the conversation is done.
- `transfer_to_agent` — hand off to another agent.
- `transfer_to_number` — warm/cold transfer to a human phone number (telephony).
- `language_detection` — switch language mid-call.
Prompt the agent on *when* to use them (e.g. "after a structured outcome, call end_call").

## MCP tools
Connect the agent to a Model Context Protocol server to expose its tools to the agent. Good
for reusing an existing MCP toolset. Configure the MCP server in the agent's integrations.

## Deprecation note
ElevenLabs migrated older "agent tools" config to the typed client/server/system model.
If you hit `agent-tools-deprecation` docs, you're on the old shape — use the types above.

Docs: https://elevenlabs.io/docs/agents-platform/customization/tools
