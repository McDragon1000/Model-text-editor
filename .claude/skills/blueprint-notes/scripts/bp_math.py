"""A small math dialect rendered to MathML Core (no JavaScript, no network). Standard library only.

Dialect (same inside $...$ and ```math blocks):
    {GB/s}  {bytes}       a unit: upright, muted, thin space before it. Never confused with a variable.
    1,000  38.6  10^9     numbers; ^ and _ take one atom or a (group), whose parens are dropped
    B  T  x_i             a single letter is an italic variable
    load  step            a longer word is upright text; max min log exp ln are functions
    a / b                 stacked fraction in blocks, a slash inline. Operands are one term each
                          (juxtaposed atoms, e.g. 10^9 {bytes}); wrap anything bigger in ( ).
    * x ×  · - + ≈ ≤ ≥ < > → ( ) ,    operators; * becomes ×, - becomes a true minus

Block form: one equation per line, aligned on its first relation (= ≈ < > ≤ ≥ →).
A line that starts with a relation continues the one above. `# text` at the end is a note
shown to the right (to the line below on phones). A blank line adds a gap.
"""
import html
import re

RELATIONS = {"=", "≈", "<", ">", "≤", "≥", "→"}
OPERATORS = RELATIONS | {"+", "−", "×", "·", ",", "÷"}
FUNCTIONS = {"max", "min", "log", "exp", "ln", "sqrt"}
ALIASES = {"*": "×", "-": "−", "<=": "≤", ">=": "≥", "~=": "≈", "->": "→"}

TOKEN = re.compile(r"""
    \s*(?:
      (?P<unit>\{[^}]*\})
    | (?P<num>\d[\d,]*(?:\.\d+)?(?<!,))
    | (?P<word>[A-Za-zµα-ωΑ-Ω]+)
    | (?P<op><=|>=|~=|->|[-+*/×·÷=≈≤≥<>→(),^_])
    )""", re.X)


class MathError(ValueError):
    pass


def tokenize(src):
    out, pos = [], 0
    src = src.rstrip()
    while pos < len(src):
        m = TOKEN.match(src, pos)
        if not m or m.end() == pos:
            raise MathError(f"can't read {src[pos:pos + 12]!r} in {src!r}")
        kind = m.lastgroup
        val = m.group(kind)
        if kind == "op":
            val = ALIASES.get(val, val)
        out.append((kind, val))
        pos = m.end()
    return out


# ---------------------------------------------------------------- parser → small tree
# nodes: ("num", s) ("unit", s) ("var", s) ("word", s) ("fn", s) ("op", s)
#        ("paren", node) ("row", [nodes]) ("sup"/"sub", base, script) ("frac", num, den)

class Parser:
    def __init__(self, toks):
        self.t, self.i = toks, 0

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else (None, None)

    def take(self):
        tok = self.peek()
        self.i += 1
        return tok

    def expr(self, stop=None):
        items = []
        while True:
            kind, val = self.peek()
            if kind is None or (kind == "op" and val == stop):
                return ("row", items)
            if kind == "op" and val in OPERATORS:
                self.take()
                items.append(("op", val))
            elif kind == "op" and val == "/":
                self.take()
                if not items or items[-1][0] == "op":
                    raise MathError("'/' needs something on its left")
                items[-1] = ("frac", items[-1], self.term())
            else:
                items.append(self.term())

    def term(self):
        parts = []
        while True:
            kind, val = self.peek()
            if kind is None or (kind == "op" and val not in ("(",)):
                break
            parts.append(self.factor())
        if not parts:
            raise MathError(f"expected a value, got {self.peek()[1]!r}")
        return parts[0] if len(parts) == 1 else ("row", parts)

    def factor(self):
        base = self.atom()
        while self.peek() in (("op", "^"), ("op", "_")):
            which = "sup" if self.take()[1] == "^" else "sub"
            script = self.atom()
            if script[0] == "paren":
                script = script[1]
            base = (which, base, script)
        return base

    def atom(self):
        kind, val = self.take()
        if kind == "num":
            return ("num", val)
        if kind == "unit":
            return ("unit", val[1:-1].strip())
        if kind == "word":
            if val in FUNCTIONS:
                return ("fn", val)
            return ("var", val) if len(val) == 1 else ("word", val)
        if (kind, val) == ("op", "("):
            inner = self.expr(stop=")")
            if self.take() != ("op", ")"):
                raise MathError("missing ')'")
            return ("paren", inner)
        if (kind, val) == ("op", "−"):          # unary minus
            return ("row", [("op", "−"), self.atom()])
        raise MathError(f"unexpected {val!r}")


