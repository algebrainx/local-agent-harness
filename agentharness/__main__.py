import argparse, json, os, sys, time

from . import __version__, agent, repair, sandbox, tools


def main(argv=None):
    p = argparse.ArgumentParser(prog="agentharness", description="A safe agent loop for small local models.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="run a task with a local model")
    r.add_argument("task")
    r.add_argument("--base-url", default="http://localhost:11434/v1", help="OpenAI-compatible endpoint (Ollama default)")
    r.add_argument("--model", required=True)
    r.add_argument("--mode", default="auto", choices=["auto", "native", "text"])
    r.add_argument("--root", default=".", help="work folder; file tools cannot leave it")
    r.add_argument("--allow-write", action="store_true")
    r.add_argument("--allow-cmd", action="append", default=[], metavar="PROGRAM")
    r.add_argument("--dry-run", action="store_true", help="show which tool calls the model would make, but run none of them")
    r.add_argument("--max-steps", type=int, default=8)
    r.add_argument("--log", default=None, help="JSONL transcript path (default: runs/<time>.jsonl)")

    f = sub.add_parser("repair", help="repair JSON from stdin (try it on your model's output)")
    f.add_argument("--schema", help="optional JSON schema file to validate against")

    sub.add_parser("tools", help="list built-in tools")
    a = p.parse_args(argv)

    if a.cmd == "repair":
        try:
            obj = repair.extract(sys.stdin.read())
        except ValueError as e:
            print("error:", e, file=sys.stderr)
            return 2
        print(json.dumps(obj, ensure_ascii=False, indent=1))
        if a.schema:
            errs = repair.validate(obj, json.load(open(a.schema, encoding="utf-8")))
            for e in errs:
                print("schema:", e, file=sys.stderr)
            return 1 if errs else 0
        return 0

    box = sandbox.Sandbox(getattr(a, "root", "."), getattr(a, "allow_write", False), getattr(a, "allow_cmd", []))
    toolset = tools.default_tools(box)
    if a.cmd == "tools":
        for t in toolset.values():
            print("%-12s %s" % (t.name, t.description))
        return 0

    if not os.path.isdir(a.root):
        print("root folder not found: %s" % a.root, file=sys.stderr)
        return 2
    logpath = a.log or os.path.join("runs", time.strftime("%Y%m%d-%H%M%S") + ".jsonl")
    try:
        res = agent.run(a.task, toolset, a.base_url, a.model, a.mode, a.max_steps, log=agent.Log(logpath), dry_run=a.dry_run)
    except OSError as e:
        print("cannot reach the model server at %s: %s" % (a.base_url, e), file=sys.stderr)
        return 2
    print(res["answer"] if res["status"] == "ok" else "stopped: %s" % res["status"])
    print("(steps: %d, invalid replies: %d, log: %s)" % (res["steps"], res["invalid"], logpath), file=sys.stderr)
    return 0 if res["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
