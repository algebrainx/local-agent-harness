import json, os, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from agentharness import agent, repair, sandbox, tools
from agentharness.__main__ import main


def w(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


class RepairT(unittest.TestCase):
    def test_cases(self):
        cases = {
            '```json\n{"a": 1}\n```': {"a": 1},
            "Sure! Here you go: {'tool': 'x', 'args': {'p': 'q'}} hope it helps": {"tool": "x", "args": {"p": "q"}},
            '{"a": 1, "b": [1, 2,],}': {"a": 1, "b": [1, 2]},
            "{tool: read_file, args: {path: 'a.txt'}}": {"tool": "read_file", "args": {"path": "a.txt"}},
            '{"ok": True, "n": None, "f": False}': {"ok": True, "n": None, "f": False},
            '{"a": 1 // note\n, /* x */ "b": 2}': {"a": 1, "b": 2},
            '{"a": [1, 2, {"b": "tru': {"a": [1, 2, {"b": "tru"}]},
            '{"t": "line1\\nline2 \\u00e4"}': {"t": "line1\nline2 \u00e4"},
            '{"n": -3.5e2, "i": 7}': {"n": -350.0, "i": 7},
            "\u201c": None,
        }
        for text, want in cases.items():
            if want is None:
                continue
            self.assertEqual(repair.extract(text), want, text)

    def test_no_json(self):
        with self.assertRaises(ValueError):
            repair.extract("no braces here")
        with self.assertRaises(ValueError):
            repair.extract(None)

    def test_validate(self):
        schema = {"type": "object", "required": ["path"], "properties": {"path": {"type": "string"}, "n": {"type": "integer"}, "m": {"enum": ["a", "b"]}}}
        self.assertEqual(repair.validate({"path": "x"}, schema), [])
        self.assertTrue(repair.validate({}, schema))
        self.assertTrue(repair.validate({"path": 3}, schema))
        self.assertTrue(repair.validate({"path": "x", "n": True}, schema))
        self.assertTrue(repair.validate({"path": "x", "m": "z"}, schema))
        self.assertTrue(repair.validate([], schema))


class SandboxT(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        w(os.path.join(self.root, "a.txt"), "hello")
        self.box = sandbox.Sandbox(self.root)

    def test_read_and_list(self):
        self.assertEqual(self.box.read("a.txt"), "hello")
        self.assertEqual(self.box.listdir(), ["a.txt"])

    def test_escape_blocked(self):
        for bad in ("../x", "..", "/etc/passwd", "sub/../../x", "C:\\Windows\\win.ini", ""):
            with self.assertRaises(sandbox.SandboxError, msg=bad):
                self.box.read(bad)

    def test_symlink_escape_blocked(self):
        outside = tempfile.mkdtemp()
        w(os.path.join(outside, "secret.txt"), "s")
        try:
            os.symlink(outside, os.path.join(self.root, "link"))
        except (OSError, NotImplementedError):
            self.skipTest("symlinks not available")
        with self.assertRaises(sandbox.SandboxError):
            self.box.read("link/secret.txt")

    def test_write_off_by_default(self):
        with self.assertRaises(sandbox.SandboxError):
            self.box.write("b.txt", "x")
        box = sandbox.Sandbox(self.root, allow_write=True)
        box.write("sub/b.txt", "x")
        self.assertEqual(box.read("sub/b.txt"), "x")
        with self.assertRaises(sandbox.SandboxError):
            box.write("../b.txt", "x")

    def test_commands(self):
        with self.assertRaises(sandbox.SandboxError):
            self.box.run([sys.executable, "-c", "print(1)"])
        box = sandbox.Sandbox(self.root, allow_cmds=[sys.executable])
        self.assertIn("exit code 0", box.run([sys.executable, "-c", "print('hi')"]))
        with self.assertRaises(sandbox.SandboxError):
            box.run(["rm", "-rf", "/"])
        with self.assertRaises(sandbox.SandboxError):
            box.run("python -c 1")
        slow = sandbox.Sandbox(self.root, allow_cmds=[sys.executable], timeout=1)
        with self.assertRaises(sandbox.SandboxError):
            slow.run([sys.executable, "-c", "import time; time.sleep(5)"])

    def test_calc(self):
        self.assertEqual(sandbox.calc("2*(3+4)"), 14)
        self.assertEqual(sandbox.calc("-2**2"), -4)
        for bad in ("__import__('os')", "open('x')", "2**9999", "1/0", "a+1", "(", "True+1"):
            with self.assertRaises(sandbox.SandboxError, msg=bad):
                sandbox.calc(bad)


def scripted(replies):
    seen = []

    def chat(base, model, messages, tools=None, **kw):
        seen.append([dict(m) for m in messages])
        return replies.pop(0)
    chat.seen = seen
    return chat


def toolset(root, **kw):
    return tools.default_tools(sandbox.Sandbox(root, **kw))


class AgentT(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        w(os.path.join(self.root, "a.txt"), "secret number 42")

    def test_native_tool_call_then_answer(self):
        chat = scripted([
            {"content": None, "tool_calls": [{"id": "c1", "function": {"name": "read_file", "arguments": "{'path': 'a.txt',}"}}]},
            {"content": "The number is 42."},
        ])
        res = agent.run("what number?", toolset(self.root), "u", "m", "native", chat=chat)
        self.assertEqual((res["status"], res["answer"]), ("ok", "The number is 42."))
        tool_msg = [m for m in chat.seen[1] if m["role"] == "tool"][0]
        self.assertIn("42", tool_msg["content"])

    def test_dry_run_executes_nothing(self):
        chat = scripted([
            {"content": '{"tool": "write_file", "args": {"path": "out.txt", "content": "x"}}'},
            {"content": '{"final": "done"}'},
        ])
        res = agent.run("x", toolset(self.root, allow_write=True), "u", "m", "text", chat=chat, dry_run=True)
        self.assertEqual(res["status"], "ok")
        self.assertFalse(os.path.exists(os.path.join(self.root, "out.txt")))
        self.assertIn("dry-run", chat.seen[1][-1]["content"])

    def test_text_mode_with_broken_json_and_correction(self):
        chat = scripted([
            {"content": "I will look. {'tool': 'read_file', 'args': {'path': 'a.txt'}}"},
            {"content": "banana"},
            {"content": '```json\n{"final": "42"}\n```'},
        ])
        res = agent.run("what number?", toolset(self.root), "u", "m", "text", chat=chat)
        self.assertEqual((res["status"], res["answer"], res["invalid"]), ("ok", "42", 1))

    def test_invalid_output_gives_up(self):
        chat = scripted([{"content": "no json"}] * 5)
        res = agent.run("x", toolset(self.root), "u", "m", "text", max_invalid=3, chat=chat)
        self.assertEqual(res["status"], "invalid_output")

    def test_max_steps(self):
        reply = {"content": '{"tool": "list_dir", "args": {}}'}
        res = agent.run("x", toolset(self.root), "u", "m", "text", max_steps=3, chat=scripted([dict(reply) for _ in range(5)]))
        self.assertEqual((res["status"], res["steps"]), ("max_steps", 3))

    def test_refusals_are_fed_back_not_raised(self):
        chat = scripted([
            {"content": '{"tool": "read_file", "args": {"path": "../../etc/passwd"}}'},
            {"content": '{"tool": "delete_everything", "args": {}}'},
            {"content": '{"tool": "write_file", "args": {"path": "x", "content": "y"}}'},
            {"content": '{"tool": "read_file", "args": {}}'},
            {"content": '{"final": "ok"}'},
        ])
        log = agent.Log()
        res = agent.run("x", toolset(self.root), "u", "m", "text", max_steps=6, chat=chat, log=log)
        self.assertEqual(res["status"], "ok")
        results = [e["result"] for e in log.events if e["type"] == "tool"]
        self.assertIn("escapes", results[0])
        self.assertIn("unknown tool", results[1])
        self.assertIn("unknown tool", results[2])  # write_file not offered without --allow-write
        self.assertIn("missing required", results[3])

    def test_log_file(self):
        p = os.path.join(self.root, "runs", "t.jsonl")
        agent.run("x", toolset(self.root), "u", "m", "text", chat=scripted([{"content": '{"final": "hi"}'}]), log=agent.Log(p))
        kinds = [json.loads(l)["type"] for l in open(p, encoding="utf-8")]
        self.assertEqual(kinds, ["start", "model", "final"])


class ServerT(unittest.TestCase):
    def test_real_http_roundtrip(self):
        got = {}

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                got["path"] = self.path
                got["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                body = json.dumps({"choices": [{"message": {"content": '{"final": "pong"}'}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            base = "http://127.0.0.1:%d/v1" % srv.server_address[1]
            root = tempfile.mkdtemp()
            res = agent.run("ping", toolset(root), base, "tiny", "text")
        finally:
            srv.shutdown()
        self.assertEqual(res["answer"], "pong")
        self.assertEqual(got["path"], "/v1/chat/completions")
        self.assertEqual(got["body"]["model"], "tiny")
        self.assertNotIn("tools", got["body"])


class CliT(unittest.TestCase):
    def test_tools_and_repair(self):
        self.assertEqual(main(["tools"]), 0)
        sys.stdin = __import__("io").StringIO("{a: 1,}")
        try:
            self.assertEqual(main(["repair"]), 0)
        finally:
            sys.stdin = sys.__stdin__

    def test_unreachable_server(self):
        d = tempfile.mkdtemp()
        self.assertEqual(main(["run", "hi", "--model", "m", "--base-url", "http://127.0.0.1:1/v1", "--root", d, "--log", os.path.join(d, "l.jsonl")]), 2)


if __name__ == "__main__":
    unittest.main()
