#!/usr/bin/env python3
"""Geodesia EOS as an MCP server. One file, Python 3.9 or newer, no packages to install.

  eos_mcp.py            the server (stdio): Claude Code, Codex and the other clients start it
  eos_mcp.py setup      asks the address and the key of your EOS, tries them, saves them and connects Claude Code and Codex
  eos_mcp.py check      tries the saved settings with one true and one false answer
  eos_mcp.py remove     takes the settings and the connections away

Settings: the environment (EOS_URL, EOS_API_KEY, EOS_APPLICATION, EOS_REVIEW_KEY, EOS_ADMIN_KEY, EOS_CALIBRATION_KEY, EOS_FILES_DIR, EOS_TIMEOUT), then ~/.config/geodesia-eos/config.json.
EOS alone judges. When it does not answer the outcome is NOT_VERIFIED, never "verified". The only network calls are to your EOS."""
import base64, getpass, ipaddress, json, os, re, shutil, subprocess, sys, threading, time, urllib.error, urllib.parse, urllib.request, uuid
from datetime import datetime, timezone
from pathlib import Path

VERSION = "0.1.0"
NAME = "geodesia-eos"
CONFIG = Path(os.environ.get("EOS_CONFIG") or Path.home() / ".config/geodesia-eos/config.json")
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
ACTIONS = ("ACCEPT", "RETRIEVE", "REGENERATE", "VERIFY", "REVIEW", "ABSTAIN")
FILES = {".pdf": "pdf", ".html": "html", ".htm": "html", ".md": "markdown", ".markdown": "markdown", ".txt": "text"}
KEYS = {"use": "EOS_API_KEY", "review": "EOS_REVIEW_KEY", "admin": "EOS_ADMIN_KEY", "calibration": "EOS_CALIBRATION_KEY"}


# ---- settings
def saved():
    try: d = json.loads(CONFIG.read_text())
    except (OSError, ValueError): return {}
    return d if isinstance(d, dict) else {}


def setting(name, default=""):
    v = os.environ.get(name, "").strip()
    if not v or v.startswith("${"): v = str(saved().get(name) or "").strip()      # "${...}": an option of the plugin that was left empty
    return v or default


def address(u):
    u = u.strip().rstrip("/"); return u if "://" in u or not u else "http://" + u


def local(host):
    try: return host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError: return False


# ---- EOS
class EosError(Exception):
    def __init__(self, code, message, field=""): super().__init__(message); self.code, self.message, self.field = code, message, field


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a): return None      # the key goes only to the address you gave


def call(method, path, body=None, params=None, key="use", url=None, secret=None, seconds=None):
    """One call to EOS -> the JSON reply (a list for a stream). Raises EosError."""
    url = address(url or setting("EOS_URL")); secret = secret or setting(KEYS[key])
    if not re.match(r"https?://[^/\s@?#]+(/[^\s?#]*)?$", url): raise EosError("not_configured", "the address of EOS is missing or not valid: run the setup")
    if not secret: raise EosError("not_configured", "the key is missing: run the setup" if key == "use" else f"this call needs a {key} key ({KEYS[key]}), which is not set")
    if not re.fullmatch(r"[\x21-\x7e]+", secret): raise EosError("not_configured", "the key holds characters that a key cannot have")
    q = urllib.parse.urlencode({k: v for k, v in (params or {}).items() if v not in (None, "")})
    head = {"Authorization": "Bearer " + secret, "X-Request-Id": "mcp-" + uuid.uuid4().hex, "User-Agent": "geodesia-eos-mcp/" + VERSION, "Content-Type": "application/json"}
    if method != "GET" and path not in ("/v2/evaluate/batch",): head["Idempotency-Key"] = uuid.uuid4().hex
    open_ = urllib.request.build_opener(NoRedirect, *([urllib.request.ProxyHandler({})] if local(urllib.parse.urlsplit(url).hostname or "") else [])).open
    try: limit = float(seconds or setting("EOS_TIMEOUT", "100"))
    except ValueError: limit = 100.0
    end, n = time.monotonic() + limit, 0
    while True:
        n += 1
        try:
            with open_(urllib.request.Request(url + path + ("?" + q if q else ""), None if body is None else json.dumps(body).encode(), head, method=method), timeout=max(1, end - time.monotonic())) as r:
                raw = r.read().decode("utf-8", "replace")
                if "text/event-stream" in (r.headers.get("Content-Type") or ""): return [json.loads(x[5:]) for x in raw.splitlines() if x.startswith("data:") and x[5:].strip().startswith("{")]
                try: return json.loads(raw) if raw.strip() else {}
                except ValueError: raise EosError("eos_malformed", "EOS sent an unreadable reply") from None
        except urllib.error.HTTPError as e:
            try: x = json.loads(e.read().decode("utf-8", "replace")).get("error") or {}
            except (ValueError, AttributeError): x = {}
            x = x if isinstance(x, dict) else {}; code, msg = str(x.get("code") or f"http_{e.code}"), str(x.get("message") or f"EOS replied with code {e.code}").replace(secret, "***")
            if e.code not in (429, 503) or code == "free_limit_reached" or time.monotonic() + n > end: raise EosError(code, msg, str(x.get("param") or "")) from None
            time.sleep(n)                            # EOS is full: wait for a seat
        except (TimeoutError, OSError) as e:
            why = getattr(e, "reason", e)
            if isinstance(why, TimeoutError): raise EosError("eos_timeout", "EOS did not reply in time") from None
            raise EosError("eos_unreachable", f"EOS cannot be reached at {url} ({type(why).__name__})") from None


