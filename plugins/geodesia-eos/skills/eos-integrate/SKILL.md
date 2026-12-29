---
name: eos-integrate
description: Write code that uses the Geodesia EOS API, or build an MCP server, agent tool, gateway or plugin on top of it. Use when the user wants EOS inside their own application, RAG pipeline, agent or MCP server, or asks about its HTTP routes, fields, roles and errors. To check one answer in this chat use eos-verify.
---

# Build on Geodesia EOS

EOS is an HTTP service on the user's server: JSON in, JSON out, one key in `Authorization: Bearer`. All routes, fields and errors are in [references/api.md](references/api.md): read it before you write a call, and do not invent fields. EOS refuses the ones it does not know.

## First, look for what exists

There are ready integrations for Dify, RAGFlow, Langflow, LangChain and LangGraph, LlamaIndex, Haystack, Open WebUI, n8n and Microsoft: https://github.com/geodesia-ai. For an MCP client, the server of this repository already has the calls you need. Write new code only when none of them fits.

## The shape of every integration

1. Retrieve the passages.
2. Optional: `POST /v2/before-answer`, or `POST /v2/evaluate` without `answer`. Enough passages? Hidden instructions?
3. The model writes.
4. `POST /v2/evaluate` with `question`, `documents`, `answer`.
5. The rule for delivery, all of it, nothing less:
   ```python
   r = reply["recommendation"]
   ok = (r["action"] == "ACCEPT" and r["status"] == "OK" and r["flagged"] is False
         and r.get("deliverable") is True and r.get("not_deliverable") == [])
   ```
6. Not `ok` and `REGENERATE`: one rewrite with the wrong sentences, then the same check with the same `case_id` and `round` + 1.
7. Still not `ok`: the safe answer (`remediation.safe_answer.text`), or a clear *not verified*.

## Rules that keep it honest

- **It fails closed.** No reply, time-out, error, unreadable JSON, an action you do not know: `NOT_VERIFIED`. Never "verified" by default.
- Copy the outcome of EOS. No thresholds of yours, no second judge.
- Send the passages the model really saw, with `title`, and `as_of` with the day of the question.
- Time-out: 100 seconds. On 429 and 503 wait and try again inside that time.
- The key comes from the environment or a secret store. Never in the code, in a log, in an error, in a browser. Do not follow redirects with it.
- An application needs the `application` key. Keep the reviewer and administrator keys out of it.
- At most 64 passages in a request, 32 items in a batch.

## A minimal client

```python
import os, requests

def check(question, documents, answer, case_id=None, round=0):
    body = {"question": question, "documents": documents, "answer": answer, "round": round}
    if case_id: body["case_id"] = case_id
    try:
        r = requests.post(os.environ["EOS_URL"] + "/v2/evaluate", json=body, timeout=100, allow_redirects=False,
                          headers={"Authorization": "Bearer " + os.environ["EOS_API_KEY"]})
        if r.status_code != 200: return False, "NOT_VERIFIED", {}
        d = r.json(); rec = d["recommendation"]
    except (requests.RequestException, ValueError, KeyError, TypeError):
        return False, "NOT_VERIFIED", {}
    ok = (rec.get("action") == "ACCEPT" and rec.get("status") == "OK" and rec.get("flagged") is False
          and rec.get("deliverable") is True and rec.get("not_deliverable") == [])
    return ok, rec.get("action"), d
```

## An MCP server of your own

Start from [the server of this repository](https://github.com/geodesia-ai/geodesia-eos-mcp/blob/main/plugins/geodesia-eos/server/eos_mcp.py): one Python file, no packages. The table `TOOLS` holds every call. To write another one:

- **Few tools, named by what the user wants**: `check_answer`, not `post_v2_evaluate`. Say in the description *when* to call it.
- **Settings**: `EOS_URL` and `EOS_API_KEY` from the environment or a file with mode 600. Never as arguments of a tool: the model would see the key.
- **Errors are results** with `isError: true` and `NOT_VERIFIED` in the text, so that the model cannot take silence for a yes.
- **Give the shorter reply by default**: outcome, sentences, what is missing, `evaluation_id`. The whole one on request.
- **Annotations**: `readOnlyHint` and `destructiveHint` on each tool. Deletions behind an explicit confirmation and another key.
- **stdio** for one user. For many users over HTTP: HTTPS, a login of your own, the EOS key only on the server, and one `application` for each group of people who may see the same documents.

## Test it

Always these cases, against the real EOS where you can:

1. A true answer is accepted.
2. The same answer with one wrong number is stopped.
3. EOS off: the outcome is `NOT_VERIFIED` and the user sees it.
4. A wrong key: `invalid_api_key`, and the key is in no log.
5. 429, then a good reply.
6. An unknown action in the reply: treated as `REVIEW`.
