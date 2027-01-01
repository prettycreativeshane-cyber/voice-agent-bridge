![Voice Agent Bridge — Sleepy Hollow open tools](docs/banner.svg)

# Voice Agent Bridge

A tiny, provider-independent reference for turning voice-agent tool intents into safe, reviewable actions. Built entirely with Python's standard library. No account, API key, model, voice provider, or network connection is required.

A voice model can be good at understanding what somebody asks for. It should not automatically be trusted to decide what a business system may do. This project demonstrates that separation using fictional business hours and a local note.

> **Reference implementation, not production security.** Nothing here calls a person, sends a message, accesses a CRM, charges a card, or writes to an external system. The review gate is a local control-flow example, not human authentication. Do not expose this CLI as a public service or wire its confirmation path to a model.

## Try it

Requires Python 3.10 or newer. No installation or external packages:

```sh
python3 -m voice_agent_bridge --demo
python3 -m unittest discover -s tests -v
python3 -m voice_agent_bridge < examples/read-intent.jsonl
```

The demo emits four JSON Lines records: a completed read, a pending review, a **scripted synthetic approval** and the idempotent replay of that approval. The process exits afterward, erasing its in-memory state.

The real entry point is a bounded local JSON Lines driver:

```sh
python3 -m voice_agent_bridge
```

Paste a line (fictional data only):

```json
{"type":"intent","request_id":"demo-read-01","action":"lookup_demo_hours","arguments":{"department":"studio"}}
```

A read immediately returns a synthetic result. An exact replay with the same request ID returns the prior result with `replayed: true`. Reusing that ID with different arguments is rejected, even if the earlier request was denied.

### Demonstrate the confirmation boundary

Paste the following intent in the same running process:

```json
{"type":"intent","request_id":"demo-note-01","action":"save_demo_note","arguments":{"topic":"training","text":"Fictional practice note"}}
```

The bridge returns a `confirmation_required` record containing the exact action and arguments, request ID and a randomly generated `review_id`. Nothing gets saved yet. As the **local demo operator**, inspect the preview, then paste a separate confirmation message using the actual returned review ID:

```json
{"type":"confirmation","request_id":"demo-note-01","review_id":"REPLACE_WITH_THE_RETURNED_REVIEW_ID","decision":"approve"}
```

The note is saved only in memory. Repeating the exact confirmation returns the prior result and does not save a second note. Choose `"deny"` to close the review without saving anything. A mismatched ID, different decision after resolution, unknown action, invalid argument, extra field, or malformed JSON is rejected. Exit with EOF (Ctrl-D on most terminals).

Use `Bridge.submit(intent)` as the hypothetical untrusted tool channel. `Bridge.confirm(review)` is a **different** interface for a trusted host. `Bridge.process(message)` and the CLI combine both to make local testing easy; that is explicitly not a production authorization boundary.

## Policy and flow

```text
Untrusted transcript/model output
            |
            v
 Validate strict structured intent
            |
    allowlist + exact argument schema
            |
    reserve request ID / compare fingerprint
       /                     \
 read-only                local mutation
   |                           |
 execute                  preview exact intent
   |                           |
   |                      separate review gate
   |                      /                  \
   |                    deny               approve
   |                      |                    |
   |                 terminal state        execute once
   |                      |                    |
   +----------------------+--------------------+
                          |
                store result or hold on error
```

| Action | Required arguments | Confirmation | Effect |
| --- | --- | --- | --- |
| `lookup_demo_hours` | `department`: `studio` or `support` | No | Return fictional hours |
| `save_demo_note` | `topic`: 1–40 printable characters; `text`: 1–160 printable characters | Explicit approve or deny | Append one fictional note to process memory |

Request IDs are 8–64 ASCII letters, digits, `_` or `-`. They identify a request, **not** a caller. Duplicate object keys, malformed UTF-8/JSON, nonfinite numbers, unknown keys and extra arguments are rejected. Each input line is limited to 4,096 bytes including its newline. The request store defaults to 256 total intents in a process (configurable from 1 to 1,024); it rejects new intents at capacity instead of silently evicting previous request IDs. A lock serializes reserve/confirm/execute/result operations within this process. A caller cannot supply confirmation through an intent field. Results contain `replayed` to distinguish an exact replay. Unexpected handler exceptions are held, not silently retried.

## What a real deployment would still need

- Authenticate callers and operators independently; isolate tenant and session identity; verify that an operator is allowed to approve that exact proposed action. A model must not hold the confirmation capability.
- Durable transactional request/replay and outcome storage, bounded review expiry, crash recovery and provider-side idempotency or reconciliation. Process memory is lost at exit and does not deduplicate across machines or restarts.
- Per-action permissions and independently verified system IDs; separately approved integrations; transport security, rate limiting, timeouts, auditing and abuse monitoring.
- Data minimization, privacy/consent, retention/deletion, secret management, appropriate legal compliance, and human review of actions affecting people, money, communications or records.

A local review ID is an opaque correlation value, **not a credential, signature, CSRF defense or proof of identity**. This project shows a policy pattern, not a production-ready certification or a claim that an automated system is safe.

See [SECURITY.md](SECURITY.md), [CONTRIBUTING.md](CONTRIBUTING.md) and [CHANGELOG.md](CHANGELOG.md). MIT licensed.


Part of the [Sleepy Hollow OS](https://github.com/prettycreativeshane-cyber/sleepy-hollow-os) open tools collection. Build systems you own.