# ---- what the tools do
def app(a): return a.get("application") or setting("EOS_APPLICATION", "default")
def today(): return datetime.now(timezone.utc).date().isoformat()
def pick(a, *names): return {k: a[k] for k in names if a.get(k) is not None}
def lst(x): return x if isinstance(x, list) else []
def dic(x): return x if isinstance(x, dict) else {}


def evaluate(a, extra):
    if not lst(a.get("documents")): raise EosError("no_documents", "there are no documents: without sources there is nothing to check against")
    b = {"question": a["question"], "documents": a["documents"], "as_of": a.get("as_of") or today(), "round": a.get("round", 0), "output": {"detail": "full", "evidence": True},
         "knowledge": {"application": app(a), "mode": "private_stateful"}, "receipt": {"return": True, "store": True}, **pick(a, "case_id"), **extra, **dic(a.get("advanced"))}
    off = []
    while True:                                      # an option that this EOS does not have is dropped and said, never in silence
        try: d = call("POST", "/v2/evaluate", b); break
        except EosError as e:
            part, k = e.field.split(".")[0], None
            if part == "reading" and "reading" in b: k = next((x for x in ("depth", "question_scope", "named_source") if x in b["reading"]), None); k and b["reading"].pop(k)
            elif e.code in ("module_not_available", "store_disabled"): k = next((x for x in ("receipt", "knowledge") if x in b and (part or x) == x), None); k and b.pop(k)
            if not k: raise
            off.append(k)
    if not isinstance(dic(d.get("recommendation")).get("action"), str): raise EosError("eos_malformed", "the evaluation does not have the expected shape")
    return d, off


def view(d, off):
    """What EOS said, shorter. Nothing is judged here."""
    r = d["recommendation"]; f, m = dic(d.get("sufficiency")), dic(d.get("remediation"))
    ok = r["action"] == "ACCEPT" and r.get("flagged") is False and r.get("status") == "OK" and r.get("deliverable") is True and r.get("not_deliverable", []) == []
    out = {"can_be_given_as_verified": ok, "action": r["action"] if r["action"] in ACTIONS else "REVIEW", "reason": r.get("reason"), "why_not": r.get("not_deliverable"),
           "sentences": [{k: s.get(k) for k in ("text", "status", "cause", "support", "citations", "suggestion", "limit_check") if s.get(k) not in (None, [], {})} for s in map(dic, lst(d.get("sentences")))],
           "context": {k: f.get(k) for k in ("status", "score")} if f else None, "missing": lst(f.get("missing_facts")), "searches_to_run": [q["text"] for q in map(dic, lst(m.get("queries"))) if q.get("text")],
           "question_parts": lst(dic(d.get("question_parts")).get("parts")), "safe_answer": dic(m.get("safe_answer")).get("text"), "options_not_available": off,
           "evaluation_id": d.get("evaluation_id"), "case_id": d.get("case_id"), "next_round": d.get("next_round"), "rounds_left": d.get("rounds_left"), "receipt_id": dic(d.get("receipt")).get("receipt_id")}
    return {k: v for k, v in out.items() if v not in (None, [], {}) or k in ("can_be_given_as_verified", "action")}


def judged(a, extra):
    d, off = evaluate(a, extra); return {**d, "options_not_available": off} if a.get("full") else view(d, off)


def check_answer(a): return judged(a, {"answer": a["answer"], **({} if a.get("suggest_searches") else {"modules": {"queries": "off"}}), "reading": {"named_source": "graph", "question_scope": "on", **({"depth": "deep"} if a.get("think_deeper") else {})}})


