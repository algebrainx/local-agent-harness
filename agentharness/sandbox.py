"""Safe building blocks for tools: confined file access, allowlisted commands, safe math."""
import ast, operator, os, subprocess


class SandboxError(Exception):
    pass


class Sandbox:
    """All file access stays inside `root`. Writing and commands are OFF unless enabled."""

    def __init__(self, root, allow_write=False, allow_cmds=(), max_bytes=200_000, timeout=10):
        self.root = os.path.realpath(root)
        self.allow_write = allow_write
        self.allow_cmds = tuple(allow_cmds)
        self.max_bytes = max_bytes
        self.timeout = timeout

    def resolve(self, path):
        if not isinstance(path, str) or not path or "\x00" in path:
            raise SandboxError("invalid path")
        full = os.path.realpath(os.path.join(self.root, path))
        try:
            inside = os.path.commonpath([full, self.root]) == self.root
        except ValueError:
            inside = False
        if not inside:
            raise SandboxError("path escapes the sandbox: %s" % path)
        return full

    def read(self, path):
        p = self.resolve(path)
        if not os.path.isfile(p):
            raise SandboxError("not a file: %s" % path)
        with open(p, "rb") as f:
            data = f.read(self.max_bytes + 1)
        text = data[: self.max_bytes].decode("utf-8", "replace")
        return text + ("\n[truncated]" if len(data) > self.max_bytes else "")

    def write(self, path, content):
        if not self.allow_write:
            raise SandboxError("writing is disabled (start with --allow-write)")
        if len(content.encode("utf-8")) > self.max_bytes:
            raise SandboxError("content too large")
        p = self.resolve(path)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
        return "wrote %d bytes to %s" % (len(content.encode("utf-8")), path)

    def listdir(self, path="."):
        p = self.resolve(path)
        if not os.path.isdir(p):
            raise SandboxError("not a directory: %s" % path)
        return sorted(e + ("/" if os.path.isdir(os.path.join(p, e)) else "") for e in os.listdir(p))

    def run(self, argv):
        if not self.allow_cmds:
            raise SandboxError("running commands is disabled (start with --allow-cmd NAME)")
        if not isinstance(argv, list) or not argv or not all(isinstance(a, str) for a in argv):
            raise SandboxError("command must be a non-empty list of strings")
        if argv[0] not in self.allow_cmds:
            raise SandboxError("command not allowed: %s (allowed: %s)" % (argv[0], ", ".join(self.allow_cmds)))
        try:
            r = subprocess.run(argv, cwd=self.root, capture_output=True, timeout=self.timeout, shell=False)
        except subprocess.TimeoutExpired:
            raise SandboxError("command timed out after %ss" % self.timeout)
        except OSError as e:
            raise SandboxError("cannot run command: %s" % e)
        out = (r.stdout + r.stderr)[: self.max_bytes].decode("utf-8", "replace")
        return "exit code %d\n%s" % (r.returncode, out)


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow,
        ast.USub: operator.neg, ast.UAdd: operator.pos}


def calc(expr):
    """Evaluate an arithmetic expression without eval()."""
    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and abs(b) > 100:
                raise SandboxError("exponent too large")
            return _OPS[type(n.op)](a, b)
        if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.operand))
        raise SandboxError("unsupported expression")
    try:
        return ev(ast.parse(expr.strip(), mode="eval"))
    except SyntaxError:
        raise SandboxError("invalid expression")
    except ZeroDivisionError:
        raise SandboxError("division by zero")
