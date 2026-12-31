"""The MCP server against a small fake EOS: python3 tests/test_server.py"""
import json, os, re, subprocess, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]; P = ROOT / "plugins/geodesia-eos"; SERVER = P / "server/eos_mcp.py"; KEY = "eos_secret_of_the_test"
SEEN, STATE = [], {"busy": 0}


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send(self, code, x, kind="application/json", **h):
        b = x.encode() if isinstance(x, str) else json.dumps(x).encode(); self.send_response(code); self.send_header("Content-Type", kind); self.send_header("Content-Length", str(len(b)))
        for k, v in h.items(): self.send_header(k, v)
        self.end_headers(); self.wfile.write(b)
    def error(self, code, name, param=""): self.send(code, {"error": {"code": name, "message": f"{name} for {self.headers.get('Authorization')}", "param": param}})
    def go(self):
        n = int(self.headers.get("Content-Length") or 0); b = json.loads(self.rfile.read(n)) if n else None; SEEN.append((self.command, self.path, b, self.headers.get("Authorization")))
        if self.headers.get("Authorization") != "Bearer " + KEY: return self.error(401, "invalid_api_key")
        if self.path == "/v2/evaluate/batch": return self.send(200, 'event: x\ndata: {"index": 1, "status": 200, "body": {}}\n\n: beat\n\ndata: {"index": 0, "status": 200, "body": {}}\n\n', "text/event-stream")
        if self.path == "/v2/evaluate":
            a = b.get("answer", "")
            if "busy" in a and STATE["busy"]: STATE["busy"] -= 1; return self.error(429, "rate_limited")
            if "limit" in a: return self.error(402, "free_limit_reached")
            if "away" in a: return self.send(302, "", Location="http://127.0.0.1:1/x")
            if "broken" in a: return self.send(200, "not json")
            if "old" in a and "depth" in b.get("reading", {}): return self.error(400, "unknown_field", "reading.depth")
            r = {"action": "LATER" if "odd" in a else "ACCEPT", "status": "OK", "flagged": False, "deliverable": True, "not_deliverable": []}
            if "9 bar" in a: r = {"action": "REGENERATE", "status": "OK", "flagged": False, "deliverable": False, "not_deliverable": ["sentence"]}
            if "older" in a: r.pop("deliverable")
            return self.send(200, {"object": "eos.evaluation", "evaluation_id": "eval_1", "case_id": "c", "next_round": 1, "recommendation": r, "sentences": [{"text": a, "status": "verified"}], "sufficiency": {"status": "sufficient"}})
        self.send(200, {"ok": True, "plan": {"name": "free", "chats_left": 3, "chats_per_day": 20}})
    do_GET = do_POST = do_PUT = do_DELETE = go