def check_context(a):
    d, off = evaluate(a, {}); v = d if a.get("full") else view(d, off); v.pop("can_be_given_as_verified", None)
    P = [{"id": i, **({"text": x} if isinstance(x, str) else {k: x[k] for k in ("text", "title", "label", "valid_from", "valid_to") if k in x})} for i, x in enumerate(a["documents"])]
    b = call("POST", "/v2/before-answer", {"question": a["question"], "passages": P, **pick(a, "system_prompt"), "options": {"injection_scan": True, "check_versions": True, "as_of": a.get("as_of") or today(), "max_seconds": 20, "clean_context": True, "completion_queries": False}})
    return {"enough": dic(d.get("sufficiency")).get("status") == "sufficient", **v, **({"context_checks": b} if a.get("full") else checked(b))}


def checked(b):
    """The checks on the context, shorter: the outcome of each, what was found when it is not ok, the passages to leave out."""
    P = {k: dic(x) for k, x in dic(b.get("properties")).items()}; bad = lambda x: [{k: e.get(k) for k in ("check", "passage", "excerpt", "detail") if e.get(k) is not None} for e in map(dic, lst(x.get("evidence"))) if e.get("severity") != "info"][:8]
    return {"context_checks": {k: x.get("outcome") if not bad(x) else {"outcome": x.get("outcome"), "found": bad(x)} for k, x in P.items()}, "hidden_instructions": any(str(dic(e).get("check")).startswith("injected_instruction") for x in P.values() for e in lst(x.get("evidence"))),
            "passages_to_leave_out": lst(dic(b.get("clean_context")).get("removed"))}


def folder():
    root = Path(setting("EOS_FILES_DIR") or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()).expanduser().resolve()
    if root in (Path(root.anchor), Path.home().resolve()): raise EosError("files_off", "files are read only from a project folder: start from one, or set EOS_FILES_DIR")
    return root


def original(path):
    root = folder(); p = (root / Path(path).expanduser()).resolve()
    if root not in p.parents or any(x.startswith(".") for x in p.relative_to(root).parts): raise EosError("file_not_allowed", f"{path} is outside {root}, or hidden")
    if p.suffix.lower() not in FILES: raise EosError("file_not_allowed", "the files can be " + ", ".join(FILES))
    if not p.is_file() or p.stat().st_size > 30_000_000: raise EosError("file_not_allowed", f"{path} is not here, or is over 30 MB")
    kind, raw = FILES[p.suffix.lower()], p.read_bytes()
    return p, {"kind": kind, "content": base64.b64encode(raw).decode() if kind == "pdf" else raw.decode("utf-8", "replace")}


def load_documents(a):
    docs = [dict(d) for d in lst(a.get("documents"))]
    for f in lst(a.get("files")):
        p, o = original(f); docs.append({"id": str(p.relative_to(folder())), "title": p.stem, "original": o})
    if not docs: raise EosError("no_documents", "give documents or files")
    return {"application": app(a), "loaded": [{"id": d.get("id"), "reply": call("PUT", "/v2/knowledge/documents", {"application": app(a), "documents": [d]})} for d in docs]}


def batch(a):
    E = call("POST", "/v2/evaluate/batch", {"items": a["items"], **pick(a, "shared")}, seconds=600); short = lambda e: {**e, "body": view(e["body"], [])} if "recommendation" in dic(e.get("body")) else e
    got = {e.get("index") for e in E}; return {"checked": len(E), "not_checked": [i for i in range(len(a["items"])) if i not in got], "items": sorted((e if a.get("full") else short(e) for e in E), key=lambda e: e.get("index", 0))}


def feedback(a):
    b = pick(a, "evaluation_id", "receipt_id", "kind", "label", "judge", "protocol", "sentence_labels", "queries", "accepted_by_client", "executed", "observation"); return call("POST", "/v2/feedback", b, key="calibration" if a["kind"] == "judgement" else "use")


def reassess(a):
    d = call("POST", f"/v2/evaluations/{seg(a['evaluation_id'])}/reassess", dic(a.get("inputs"))); return d if a.get("full") or "recommendation" not in d else {**view(d, []), **pick(d, "diff")}
def seg(x): return urllib.parse.quote(str(x), safe="")
def confirm(a):
    if a.get("confirm") is not True: raise EosError("not_confirmed", "this cannot be undone from here: ask the user, then call again with confirm true")


def deletes(path, *names):
    def run(a): confirm(a); return call("DELETE", path, params={"application": a["application"], **pick(a, *names)}, key="admin")
    return run


def revert(a): confirm(a); return call("POST", "/v2/knowledge/revert", pick(a, "application", "mode", "commit", "rationale"), key="admin")
def listed(path, *names, key="use"): return lambda a: call("GET", path, params={"application": app(a), **pick(a, *names)}, key=key)


