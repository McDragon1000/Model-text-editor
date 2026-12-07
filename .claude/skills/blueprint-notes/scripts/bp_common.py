"""Shared pieces for the Blueprint Notes renderers: tokens, icons, CSS, code highlighting.

Standard library only (Python 3.8+).
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(os.path.dirname(HERE), "assets")

FONTS_LINK = (
    '<link rel="preconnect" href="https://fonts.googleapis.com">'
    '<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500'
    '&family=IBM+Plex+Sans:wght@400;500;600&family=IBM+Plex+Serif:ital,wght@0,400;0,600;1,400'
    '&display=swap" rel="stylesheet">'
)


FONTS_DIR = os.path.join(ASSETS, "fonts")
# (family, weight, style) for each file in assets/fonts/ (fontsource latin subsets, OFL)
LOCAL_FONTS = [
    ("IBM Plex Sans", 400, "normal"), ("IBM Plex Sans", 500, "normal"), ("IBM Plex Sans", 600, "normal"),
    ("IBM Plex Mono", 400, "normal"), ("IBM Plex Mono", 500, "normal"),
    ("IBM Plex Serif", 400, "normal"), ("IBM Plex Serif", 600, "normal"), ("IBM Plex Serif", 400, "italic"),
]


def local_font_file(family, weight, style):
    return f"{family.lower().replace(' ', '-')}-latin-{weight}-{style}.woff2"


def local_fonts_css(prefix):
    """@font-face rules for fonts served next to the site; prefix is the relative path to them."""
    return "".join(
        f"@font-face{{font-family:'{fam}';font-style:{st};font-weight:{w};font-display:swap;"
        f"src:url('{prefix}{local_font_file(fam, w, st)}') format('woff2');}}"
        for fam, w, st in LOCAL_FONTS)


def _read(name):
    with open(os.path.join(ASSETS, name), encoding="utf-8") as f:
        return f.read()


TOKENS = json.loads(_read("tokens.json"))
ICONS = json.loads(_read("icons.json"))
FIGURE_CSS = _read("figure.css")
PAGE_CSS = _read("page.css") + _read("mobile.css")
# eval pages only: tappable options + a "copy answers" bar (build_site passes it as extra_body)
QUIZ_HTML = (f'<div class="quiz-bar" hidden><span class="quiz-count"></span>'
             '<button type="button" class="quiz-clear">Clear</button>'
             '<button type="button" class="quiz-copy">Copy answers</button><code></code></div>'
             f'<style>{_read("quiz.css")}</style><script>{_read("quiz.js")}</script>')


def warn(msg):
    print(f"warning: {msg}", file=sys.stderr)


# ------------------------------------------------------------------ CSS variables
def _vars(theme_id):
    out = []
    for t in TOKENS["color"]["tokens"]:
        v = t["value"]
        val = v.get(theme_id) if isinstance(v, dict) else v
        if val is None and isinstance(v, dict):
            val = next(iter(v.values()))
        out.append(f"--{t['name']}:{val};")
    return "".join(out)


def _font_vars():
    return "".join(f"--font-{k}:{v};" for k, v in TOKENS["type"]["families"].items())


def theme_css_for_page():
    """Variables keyed by [data-theme]; dark is the default."""
    return (f':root,[data-theme="dark"]{{{_vars("dark")}color-scheme:dark;}}'
            f'[data-theme="light"]{{{_vars("light")}color-scheme:light;}}'
            f':root{{{_font_vars()}}}')


def theme_css_for_svg(scope=".bpfig"):
    """Variables for a standalone SVG: follows the viewer's colour scheme."""
    return (f'{scope}{{{_vars("dark")}{_font_vars()}}}'
            f'@media (prefers-color-scheme: light){{{scope}{{{_vars("light")}}}}}')


# ------------------------------------------------------------------ icons
def symbol_defs(names=None):
    names = names or list(ICONS)
    return "".join(f'<symbol id="i-{n}" viewBox="0 0 24 24">{ICONS[n]}</symbol>' for n in names if n in ICONS)


def check_icon(name):
    if name and name not in ICONS:
        warn(f"unknown icon '{name}'. Known: {', '.join(ICONS)}")
        return None
    return name


# ------------------------------------------------------------------ code highlighting
KW = {"auto", "for", "return", "if", "else", "while", "do", "explicit", "const", "constexpr", "void", "true", "false",
      "this", "new", "delete", "class", "struct", "public", "private", "protected", "using", "namespace", "template",
      "typename", "static", "noexcept", "break", "continue", "default", "operator", "nullptr", "throw", "try", "catch",
      "inline", "virtual", "override", "final", "enum", "switch", "case", "sizeof", "include", "define", "pragma",
      # pseudocode verbs used in theory blocks
      "loop", "lock", "unlock", "wait", "until", "OR", "AND", "NOT", "exit", "join"}
TYPES = {"std", "thread", "mutex", "condition_variable", "optional", "function", "unique_lock", "lock_guard",
         "vector", "span", "string", "array", "atomic", "int", "size_t", "float", "double", "bool", "char",
         "uint8_t", "uint16_t", "uint32_t", "uint64_t", "int32_t", "int64_t"}
_TOK = re.compile(r'(//[^\n]*|#[^\n]*)|("(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)\')|(\b\d+(?:\.\d+)?(?:[a-zA-Z]+)?\b)'
                  r'|([A-Za-z_~][A-Za-z0-9_]*)|(.)', re.S)


def esc(t):
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def highlight(code, lang=""):
    # an unlabelled fence is usually an ASCII diagram or output: don't colour it as code
    if lang in ("", "text", "txt", "output", "console", "shell", "sh", "bash"):
        return esc(code)
    out = []
    for m in _TOK.finditer(code):
        com, st, num, ident, other = m.groups()
        if com:
            if com.startswith("#") and not re.match(r"#\s*(include|define|pragma|if|endif|ifdef|ifndef)\b", com):
                out.append(esc(com[0]))  # a lone '#': not a comment
                out.append(highlight(com[1:], lang))
            else:
                out.append(f'<span class="tk-com">{esc(com)}</span>')
        elif st:
            out.append(f'<span class="tk-str">{esc(st)}</span>')
        elif num:
            out.append(f'<span class="tk-num">{num}</span>')
        elif ident:
            nxt = code[m.end():m.end() + 1]
            if ident in KW:
                out.append(f'<span class="tk-kw">{ident}</span>')
            elif ident in TYPES or (ident[0].isupper() and len(ident) > 1 and not ident.isupper()):
                out.append(f'<span class="tk-ty">{ident}</span>')
            elif nxt == "(":
                out.append(f'<span class="tk-fn">{ident}</span>')
            else:
                out.append(ident)
        else:
            out.append(esc(other))
    return "".join(out)
