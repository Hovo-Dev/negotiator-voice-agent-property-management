# Knowledge base & RAG

Give an agent domain knowledge (SOPs, product docs, policies) so it answers from *your*
content, not just its pre-trained data.

## Adding documents (three sources)
- **File** — PDF, TXT, DOCX, HTML, EPUB. Limit ~**21 MB per file**.
- **URL** — import a docs/product page. (Auto-scraping of linked pages + continuous refresh
  were "coming soon" as of writing — treat imports as point-in-time.)
- **Text** — paste custom content directly.

Non-enterprise account cap: **~20 MB or 300k characters** total. Enterprise is higher.

Python SDK helpers: `create_from_file`, `create_from_url`, `create_from_text` (each returns
a document with `id`, `name`, `type`). Also creatable in the dashboard and via the CLI.

## Attaching to an agent
Documents are referenced under the agent's
`conversation_config.agent.prompt.knowledge_base` as a list of `{ type, name, id }`. Attach
in the dashboard (Agent → Knowledge base) or by updating the agent config via API/CLI.

## RAG
For larger knowledge bases, enable **RAG** so the agent retrieves only the relevant chunks
per turn (instead of stuffing everything into context) — lower latency and cost, better
grounding. Toggle it in the agent's knowledge-base settings. Keep documents clean and
well-structured (headings, short sections) for good retrieval.

## When to use KB vs tools vs prompt
- Small, static facts → put them in the **system prompt**.
- Larger reference material the agent should quote → **knowledge base (+ RAG)**.
- Live/changing data (inventory, prices, account state) → a **server tool** that queries it
  at call time, not the KB.

Docs: https://elevenlabs.io/docs/agents-platform/customization/knowledge-base