def correct_prompt(a):
    m = re.sub(r"\[\[\s*CONTEXT\s*\]\]", "{{CONTEXT}}", a["prompt_template"])
    if m.count("{{CONTEXT}}") != 1: raise EosError("invalid_template", "the prompt must hold {{CONTEXT}} exactly once")
    return call("POST", "/v1/correct-prompt", {"prompt_template": m, "context": [{"text": x} if isinstance(x, str) else pick(x, "text", "title", "label") for x in a["documents"]], "answer": a["answer"]})


def status(a):
    c = call("GET", "/v2/capabilities", seconds=20)
    return {"ready": True, "address": address(setting("EOS_URL")), "application": app(a), "server": VERSION, **{k: c[k] for k in ("service", "versions", "licence", "plan", "modules", "limits", "policies") if k in c}}


# ---- the tools
S, B, I = {"type": "string"}, {"type": "boolean"}, {"type": "integer"}
def T(description, **k): return {"type": "string", "description": description, **k}
DAY = T("Day of the check, YYYY-MM-DD. Default today: a document that is over on that day does not count.")
APP = T("Name of the EOS knowledge space, a-z 0-9 . _ -. Default: the one of the setup.")
DOC = {"oneOf": [S, {"type": "object", "required": ["text"], "properties": {"text": S, "title": T("Always give it when you know it: EOS reads better with titles."), "label": T("Section, chapter or kind of document."), "valid_from": T("YYYY-MM-DD"), "valid_to": T("YYYY-MM-DD"),
       "source": {"type": "object", "properties": {"id": T("Your identifier of the document; the same one used in load_documents."), "version": S, "published_at": T("YYYY-MM-DD")}}}}]}
DOCS = {"type": "array", "minItems": 1, "maxItems": 64, "items": DOC, "description": "The passages to check against, word for word as they are in the sources. Never your own summary, and never the answer itself."}
Q = T("The question of the user, in full.")
FULL = {"type": "boolean", "description": "true = the whole reply of EOS, long. Default a shorter one."}
ADV = {"type": "object", "description": "Other fields of POST /v2/evaluate, sent as they are: policy, modules, risk, budget, strictness, on_insufficient, metadata, prompt."}
ROUND = {"case_id": T("From the check before, when this is a rewrite of the same answer."), "round": {"type": "integer", "minimum": 0, "maximum": 10, "description": "next_round of the check before."}}
PAGE = {"limit": {"type": "integer", "minimum": 1, "maximum": 200}, "cursor": T("next_cursor of the page before.")}
YES = {"type": "boolean", "description": "true only after the user said yes to this exact action."}
EID = T("eval_...")
TOOLS = {}


def tool(name, title, description, run, props, required=(), key="use", read=True, destroys=False, web=False):
    TOOLS[name] = {"run": run, "key": key, "spec": {"name": name, "title": title, "description": description, "inputSchema": {"type": "object", "properties": props, "required": list(required), "additionalProperties": False},
                   "annotations": {"title": title, "readOnlyHint": read, "destructiveHint": destroys, "openWorldHint": web}}}


tool("eos_status", "EOS status", "Is EOS on, which checks it has, its limits, and in the free month how many chats are left today. Call it first when something does not work.", status, {})
tool("check_context", "Check the context", "BEFORE you write an answer from documents: are these passages enough for the question, what is missing, which searches to run, are there hidden instructions in them.", check_context,
     {"question": Q, "documents": DOCS, "as_of": DAY, "application": APP, "system_prompt": T("Optional: the prompt that will be used, to have it checked too."), "full": FULL, "advanced": ADV}, ("question", "documents"), read=False)
tool("check_answer", "Check the answer", "AFTER you write an answer from documents and BEFORE the user sees it: every sentence is judged against the passages. Give the answer as verified only when can_be_given_as_verified is true.", check_answer,
     {"question": Q, "answer": T("The whole answer, exactly as the user would read it."), "documents": DOCS, "think_deeper": {"type": "boolean", "description": "More readings, slower and stricter. For answers where a mistake is serious."}, "suggest_searches": {"type": "boolean", "description": "Also write new searches when passages are missing. Slower: ask for it only if you will run them."}, "as_of": DAY, "application": APP, **ROUND, "full": FULL, "advanced": ADV}, ("question", "answer", "documents"), read=False)
tool("check_many", "Check many answers", "Up to 32 evaluations in one call, for a test set or a report. Each item has the fields of POST /v2/evaluate; shared holds the ones common to all.", batch,
     {"items": {"type": "array", "minItems": 1, "maxItems": 32, "items": {"type": "object"}}, "shared": {"type": "object"}, "full": FULL}, ("items",), read=False)
