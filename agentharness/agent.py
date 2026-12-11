"""The agent loop: ask the model, repair and validate its tool calls, run tools safely, log everything."""
import json, os, time

from . import client as client_mod
from . import repair
from .sandbox import SandboxError

SYSTEM_TEXT = """You are a careful assistant that can use tools.
Reply with EXACTLY ONE JSON object and nothing else.
To use a tool: {"tool": "<name>", "args": { ... }}
When you are done: {"final": "<your answer>"}
Tools:
%s
Use a tool only when you need it. Do not invent tool names."""

SYSTEM_NATIVE = "You are a careful assistant. Use the provided tools when you need them, then answer plainly."

CORRECTION = 'Your last reply was not valid. Reply with exactly one JSON object: {"tool": "<name>", "args": {...}} or {"final": "<answer>"}. Problem: %s'


class Log:
    def __init__(self, path=None):
        self.path, self.events = path, []
        if path:
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)

    def add(self, kind, **data):
        e = dict(time=round(time.time(), 3), type=kind, **data)
        self.events.append(e)
        if self.path:
            with open(self.path, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")


def parse_action(text):
    """Return ('tool', name, args) / ('final', text) or raise ValueError."""
    obj = repair.extract(text)
    if isinstance(obj, dict):
        if "final" in obj:
            return ("final", str(obj["final"]))
        name = obj.get("tool") or obj.get("name") or obj.get("function")
        if isinstance(name, dict):
            name = name.get("name")
        if name:
            args = obj.get("args", obj.get("arguments", obj.get("parameters", {})))
            if isinstance(args, str):
                args = repair.extract(args)
            return ("tool", str(name), args if isinstance(args, dict) else {})
    raise ValueError('expected an object with "tool" or "final"')


def run_tool(tools, name, args):
    """Execute a tool call. Returns (ok, result text). Never raises for model mistakes."""
    t = tools.get(name)
    if t is None:
        return False, "unknown tool '%s'. Available: %s" % (name, ", ".join(sorted(tools)))
    errs = repair.validate(args, t.schema, "args")
    if errs:
        return False, "invalid arguments: " + "; ".join(errs)
    try:
        return True, str(t.fn(args))
    except SandboxError as e:
        return False, "refused: %s" % e
    except Exception as e:  # a buggy tool must not crash the loop
        return False, "tool error: %s" % e


def run(task, tools, base_url, model, mode="auto", max_steps=8, max_invalid=3, log=None, chat=None, max_result=4000, dry_run=False):
    """mode: 'native' (API tool calls), 'text' (JSON in the reply) or 'auto' (native, text actions also accepted)."""
    chat = chat or client_mod.chat
    log = log or Log()
    native = mode in ("native", "auto")
    system = SYSTEM_NATIVE if native else SYSTEM_TEXT % "\n".join(
        "- %s: %s Arguments: %s" % (t.name, t.description, json.dumps(t.schema["properties"])) for t in tools.values())
    messages = [{"role": "system", "content": system}, {"role": "user", "content": task}]
    log.add("start", task=task, model=model, mode=mode)
    invalid = 0
    for step in range(1, max_steps + 1):
        msg = chat(base_url, model, messages, [t.openai() for t in tools.values()] if native else None)
        log.add("model", step=step, content=msg.get("content"), tool_calls=msg.get("tool_calls"))
        calls = []
        problem = None
        if msg.get("tool_calls"):
            for c in msg["tool_calls"]:
                fn = c.get("function", {})
                try:
                    a = fn.get("arguments", {})
                    a = repair.extract(a) if isinstance(a, str) and a.strip() else (a or {})
                    calls.append((c.get("id", "call_%d" % step), fn.get("name", ""), a if isinstance(a, dict) else {}))
                except ValueError as e:
                    problem = "tool arguments are not valid JSON: %s" % e
        else:
            content = msg.get("content") or ""
            try:
                act = parse_action(content)
                if act[0] == "final":
                    log.add("final", answer=act[1])
                    return {"status": "ok", "answer": act[1], "steps": step, "invalid": invalid}
                calls.append(("text_%d" % step, act[1], act[2]))
            except ValueError as e:
                if native and content.strip():
                    log.add("final", answer=content.strip())
                    return {"status": "ok", "answer": content.strip(), "steps": step, "invalid": invalid}
                problem = str(e)
        if problem:
            invalid += 1
            log.add("invalid", step=step, problem=problem)
            if invalid >= max_invalid:
                return {"status": "invalid_output", "answer": None, "steps": step, "invalid": invalid}
            messages += [{"role": "assistant", "content": msg.get("content") or ""}, {"role": "user", "content": CORRECTION % problem}]
            continue
        if msg.get("tool_calls"):
            messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": msg["tool_calls"]})
        else:
            messages.append({"role": "assistant", "content": msg.get("content") or ""})
        for cid, name, args in calls:
            if dry_run:
                ok, res = True, "[dry-run] %s(%s) was not executed" % (name, json.dumps(args, ensure_ascii=False))
            else:
                ok, res = run_tool(tools, name, args)
            res = res[:max_result]
            log.add("tool", step=step, name=name, args=args, ok=ok, result=res, dry_run=dry_run)
            if msg.get("tool_calls"):
                messages.append({"role": "tool", "tool_call_id": cid, "content": res})
            else:
                messages.append({"role": "user", "content": "Tool result (%s): %s" % ("ok" if ok else "error", res)})
    log.add("stop", reason="max_steps")
    return {"status": "max_steps", "answer": None, "steps": max_steps, "invalid": invalid}