def parse(src):
    p = Parser(tokenize(src))
    tree = p.expr()
    if p.i < len(p.t):
        raise MathError(f"unexpected {p.t[p.i][1]!r} in {src!r}")
    return tree


# ---------------------------------------------------------------- tree → MathML
THIN = '<mspace width="0.2em"/>'


def ml(node, stacked):
    k = node[0]
    e = html.escape
    if k == "num":
        return f"<mn>{e(node[1])}</mn>"
    if k == "unit":
        return f'<mtext class="mu">{e(node[1])}</mtext>'
    if k == "var":
        return f'<mi class="mv" mathvariant="normal">{e(node[1])}</mi>'
    if k == "word":
        return f'<mtext class="mw">{e(node[1])}</mtext>'
    if k == "fn":
        return f'<mi mathvariant="normal">{e(node[1])}</mi>'
    if k == "op":
        v = node[1]
        if v == ",":
            return '<mo separator="true">,</mo>'
        return f"<mo>{e(v)}</mo>"
    if k == "paren":
        return f'<mrow><mo>(</mo>{ml(node[1], stacked)}<mo>)</mo></mrow>'
    if k in ("sup", "sub"):
        tag = "msup" if k == "sup" else "msub"
        return f"<{tag}>{ml(node[1], stacked)}{ml(node[2], stacked)}</{tag}>"
    if k == "frac":
        num, den = node[1], node[2]
        if stacked:
            num = num[1] if num[0] == "paren" else num
            den = den[1] if den[0] == "paren" else den
            return f"<mfrac>{ml(num, stacked)}{ml(den, stacked)}</mfrac>"
        return f"<mrow>{ml(num, stacked)}<mo>/</mo>{ml(den, stacked)}</mrow>"
    if k == "row":
        out = []
        for j, ch in enumerate(node[1]):
            if j and ch[0] == "unit":
                out.append(THIN)
            out.append(ml(ch, stacked))
        return "<mrow>" + "".join(out) + "</mrow>"
    raise MathError(f"bad node {k}")


def to_mathml(src, stacked=False):
    body = ml(parse(src), stacked)
    return f'<math displaystyle="true">{body}</math>' if stacked else f"<math>{body}</math>"


def inline_math(src):
    """$...$ in running text: fractions as a slash, so line height stays even."""
    try:
        return f'<span class="m">{to_mathml(src)}</span>'
    except MathError as err:
        return f'<code class="m-err" title="{html.escape(str(err))}">{html.escape(src)}</code>'


# ---------------------------------------------------------------- ```math blocks
REL_SPLIT = re.compile(r"(<=|>=|~=|->|[=≈≤≥<>→])")


def split_line(line):
    """'lhs = rhs  # note' -> (lhs, rel, rhs, note). lhs is '' for a continuation line."""
    note = ""
    if "#" in line:
        line, note = line.split("#", 1)
    parts = REL_SPLIT.split(line, maxsplit=1)
    if len(parts) == 1:
        return "", "", line.strip(), note.strip()
    lhs, rel, rhs = parts
    return lhs.strip(), ALIASES.get(rel, rel), rhs.strip(), note.strip()


def math_block(text, title, inline_fn):
    """Render a ```math block. inline_fn renders note text (so notes may use `code` and $math$)."""
    rows = []
    for raw in text.split("\n"):
        if not raw.strip():
            rows.append('<div class="mgap"></div>')
            continue
        lhs, rel, rhs, note = split_line(raw)
        try:
            cl = to_mathml(lhs, True) if lhs else ""
            cr = to_mathml(rel, True) if rel else ""
            cx = to_mathml(rhs, True) if rhs else ""
        except MathError as err:
            from bp_common import warn
            warn(f"math: {err}")
            cl, cr, cx = "", "", f'<code class="m-err">{html.escape(raw.strip())}</code>'
        cn = f'<span class="mnote">{inline_fn(note)}</span>' if note else ""
        rows.append(f'<div class="ml">{cl}</div><div class="mr">{cr}</div>'
                    f'<div class="mx">{cx}</div><div class="mn">{cn}</div>')
    while rows and rows[-1] == '<div class="mgap"></div>':
        rows.pop()
    head = f'<div class="code-title">{html.escape(title)}</div>' if title else ""
    return f'<figure class="mathfig">{head}<div class="mgrid">{"".join(rows)}</div></figure>'