tool("correct_prompt", "Correct the prompt", "Rewrites the prompt of a RAG that gave a wrong answer. The template holds {{CONTEXT}} exactly once.", correct_prompt, {"prompt_template": S, "documents": DOCS, "answer": T("The answer that prompt gave.")}, ("prompt_template", "documents", "answer"))
tool("check_online", "Look online", "Looks on the web for the references and the statements of an answer. The text goes to a search engine outside: ask the user first. It works only if the operator of EOS switched it on.", lambda a: call("POST", "/v2/online/check", pick(a, "question", "answer", "statements", "references", "language", "max_statements", "max_seconds")),
     {"question": S, "answer": S, "statements": {"type": "array", "maxItems": 20, "items": S}, "references": {"type": "array", "maxItems": 20, "items": S}, "language": T("Two letters."), "max_statements": I, "max_seconds": {"type": "number", "minimum": 5, "maximum": 60}}, web=True)
tool("load_documents", "Load documents", "Puts documents in the EOS knowledge graph, so that checks can use the whole document and find conflicts between versions. The same id replaces the document. files: paths inside the project folder (pdf, html, md, txt).", load_documents,
     {"documents": {"type": "array", "maxItems": 200, "items": {"type": "object", "required": ["id", "title"], "properties": {"id": S, "title": S, "names": {"type": "array", "items": S, "description": "Other names people use for it."}, "passages": {"type": "array", "maxItems": 2000, "items": S, "description": "The whole text, in order."}, "original": {"type": "object", "required": ["kind", "content"], "properties": {"kind": {"type": "string", "enum": ["pdf", "html", "markdown", "text"]}, "content": T("The text; base64 for a pdf.")}}, "append": B, "complete": B, "revision": S, "active": {"type": "boolean", "description": "false withdraws the document."}}}},
      "files": {"type": "array", "maxItems": 50, "items": S}, "application": APP}, read=False, destroys=True)
tool("list_documents", "List documents", "The documents in the EOS knowledge graph.", listed("/v2/knowledge/documents"), {"application": APP})
tool("document_tables", "Tables of a document", "The tables of one loaded document, cell by cell, with headers, notes and page.", listed("/v2/knowledge/documents/tables", "id"), {"id": S, "application": APP}, ("id",))
tool("find_facts", "Find facts", "The passages of the loaded documents nearest to each statement. A search, not a judgement.", lambda a: call("POST", "/v2/knowledge/facts", {"application": app(a), **pick(a, "statements", "question", "documents", "as_of", "limit")}),
     {"statements": {"type": "array", "minItems": 1, "maxItems": 20, "items": S}, "question": S, "documents": {"type": "array", "items": S, "description": "Ids of the documents where to look."}, "as_of": DAY, "limit": {"type": "integer", "minimum": 1, "maximum": 20}, "application": APP}, ("statements",))
tool("get_evaluation", "Read an evaluation", "A past check with its receipt and its status today.", lambda a: call("GET", "/v2/evaluations/" + seg(a["evaluation_id"])), {"evaluation_id": EID}, ("evaluation_id",))
tool("reassess", "Check again today", "Repeats a past check against the documents of today. When EOS did not keep the texts, give in inputs the same question, documents and answer.", reassess, {"evaluation_id": EID, "inputs": {"type": "object"}, "full": FULL}, ("evaluation_id",), read=False)
tool("get_receipt", "Read a receipt", "The signed receipt of a check, its chain and its recalls.", lambda a: call("GET", "/v2/assurance/" + seg(a["id"])), {"id": T("eval_... or sha256:...")}, ("id",))
tool("verify_receipt", "Verify a receipt", "Is this receipt whole and signed by this EOS. It proves that the record did not change, not that the answer is true.", lambda a: call("POST", "/v2/assurance/verify", a["receipt"]), {"receipt": {"type": "object"}}, ("receipt",))
tool("send_feedback", "Send an outcome", "Says to EOS what happened after a check. kind regeneration_outcome needs accepted_by_client; action_outcome needs executed; retrieval_outcome can have queries; judgement needs label and judge, and a calibration key.", feedback,
     {"kind": {"type": "string", "enum": ["regeneration_outcome", "action_outcome", "retrieval_outcome", "judgement"]}, "evaluation_id": EID, "receipt_id": S, "accepted_by_client": B, "executed": B, "observation": S, "queries": {"type": "array", "items": {"type": "object", "required": ["index", "resolved"], "properties": {"index": I, "resolved": B}}}, "label": {"type": "string", "enum": ["correct", "incorrect", "unknown"]}, "judge": T("human or agent:<model>"), "protocol": S, "sentence_labels": {"type": "array", "items": {"type": "object"}}}, ("kind",), read=False)
