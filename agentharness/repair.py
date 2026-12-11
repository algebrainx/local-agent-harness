"""Lenient JSON parsing and schema validation for the output of small local models.

Small models often return almost-JSON: markdown fences, single quotes, trailing commas,
unquoted keys, Python literals (True/None), comments, or output cut off mid-object.
`extract` finds the first JSON value in free text and parses it leniently.
"""
import re

_ESC = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "/": "/", "\\": "\\", '"': '"', "'": "'"}
_LIT = {"true": True, "false": False, "null": None, "none": None}
_BARE_END = set(",:}]{[\"'")


class _Parser:
    def __init__(self, s, i=0):
        self.s, self.i = s, i

    def ws(self):
        s = self.s
        while self.i < len(s):
            if s[self.i].isspace():
                self.i += 1
            elif s.startswith("//", self.i) or s[self.i] == "#":
                j = s.find("\n", self.i)
                self.i = len(s) if j < 0 else j + 1
            elif s.startswith("/*", self.i):
                j = s.find("*/", self.i + 2)
                self.i = len(s) if j < 0 else j + 2
            else:
                break

    def end(self):
        return self.i >= len(self.s)

    def value(self):
        self.ws()
        if self.end():
            return None
        c = self.s[self.i]
        if c == "{":
            return self.obj()
        if c == "[":
            return self.arr()
        if c in "\"'\u201c\u2018":
            return self.string()
        return self.bare()

    def obj(self):
        self.i += 1
        out = {}
        while True:
            self.ws()
            if self.end():
                return out
            if self.s[self.i] == "}":
                self.i += 1
                return out
            if self.s[self.i] == ",":
                self.i += 1
                continue
            start = self.i
            key = self.value()
            if not isinstance(key, str):
                key = str(key)
            self.ws()
            if not self.end() and self.s[self.i] in ":=":
                self.i += 1
                out[key] = self.value()
            else:
                out[key] = None
            if self.i == start:
                raise ValueError("cannot parse object at %d" % start)

    def arr(self):
        self.i += 1
        out = []
        while True:
            self.ws()
            if self.end():
                return out
            c = self.s[self.i]
            if c == "]":
                self.i += 1
                return out
            if c == ",":
                self.i += 1
                continue
            start = self.i
            out.append(self.value())
            if self.i == start:
                raise ValueError("cannot parse array at %d" % start)

    def string(self):
        q = self.s[self.i]
        close = {"\u201c": "\u201d", "\u2018": "\u2019"}.get(q, q)
        self.i += 1
        buf = []
        s = self.s
        while self.i < len(s):
            c = s[self.i]
            if c == "\\" and self.i + 1 < len(s):
                n = s[self.i + 1]
                if n == "u" and re.match(r"[0-9a-fA-F]{4}", s[self.i + 2:self.i + 6]):
                    buf.append(chr(int(s[self.i + 2:self.i + 6], 16)))
                    self.i += 6
                    continue
                buf.append(_ESC.get(n, n))
                self.i += 2
                continue
            if c == close or (q in "\"'" and c == q):
                self.i += 1
                return "".join(buf)
            buf.append(c)
            self.i += 1
        return "".join(buf)  # truncated string

    def bare(self):
        start = self.i
        s = self.s
        while self.i < len(s) and not s[self.i].isspace() and s[self.i] not in _BARE_END:
            self.i += 1
        tok = s[start:self.i]
        if not tok:
            raise ValueError("unexpected character %r at %d" % (s[start:start + 1], start))
        low = tok.lower()
        if low in _LIT:
            return _LIT[low]
        try:
            return int(tok)
        except ValueError:
            pass
        try:
            return float(tok)
        except ValueError:
            return tok


def extract(text):
    """Parse the first JSON-like object or array found in text. Raises ValueError if none."""
    if not isinstance(text, str):
        raise ValueError("text must be a string")
    m = re.search(r"[{\[]", text)
    if not m:
        raise ValueError("no JSON object found")
    return _Parser(text, m.start()).value()


def validate(obj, schema, path="$"):
    """Validate against a JSON-Schema subset (type, properties, required, enum, items). Returns a list of errors."""
    errs = []
    t = schema.get("type")
    kinds = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}
    if t == "integer":
        if not isinstance(obj, int) or isinstance(obj, bool):
            return ["%s: expected integer" % path]
    elif t == "number":
        if not isinstance(obj, (int, float)) or isinstance(obj, bool):
            return ["%s: expected number" % path]
    elif t in kinds:
        if not isinstance(obj, kinds[t]):
            return ["%s: expected %s" % (path, t)]
    if "enum" in schema and obj not in schema["enum"]:
        errs.append("%s: must be one of %s" % (path, schema["enum"]))
    if isinstance(obj, dict):
        for r in schema.get("required", []):
            if r not in obj:
                errs.append("%s: missing required '%s'" % (path, r))
        for k, sub in schema.get("properties", {}).items():
            if k in obj:
                errs += validate(obj[k], sub, "%s.%s" % (path, k))
    if isinstance(obj, list) and "items" in schema:
        for n, it in enumerate(obj):
            errs += validate(it, schema["items"], "%s[%d]" % (path, n))
    return errs
