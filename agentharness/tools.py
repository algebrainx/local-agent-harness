from . import sandbox as sb


class Tool:
    def __init__(self, name, description, schema, fn):
        self.name, self.description, self.schema, self.fn = name, description, schema, fn

    def openai(self):
        return {"type": "function", "function": {"name": self.name, "description": self.description, "parameters": self.schema}}


def default_tools(box):
    obj = lambda props, req: {"type": "object", "properties": props, "required": req}
    s = {"type": "string"}
    tools = [
        Tool("read_file", "Read a text file inside the work folder.", obj({"path": s}, ["path"]), lambda a: box.read(a["path"])),
        Tool("list_dir", "List a folder inside the work folder.", obj({"path": s}, []), lambda a: "\n".join(box.listdir(a.get("path", ".")))),
        Tool("calculator", "Evaluate an arithmetic expression, e.g. 2*(3+4).", obj({"expression": s}, ["expression"]), lambda a: str(sb.calc(a["expression"]))),
    ]
    if box.allow_write:
        tools.append(Tool("write_file", "Write a text file inside the work folder.", obj({"path": s, "content": s}, ["path", "content"]), lambda a: box.write(a["path"], a["content"])))
    if box.allow_cmds:
        tools.append(Tool("run_command", "Run an allowed program. 'command' is a list: program first, then arguments.",
                          obj({"command": {"type": "array", "items": s}}, ["command"]), lambda a: box.run(a["command"])))
    return {t.name: t for t in tools}