class Case(unittest.TestCase):
    @classmethod
    def setUpClass(c):
        c.http = ThreadingHTTPServer(("127.0.0.1", 0), Fake); threading.Thread(target=c.http.serve_forever, daemon=True).start(); c.url = f"http://127.0.0.1:{c.http.server_port}"
        c.tmp = tempfile.TemporaryDirectory(); c.dir = Path(c.tmp.name); (c.dir / "project").mkdir(); (c.dir / "project/a.md").write_text("# A\n5 bar"); (c.dir / "project/.env").write_text("x"); (c.dir / "out.md").write_text("secret"); (c.dir / "project/link.md").symlink_to(c.dir / "out.md")
        c.env = {"PATH": os.environ["PATH"], "HOME": str(c.dir), "EOS_CONFIG": str(c.dir / "c/config.json")}
    @classmethod
    def tearDownClass(c): c.http.shutdown(); c.tmp.cleanup()
    def setUp(self): SEEN.clear()

    def rpc(self, *calls, **env):
        L = [{"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}, {"jsonrpc": "2.0", "method": "notifications/initialized"}] + [{"jsonrpc": "2.0", "id": i + 1, "method": m, "params": p} for i, (m, p) in enumerate(calls)]
        r = subprocess.run([sys.executable, str(SERVER)], input="\n".join(map(json.dumps, L)) + "\n", capture_output=True, text=True, timeout=30, cwd=self.dir / "project", env={**self.env, "EOS_URL": self.url, "EOS_API_KEY": KEY, **env})
        self.assertNotIn(KEY, r.stdout + r.stderr); self.assertEqual(r.stderr, ""); D = {x["id"]: x for x in map(json.loads, r.stdout.splitlines())}; self.assertEqual(len(D), len(calls) + 1); return [D[i + 1] for i in range(len(calls))]
    def use(self, name, args, **env):
        r = self.rpc(("tools/call", {"name": name, "arguments": args}), **env)[0]["result"]; return json.loads(r["content"][0]["text"]), r["isError"]
    def answer(self, a, **k): return self.use("check_answer", {"question": "q", "documents": ["The pressure is 5 bar."], "answer": a, **k})

    def test_outcomes(self):
        self.assertTrue(self.answer("5 bar")[0]["can_be_given_as_verified"]); v = self.answer("9 bar")[0]; self.assertFalse(v["can_be_given_as_verified"]); self.assertEqual(v["action"], "REGENERATE")
        v = self.answer("odd")[0]; self.assertEqual((v["action"], v["can_be_given_as_verified"]), ("REVIEW", False)); self.assertFalse(self.answer("older")[0]["can_be_given_as_verified"])
    def test_never_verified_by_mistake(self):
        for a, code in (("broken", "eos_malformed"), ("away", "http_302"), ("limit", "free_limit_reached")):
            v, bad = self.answer(a); self.assertTrue(bad); self.assertEqual((v["outcome"], v["error"]), ("NOT_VERIFIED", code))
        self.assertEqual(self.answer("x", )[1], False); v, bad = self.use("check_answer", {"question": "q", "documents": ["d"], "answer": "a"}, EOS_URL="http://127.0.0.1:1"); self.assertEqual((bad, v["error"]), (True, "eos_unreachable"))
        v, bad = self.use("check_answer", {"question": "q", "documents": ["d"], "answer": "a"}, EOS_API_KEY="eos_other"); self.assertEqual((bad, v["error"]), (True, "invalid_api_key")); self.assertNotIn("eos_other", json.dumps(v))
        v, bad = self.use("check_answer", {"question": "q", "documents": [], "answer": "a"}); self.assertEqual((bad, v["error"]), (True, "no_documents"))
    def test_busy_then_ok(self): STATE["busy"] = 1; self.assertTrue(self.answer("busy")[0]["can_be_given_as_verified"])
    def test_an_option_that_is_missing_is_said(self): self.assertEqual(self.answer("old", think_deeper=True)[0]["options_not_available"], ["depth"])
    def test_the_row_of_the_table_is_given(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/geodesia-eos/server")); import eos_mcp
        c = {"value": "LVEF 44%", "row": "40% to 45%: continue"}; s = {"text": "Stop.", "status": "unverified", "cause": "row_of_another_value", "limit_check": c}
        v = eos_mcp.view({"recommendation": {"action": "REGENERATE"}, "sentences": [s]}, []); self.assertEqual(v["sentences"][0]["limit_check"], c); self.assertFalse(v["can_be_given_as_verified"])
    def test_searches_only_when_asked(self):
        self.answer("ok"); self.assertEqual(SEEN[-1][2]["modules"], {"queries": "off"}); self.answer("ok", suggest_searches=True); self.assertNotIn("modules", SEEN[-1][2])
    def test_arguments(self):
        for a in ({"question": "q"}, {"question": "q", "documents": ["d"], "answer": "a", "key": "x"}): self.assertEqual(self.use("check_answer", a)[0]["error"], "invalid_arguments")
    def test_keys_open_tools(self):
        names = lambda **e: {t["name"] for t in self.rpc(("tools/list", {}), **e)[0]["result"]["tools"]}
        a, b = names(), names(EOS_REVIEW_KEY="k", EOS_ADMIN_KEY="k", EOS_CALIBRATION_KEY="k"); self.assertEqual(b - a, {"review_proposal", "revert_knowledge", "delete_evaluations", "delete_knowledge", "calibrate", "list_certificates"})
        self.assertEqual(names(EOS_ADMIN_KEY="${user_config.eos_admin_key}"), a); self.assertIn("error", self.rpc(("tools/call", {"name": "delete_knowledge", "arguments": {"application": "a", "confirm": True}}))[0])
    def test_delete_needs_a_yes(self):
        self.assertEqual(self.use("delete_knowledge", {"application": "a", "confirm": False}, EOS_ADMIN_KEY=KEY)[0]["error"], "not_confirmed"); self.assertEqual(SEEN, [])
        self.use("delete_knowledge", {"application": "a", "confirm": True}, EOS_ADMIN_KEY=KEY); self.assertEqual(SEEN[0][:2], ("DELETE", "/v2/knowledge?application=a"))
    def test_files(self):
        v, bad = self.use("load_documents", {"files": ["a.md"]}); self.assertFalse(bad); self.assertEqual(SEEN[0][2]["documents"][0], {"id": "a.md", "title": "a", "original": {"kind": "markdown", "content": "# A\n5 bar"}})
        for f in ("../out.md", "link.md", ".env", str(self.dir / "out.md"), "none.md", "/etc/passwd"): self.assertEqual(self.use("load_documents", {"files": [f]})[0]["error"], "file_not_allowed", f)
        self.assertEqual(self.use("load_documents", {"files": ["project/a.md"]}, EOS_FILES_DIR=str(self.dir))[0]["error"], "files_off")
    def test_every_route(self):
        C = [("eos_status", {}), ("check_context", {"question": "q", "documents": ["d"]}), ("check_many", {"items": [{"question": "q"}]}), ("correct_prompt", {"prompt_template": "a [[CONTEXT]]", "documents": ["d"], "answer": "a"}), ("check_online", {"answer": "a"}),
             ("list_documents", {}), ("document_tables", {"id": "a b"}), ("find_facts", {"statements": ["s"]}), ("get_evaluation", {"evaluation_id": "e/1"}), ("reassess", {"evaluation_id": "e"}), ("get_receipt", {"id": "sha256:1"}), ("verify_receipt", {"receipt": {}}), ("send_feedback", {"kind": "regeneration_outcome", "evaluation_id": "e", "accepted_by_client": True}),
             ("list_conflicts", {}), ("list_proposals", {}), ("get_proposal", {"id": "p"}), ("reviews_due", {}), ("list_recalls", {}), ("knowledge_history", {}), ("review_proposal", {"id": "p", "decision": "APPROVE", "reviewer": "Ann"}), ("revert_knowledge", {"application": "a", "mode": "invert", "commit": "c", "rationale": "r", "confirm": True}), ("delete_evaluations", {"application": "a", "confirm": True}), ("calibrate", {"request": {}}), ("list_certificates", {})]
        R = self.rpc(*[("tools/call", {"name": n, "arguments": a}) for n, a in C], EOS_REVIEW_KEY=KEY, EOS_ADMIN_KEY=KEY, EOS_CALIBRATION_KEY=KEY)
        for (n, _), r in zip(C, R): self.assertFalse(r["result"]["isError"], (n, r["result"]["content"]))
        paths = {re.sub(r"\?.*", "", p) for _, p, _, _ in SEEN}; self.assertLessEqual({"/v2/evaluations/e%2F1", "/v2/before-answer", "/v2/knowledge/proposals/p/review", "/v2/calibration", "/v2/knowledge/debt"}, paths)
    def test_setup(self):
        run = lambda *a, **e: subprocess.run([sys.executable, str(SERVER), *a], capture_output=True, text=True, timeout=30, env={**self.env, "PATH": "/nonexistent", **e}); f = Path(self.env["EOS_CONFIG"])
        self.assertNotEqual(run("setup", "--yes", EOS_URL=self.url, EOS_API_KEY="glc_x").returncode, 0); r = run("setup", "--yes", EOS_URL=self.url, EOS_API_KEY="eos_wrong"); self.assertIn("Nothing was saved", r.stderr); self.assertFalse(f.exists())
        r = run("setup", "--yes", EOS_URL=self.url, EOS_API_KEY=KEY); self.assertEqual(r.returncode, 0, r.stderr); self.assertNotIn(KEY, r.stdout + r.stderr); self.assertEqual(f.stat().st_mode & 0o777, 0o600); self.assertIn("3 of 20 chats", r.stdout)
        self.assertEqual(run("check").returncode, 0); run("remove"); self.assertFalse(f.exists())
    def test_skills_and_manifests(self):
        src = SERVER.read_text(); names = set(re.findall(r'^tool\("(\w+)"', src, re.M)); self.assertGreater(len(names), 24); readme = (ROOT / "README.md").read_text()
        for n in names: self.assertIn(f"`{n}`", readme)
        for f in P.glob("skills/*/SKILL.md"):
            t = f.read_text(); self.assertRegex(t, rf"\A---\nname: {f.parent.name}\ndescription: [^\n]{{50,1024}}\n---\n")
            for w in set(re.findall(r"`((?:check|list|get|load|find|send|verify|review|revert|delete|document|knowledge|correct|reviews|eos)_\w+)`", t)): self.assertIn(w, names | {"eos_unreachable"}, f.parent.name)
        for j in (ROOT / ".claude-plugin/marketplace.json", P / ".claude-plugin/plugin.json", P / ".mcp.json"): json.loads(j.read_text())
        self.assertEqual(json.loads((P / ".claude-plugin/plugin.json").read_text())["version"], re.search(r'VERSION = "(.+?)"', src)[1])


if __name__ == "__main__": unittest.main()
