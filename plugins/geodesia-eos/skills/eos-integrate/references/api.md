# Geodesia EOS HTTP API

`Authorization: Bearer eos_...` on every route. JSON. Unknown fields are refused (400 `unknown_field`). The operator can switch on `GET /v2/openapi.json`, the full contract of the installed version.

## Keys

| Key | Can do |
|---|---|
| application | checks, load and read documents, read evaluations and receipts |
| reviewer | read, and decide on proposals |
| administrator | read, undo and delete |

A fourth role, calibration, is not in the keys of the standard installation.

## Checks

| Route | Body |
|---|---|
| `POST /v2/evaluate` | `question` and `documents`, plus `answer` (check of an answer), or nothing else (check of the context) |
| `POST /v2/evaluate/batch` | `items` (up to 32, each like an evaluate), `shared`. The reply is a stream (SSE): `{index, status, body}` for each item, in the order they finish |
| `POST /v2/before-answer` | `question`, `passages`, `system_prompt`, `language`, `options` |
| `POST /v1/correct-prompt` | `prompt_template` with `{{CONTEXT}}` once, `context` (list of `{text, title}`), `answer` |
| `POST /v2/online/check` | at least one of `answer`, `statements`, `references`; `question`, `language`, `max_statements`, `max_seconds`. Off unless the operator switches it on |
| `POST /v2/feedback` | `evaluation_id` or `receipt_id`, `kind`, and its fields |

### `POST /v2/evaluate`

| Field | Meaning |
|---|---|
| `question` | The question of the user. Up to 50,000 characters |
| `documents` | Strings, or `{text, title, label, valid_from, valid_to, source: {id, version, published_at, ...}}` |
| `answer` | The answer as the user would read it |
| `action` | Reserved. To check the values of an action, write them as sentences in `answer` |
| `case_id`, `round`, `max_rounds` | The same case for the rewrites. `round` starts from 0 |
| `as_of` | Day of the question, `YYYY-MM-DD` |
| `reading` | `depth: standard / deep`, `named_source: off / on / documents / graph`, `named_article`, `question_scope`, `source_order`: `on / off` |
| `modules` | For each check `auto`, `on`, `off`: sufficiency, groundedness, completeness, integrity, authority, temporal, scope, robustness, logical, agentic, queries, prompt_correction |
| `strictness` | `standard`, `strict` |
| `on_insufficient` | `abstain`, `answer_with_gap` |
| `policy` | Name of a policy of the operator, or an object |
| `knowledge` | `{application, mode: "private_stateful"}`: use the documents and the memory of that space |
| `receipt` | `{return, store, retain_inputs}` |
| `output` | `{evidence, verification, detail: "full"}` |
| `budget` | `{latency_ms, max_readings, max_queries}` |
| `metadata` | `{jurisdiction, population, version, domain, conditions}` |

Reply, the parts to read:

| Field | Meaning |
|---|---|
| `recommendation.action` | `ACCEPT`, `RETRIEVE`, `REGENERATE`, `VERIFY`, `REVIEW`, `ABSTAIN` |
| `recommendation.status`, `.flagged`, `.deliverable`, `.not_deliverable`, `.reason` | See the rule for delivery in the skill |
| `sentences[]` | `text`, `status` (`verified`, `blocked`, `unverified`), `cause` (`contradicts_context`, `not_in_context`, `row_of_another_value`, `row_not_unique`, ...), `support`, `citations`, `suggestion`. With the two causes about rows, `limit_check` has `value`, `message` and, when known, `row`: the row of the table that applies. From EOS 1.15.5 |
| `sufficiency` | `status`, `score`, `missing_facts` |
| `question_parts.parts[]` | Parts of the question, with `state`: `answered`, `unanswered`, `not_in_sources` |
| `remediation` | `queries[].text` (searches to run), `safe_answer.text` |
| `evaluation_id`, `case_id`, `next_round`, `rounds_left`, `receipt` | For the next steps |

### `kind` of a feedback

| Kind | Fields |
|---|---|
| `regeneration_outcome` | `accepted_by_client` |
| `action_outcome` | `executed`, `observation` |
| `retrieval_outcome` | `queries: [{index, resolved}]` |
| `judgement` | `label: correct / incorrect / unknown`, `judge`, `protocol`, `sentence_labels`. Needs the calibration role |

## Evaluations and receipts

| Route | Meaning |
|---|---|
| `GET /v2/evaluations/{id}` | A stored evaluation and its status today |
| `POST /v2/evaluations/{id}/reassess` | The same case, today. The body holds the same inputs when EOS did not keep them |
| `DELETE /v2/evaluations?application=&before=` | Administrator |
| `GET /v2/assurance/{id}` | Receipt, chain, recalls. `eval_...` or `sha256:...` |
| `POST /v2/assurance/verify` | Body: the receipt. Is it whole and signed |

## Documents and knowledge

`application` is needed in all of them: 1 to 64 characters among `a-z 0-9 . _ -`.

| Route | Meaning |
|---|---|
| `PUT /v2/knowledge/documents` | `documents[]`: `id`, `title`, `names`, `passages` (up to 2,000 in a call), `original: {kind: pdf / html / markdown / text, content}` (base64 for a pdf), `append`, `complete`, `revision`, `active` |
| `GET /v2/knowledge/documents` | List |
| `GET /v2/knowledge/documents/tables?id=` | Tables of a document |
| `POST /v2/knowledge/facts` | `statements` (up to 20), `question`, `documents`, `as_of`, `limit`. A search |
| `GET /v2/knowledge/conflicts` | `status: open / resolved / dismissed` |
| `GET /v2/knowledge/proposals`, `/proposals/{id}` | `status`, `risk` |
| `POST /v2/knowledge/proposals/{id}/review` | Reviewer. `decision: APPROVE / REJECT / REQUEST_CHANGES / REQUEST_EVIDENCE / DEFER / ESCALATE`, `reviewer: {kind, id, model}`, `rationale`, `application` |
| `GET /v2/knowledge/debt` | `window`, `budget`. Reviews to do |
| `GET /v2/knowledge/recalls` | `since`, `status`. Past answers touched by a change |
| `GET /v2/knowledge/commits` | `since`. History |
| `POST /v2/knowledge/revert` | Administrator. `mode: restore / invert`, `commit`, `rationale` |
| `DELETE /v2/knowledge?source=` | Administrator |

Lists take `limit` (1 to 200) and `cursor` (`next_cursor` of the page before).

## Service

| Route | Meaning |
|---|---|
| `GET /ready` | 200 when EOS can check. No key |
| `GET /v2/capabilities` | Checks, limits, policies, and in the free month `plan.chats_left` |
| `POST /v2/calibration`, `GET /v2/calibration/certificates` | Calibration role |

## Errors

`{"error": {"code", "message", "param", "retryable", "request_id"}}`

| Status | Codes |
|---|---|
| 400 | `unknown_field`, `invalid_request`, `module_not_available` |
| 401 | `invalid_api_key` |
| 402 | `free_limit_reached`: the chats of the free month for today are used, until 00:00 UTC |
| 403 | `scope_not_allowed` |
| 409 | `store_disabled`, `input_hash_mismatch` |
| 413 | `body_too_large`, `question_too_long`, `too_many_passages` |
| 429 | `rate_limited`: wait and try again |
| 503 | `not_ready`, `reader_down`, `engine_busy`: wait and try again |

Send `Idempotency-Key` on calls that write: the same key and body give the same reply for 24 hours. `X-Request-Id` comes back in the reply.