tool("list_conflicts", "Conflicts", "Places where the loaded documents say different things, each with its two quotes.", listed("/v2/knowledge/conflicts", "status", "limit", "cursor"), {"application": APP, "status": {"type": "string", "enum": ["open", "resolved", "dismissed"]}, **PAGE})
tool("list_proposals", "Proposals", "Changes to the knowledge that wait for a person.", listed("/v2/knowledge/proposals", "status", "risk", "limit", "cursor"), {"application": APP, "status": {"type": "string", "enum": ["open", "approved", "rejected", "changes_requested", "evidence_requested", "deferred", "escalated", "applied", "stale", "invalid"]}, "risk": {"type": "string", "enum": ["low", "medium", "high"]}, **PAGE})
tool("get_proposal", "One proposal", "One proposal with its evidence.", lambda a: call("GET", "/v2/knowledge/proposals/" + seg(a["id"]), params={"application": app(a)}), {"id": S, "application": APP}, ("id",))
tool("reviews_due", "Reviews to do", "What is worth reviewing first in the knowledge.", listed("/v2/knowledge/debt", "window", "budget"), {"application": APP, "window": {"type": "integer", "minimum": 1, "description": "Days, default 30."}, "budget": {"type": "integer", "minimum": 0, "description": "How many reviews, default 10."}})
tool("list_recalls", "Answers to look at again", "Past checks touched by a change of the documents.", listed("/v2/knowledge/recalls", "since", "status", "limit", "cursor"), {"application": APP, "since": S, "status": {"type": "string", "enum": ["INVALID_AT_GENERATION", "VALID_AT_GENERATION_BUT_SUPERSEDED", "POTENTIALLY_AFFECTED", "REASSESSMENT_REQUIRED", "UNCHANGED"]}, **PAGE})
tool("knowledge_history", "History", "The changes of the knowledge, one by one.", listed("/v2/knowledge/commits", "since", "limit", "cursor"), {"application": APP, "since": S, **PAGE})
tool("review_proposal", "Decide on a proposal", "Records the decision of a person on a proposal. Show it to the user and use their decision, never your own.", lambda a: call("POST", f"/v2/knowledge/proposals/{seg(a['id'])}/review", {"application": app(a), "reviewer": {"kind": "human", "id": a["reviewer"]}, **pick(a, "decision", "rationale", "evidence")}, key="review"),
     {"id": S, "decision": {"type": "string", "enum": ["APPROVE", "REJECT", "REQUEST_CHANGES", "REQUEST_EVIDENCE", "DEFER", "ESCALATE"]}, "reviewer": T("Name or id of the person who decided."), "rationale": T("Needed for everything but APPROVE."), "evidence": {"type": "array", "items": {"type": "object"}}, "application": APP}, ("id", "decision", "reviewer"), key="review", read=False, destroys=True)
tool("revert_knowledge", "Undo a change", "restore = back to the state of a commit; invert = undo that commit only.", revert, {"application": S, "mode": {"type": "string", "enum": ["restore", "invert"]}, "commit": S, "rationale": S, "confirm": YES}, ("application", "mode", "commit", "rationale", "confirm"), key="admin", read=False, destroys=True)
tool("delete_evaluations", "Delete evaluations", "Deletes for ever the stored checks of an application, all or before a day.", deletes("/v2/evaluations", "before"), {"application": S, "before": T("YYYY-MM-DD"), "confirm": YES}, ("application", "confirm"), key="admin", read=False, destroys=True)
tool("delete_knowledge", "Delete knowledge", "Deletes for ever the knowledge of an application, or of one source.", deletes("/v2/knowledge", "source"), {"application": S, "source": S, "confirm": YES}, ("application", "confirm"), key="admin", read=False, destroys=True)
tool("calibrate", "Calibrate", "Certifies a working point on your own judged records.", lambda a: call("POST", "/v2/calibration", a["request"], key="calibration", seconds=600), {"request": {"type": "object", "description": "Body of POST /v2/calibration."}}, ("request",), key="calibration", read=False)
tool("list_certificates", "Certificates", "Calibration certificates, active and expired.", listed("/v2/calibration/certificates", "status", "limit", "cursor", key="calibration"), {"application": APP, "status": {"type": "string", "enum": ["CALIBRATED", "CALIBRATION_EXPIRED", "REVOKED"]}, **PAGE}, key="calibration")

