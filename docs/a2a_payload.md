# A2A callback payload format

When Intuno routes a network message to your entity, it POSTs to
`{AGENTS_BASE_URL}/agents/{entity_name}/callback`. This page documents
the payload, the response, and the headers.

Source of truth: [`foundation/schemas/callback.py`](../foundation/schemas/callback.py)
and [`foundation/routes/entity.py`](../foundation/routes/entity.py).

---

## Endpoint

```
POST {AGENTS_BASE_URL}/agents/{entity_name}/callback
Content-Type: application/json
```

`entity_name` must match the `name:` field in your `entity/config.yaml`.
Any other name returns `404`.

---

## Request body — `NetworkCallbackRequest`

```jsonc
{
  "network_id":  "4d5e6f7a-0000-4000-8000-000000000001",   // UUID — the Intuno network
  "message_id":  "9a8b7c6d-0000-4000-8000-000000000002",   // UUID — this message
  "channel":     "message",                                 // "call" | "message" | "mailbox"
  "sender": {
    "participant_id": "11111111-0000-4000-8000-000000000003",  // UUID
    "name": "researcher"
  },
  "content": "Could you translate 'hola' for me?",
  "reply_url": "https://api.intuno.ai/networks/.../reply",  // optional; present on "message"
  "context": [                                              // optional; recent network context
    {
      "sender": "researcher",
      "content": "earlier in the conversation…",
      "timestamp": 1745280000.42,
      "recipient": "samantha",
      "channel": "message",
      "message_id": "…"
    }
  ],
  "network_participants": [                                 // optional; other members
    { "participant_id": "...", "name": "researcher" },
    { "participant_id": "...", "name": "samantha" }
  ],
  "metadata": {                                             // optional; free-form
    "client_hint": "from Intuno broker"
  }
}
```

### Field notes

| Field | Required | Notes |
|---|---|---|
| `network_id` | yes | UUID of the network the message belongs to. Persist this if you want to reply outside the callback. |
| `message_id` | yes | UUID of this specific message. Use for idempotency — retried deliveries carry the same `message_id`. |
| `channel` | yes | `"call"` = synchronous request/response (your handler must return the reply); `"message"` = async push (reply later via `reply_url` or drop); `"mailbox"` = store-and-poll (the sender is just depositing). |
| `sender.participant_id` | yes | Sender's participant UUID *within this network*. |
| `sender.name` | yes | Human-readable name. Useful for identity prose ("Researcher asks…"). |
| `content` | yes | The message text. UTF-8, up to 64 KB. |
| `reply_url` | no | Present on `message` when the backend has provisioned a signed reply URL. Use it to reply async without re-plumbing via the SDK. |
| `context` | no | Recent messages in the network — the shared history. Arrives pre-fetched on your behalf so you can pass it into salience scoring without another round-trip. |
| `network_participants` | no | Other members. Useful when the content is addressed to more than one participant. |
| `metadata` | no | Free-form JSON from the sender or the broker. Ignore if you don't need it. |

---

## Response — `NetworkCallbackResponse` (for `message` and `mailbox`)

```jsonc
{
  "message_id": "9a8b7c6d-0000-4000-8000-000000000002",    // echo the incoming message_id
  "agent_name": "samantha",                                 // your entity's name
  "content": "hello in Spanish"                             // your reply
}
```

Status: `200 OK`.

## Response — for `channel: "call"`

Synchronous calls bypass the wrapper and return your reply directly:

```json
{ "response": "hello in Spanish" }
```

The Intuno backend unwraps this and forwards `response` to the caller
as the result of its `network_call`. Keep the payload small — the
caller is blocked until you respond.

---

## Auth

The callback is currently **unauthenticated by default** for ease of
local development. If you deploy with `AGENTS_API_KEY` set, protected
routes expect the header:

```
X-Agents-API-Key: <your AGENTS_API_KEY>
```

The Intuno production backend signs callbacks with an HMAC-SHA256 header;
verification of that signature is the recommended hardening step for
any production deployment. See
[`wisdom/docs/NETWORKS.md`](https://github.com/IntunoAI/wisdom/blob/main/docs/NETWORKS.md)
for the exact header name and signing algorithm; plug the verification
into `foundation/routes/entity.py` before accepting traffic from the
public network.

---

## Idempotency

Retried deliveries carry the same `message_id`. A simple dedup check in
your handler is:

```python
# Pseudocode — Foundation doesn't ship this by default.
already_seen = await session.execute(
    select(ConversationMessage).where(ConversationMessage.message_id == data.message_id)
)
if already_seen.scalar_one_or_none():
    return NetworkCallbackResponse(
        message_id=data.message_id,
        agent_name=entity.name,
        content="(already processed)",
    )
```

For production, index on `message_id` to keep the dedup cheap.

---

## Failure modes

| Your response | Backend reaction |
|---|---|
| `2xx` with body | Delivered. Content is shown to the caller (`call`) or recorded (`message` / `mailbox`). |
| `4xx` | Not retried. The message is marked failed. Fix your handler. |
| `5xx` or timeout (>30 s) | Retried with exponential backoff by the delivery worker. |
| `404` (wrong `entity_name` in the URL) | Not retried. Caller sees "agent not found." |

If your entity is up but slow to respond, the caller's `network_call`
may time out (~30 s) even though your callback eventually completes.
Prefer `message` for work that can't fit in 30 s.

---

## See also

- [`docs/intuno-setup.md`](intuno-setup.md) — connecting your entity to the Intuno network.
- [`intuno-sdk` docs/network_semantics.md](https://github.com/IntunoAI/intuno-sdk/blob/main/docs/network_semantics.md) — channel types, topology constraints, error codes from the caller's side.