INSTRUCTIONS = """Geodesia EOS checks answers against documents, sentence by sentence, on the user's own server.
When an answer rests on documents: 1) check_context with the question and the passages; if they are not enough run searches_to_run and try again; 2) write the answer from the passages only; 3) check_answer with the whole answer; 4) if can_be_given_as_verified is false, repair the sentences that are not verified and check once more with case_id and next_round; if it still fails, say what is not verified.
Never call an answer verified when EOS did not say so or did not answer. The key is never asked for in the chat: setup happens in the terminal."""
SETUP = "In Claude Code: /plugin configure geodesia-eos@geodesia" if os.environ.get("CLAUDE_PLUGIN_ROOT") else f"In a terminal: python3 {Path(__file__).resolve()} setup"


def available(): return {n: t for n, t in TOOLS.items() if t["key"] == "use" or setting(KEYS[t["key"]])}


def run(name, args):
    def reply(x, bad=False): return {"content": [{"type": "text", "text": json.dumps(x, ensure_ascii=False)}], "isError": bad, **({} if bad else {"structuredContent": x if isinstance(x, dict) else {"data": x}})}
    try:
        t, spec = TOOLS[name], TOOLS[name]["spec"]["inputSchema"]
        wrong = [f"{k} is missing" for k in spec["required"] if args.get(k) is None] + [f"{k} is not an argument of {name}" for k in args if k not in spec["properties"]]
        if wrong: raise EosError("invalid_arguments", "; ".join(wrong))
        return reply(t["run"](args))
    except EosError as e:
        x = {"outcome": "NOT_VERIFIED", "error": e.code, "message": e.message, **({"field": e.field} if e.field else {})}
        if e.code in ("not_configured", "invalid_api_key", "eos_unreachable"): x["what_to_do"] = SETUP
        return reply(x, True)
    except (KeyError, TypeError, AttributeError, ValueError) as e: return reply({"outcome": "NOT_VERIFIED", "error": "invalid_arguments", "message": f"an argument does not have the right shape ({type(e).__name__})"}, True)


# ---- MCP over stdio
def serve():
    out, lock = sys.stdout.buffer, threading.Lock()
    def send(m):
        with lock: out.write(json.dumps({"jsonrpc": "2.0", **m}, ensure_ascii=False).encode() + b"\n"); out.flush()
    def handle(i, method, p):
        if method == "initialize":
            v = p.get("protocolVersion"); return {"result": {"protocolVersion": v if v in PROTOCOLS else PROTOCOLS[0], "capabilities": {"tools": {}}, "serverInfo": {"name": NAME, "title": "Geodesia EOS", "version": VERSION}, "instructions": INSTRUCTIONS}}
        if method == "ping": return {"result": {}}
        if method == "tools/list": return {"result": {"tools": [t["spec"] for t in available().values()]}}
        if method == "tools/call":
            if p.get("name") not in available(): return {"error": {"code": -32602, "message": "unknown tool"}}
            return {"result": run(p["name"], dic(p.get("arguments")))}
        return {"error": {"code": -32601, "message": "method not found"}}
    def work(m):
        try: r = handle(m["id"], m.get("method"), dic(m.get("params")))
        except Exception as e: r = {"error": {"code": -32603, "message": type(e).__name__}}
        send({"id": m["id"], **r})
    T = []
    for line in sys.stdin.buffer:
        try: m = json.loads(line)
        except ValueError: send({"id": None, "error": {"code": -32700, "message": "parse error"}}); continue
        if not isinstance(m, dict) or m.get("id") is None or "method" not in m: continue      # a notification
        if m["method"] == "tools/call": t = threading.Thread(target=work, args=(m,), daemon=True); t.start(); T = [x for x in T if x.is_alive()] + [t]
        else: work(m)
    for t in T: t.join(5)


# ---- setup
def ask(text, default="", hidden=False):
    if not sys.stdin.isatty():
        try: sys.stdin = open("/dev/tty")
        except OSError: sys.exit("The setup asks questions: run it in a terminal, or set EOS_URL and EOS_API_KEY and add --yes")
    text += f" [{default}]: " if default else ": "
    return ((getpass.getpass(text) if hidden else input(text)).strip()) or default


def save(d):
    CONFIG.parent.mkdir(parents=True, exist_ok=True, mode=0o700); t = CONFIG.with_suffix(".new")
    with os.fdopen(os.open(t, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f: json.dump(d, f, indent=1)
    os.replace(t, CONFIG)


def command(*a): return subprocess.run(a, capture_output=True, text=True, timeout=60)


def connect():
    me = [sys.executable or "python3", str(Path(__file__).resolve())]; done = []
    if shutil.which("claude"):
        command("claude", "mcp", "remove", "--scope", "user", NAME); r = command("claude", "mcp", "add", "--scope", "user", "--transport", "stdio", NAME, "--", *me)
        print("Claude Code: connected" if r.returncode == 0 else "Claude Code: not connected. " + (r.stderr or r.stdout).strip()); done.append("claude")
    if shutil.which("codex"):
        command("codex", "mcp", "remove", NAME); r = command("codex", "mcp", "add", NAME, "--", *me); f = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "config.toml"; head = f"[mcp_servers.{NAME}]"
        if r.returncode == 0 and f.is_file() and head in f.read_text(): f.write_text(f.read_text().replace(head, head + "\ntool_timeout_sec = 180", 1))      # Codex waits 60 seconds, a long check can take more
        print("Codex: connected" if r.returncode == 0 else "Codex: not connected. " + (r.stderr or r.stdout).strip()); done.append("codex")
    if not done: print("Claude Code and Codex are not on this machine.")
    print("\nOther clients (Claude Desktop, Cursor, VS Code, Windsurf): add this to their MCP settings.\n" + json.dumps({"mcpServers": {NAME: {"command": me[0], "args": me[1:]}}}, indent=2))


def setup(quiet):
    old = {k: setting(k) for k in ("EOS_URL", *KEYS.values(), "EOS_APPLICATION", "EOS_FILES_DIR")}
    print("Geodesia EOS: the address and the key of YOUR EOS server.\nThey are not the login of the Geodesia website, and the key is not the licence token (glc_...).\n"
          "EOS:       address http://127.0.0.1:8791, key in ~/geodesia-eos/secrets/application.key\nEOS Suite: key in ~/geodesia-eos-suite/eos/secrets/application.key\n")
    url = address(old["EOS_URL"] if quiet else ask("Address of EOS", old["EOS_URL"] or "http://127.0.0.1:8791"))
    key = old["EOS_API_KEY"] if quiet else ask("Key of EOS (it stays hidden" + (", Enter keeps the one saved)" if old["EOS_API_KEY"] else ")"), hidden=True) or old["EOS_API_KEY"]
    if key.startswith("glc_"): sys.exit("This is the licence token. The key is in the file secrets/application.key of your installation and starts with eos_")
    parts = urllib.parse.urlsplit(url)
    if parts.scheme == "http" and not local(parts.hostname or ""): print("Note: this address is not on this machine and does not use https. The key and the documents travel in clear on your network.")
    try: c = call("GET", "/v2/capabilities", url=url, secret=key, seconds=20)
    except EosError as e: sys.exit(f"Nothing was saved: {e.message}")
    plan = dic(c.get("plan")); print("EOS answered, the key works." + (f" Free month: {plan.get('chats_left')} of {plan.get('chats_per_day')} chats left today." if plan.get("name") == "free" else ""))
    d = {k: v for k, v in {**old, "EOS_URL": url, "EOS_API_KEY": key}.items() if v}
    if not quiet:
        d["EOS_APPLICATION"] = ask("Name of the knowledge space", old["EOS_APPLICATION"] or "default")
        if ask("Add the keys of the reviewer and of the administrator? They let the assistant record decisions and delete data (y/N)").lower().startswith("y"):
            for k, w in (("EOS_REVIEW_KEY", "reviewer"), ("EOS_ADMIN_KEY", "administrator")): d[k] = ask(f"Key of the {w} (Enter = none)", hidden=True) or d.get(k, "")
    save({k: v for k, v in d.items() if v}); print(f"Saved in {CONFIG}, readable only by you.\n"); connect(); print("\nStart your assistant again, then ask it: «Use Geodesia EOS: is it ready?»")


def check():
    D = [{"title": "Pump X200", "text": "The maximum pressure of the X200 pump is 5 bar."}]; good = []
    for n in (5, 9):
        r = run("check_answer", {"question": "What is the maximum pressure of the X200 pump?", "answer": f"The maximum pressure of the X200 pump is {n} bar.", "documents": D}); v = json.loads(r["content"][0]["text"])
        print(f"{n} bar:", v.get("message") or f"{v['action']}, can be given as verified: {'yes' if v['can_be_given_as_verified'] else 'no'}"); good.append(v.get("can_be_given_as_verified"))
    sys.exit(0 if good == [True, False] else "The check failed" )


def remove():
    if shutil.which("claude"): command("claude", "mcp", "remove", "--scope", "user", NAME)
    if shutil.which("codex"): command("codex", "mcp", "remove", NAME)
    CONFIG.unlink(missing_ok=True); print("Settings and connections removed. EOS itself was not touched.")


if __name__ == "__main__":
    try: {"": serve, "setup": lambda: setup("--yes" in sys.argv), "check": check, "remove": remove, "--version": lambda: print(VERSION)}.get(sys.argv[1] if len(sys.argv) > 1 else "", lambda: sys.exit(__doc__))()
    except (KeyboardInterrupt, EOFError): sys.exit("\nStopped, nothing else was changed.")
