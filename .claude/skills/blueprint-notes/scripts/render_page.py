#!/usr/bin/env python3
"""Render Blueprint Notes markdown to a styled, self-contained HTML page.

    python3 render_page.py notes/session04/s4-4-prefetcher.md     # → notes/html/s4-4-prefetcher.html
    python3 render_page.py notes/session04/                       # every .md in the folder + index.html
    python3 render_page.py notes/session04/ -o notes/html/

The markdown dialect is documented in reference/page-structure.md. Figures referenced as
![caption](figures/name.svg) are inlined; if figures/name.json exists and is newer than the
.svg, the .svg is re-rendered from it first. ```math blocks and $...$ go through bp_math.py
(MathML). Standard library only.
"""
import argparse
import html
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bp_common import FONTS_LINK, PAGE_CSS, FIGURE_CSS, esc, highlight, symbol_defs, theme_css_for_page, warn  # noqa: E402
import render_figure  # noqa: E402
from bp_math import inline_math, math_block  # noqa: E402

CALLOUTS = {
    "KEY": ("key", "idea", "main", "Key idea"),
    "QUESTION": ("ask", "question", "worker", "Question for you"),
    "NOTE": ("note", "idea", "muted", "Note"),
    "WARNING": ("warn", "warning", "alert", "Watch out"),
}


# ------------------------------------------------------------------ effort
# The effort scale (notes/effort.md): a run of 1-4 diamonds marks how long a task takes.
EFFORT = {
    1: "a few minutes; no code",
    2: "up to about 30 minutes; a number on paper or a small edit",
    3: "1-2 hours at a keyboard; write code and get tests green",
    4: "a lab: several sittings, up to about 10 hours",
}


def effort_badge(m):
    k = len(m.group(1))
    return f'<span class="effort e{k}" title="Effort {k}/4: {EFFORT[k]}">{"◆" * k}</span>'


# ------------------------------------------------------------------ inline
def inline(text):
    codes = []

    def keep_code(m):
        codes.append(f'<code>{esc(m.group(1))}</code>')
        return f"\x00{len(codes)-1}\x00"

    t = re.sub(r"`([^`]+)`", keep_code, text)

    def keep_math(m):
        codes.append(inline_math(m.group(1)))
        return f"\x00{len(codes)-1}\x00"

    t = re.sub(r"\$(?!\s)([^$\n]+?)(?<!\s)\$", keep_math, t)
    t = esc(t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<i>\1</i>", t)
    t = re.sub(r"(?<![\w])_(?!\s)(.+?)(?<!\s)_(?![\w])", r"<i>\1</i>", t)
    t = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", lambda m: f'<a href="{m.group(2)}">{m.group(1)}</a>', t)
    t = re.sub(r"(?<!◆)(◆{1,4})(?!◆)", effort_badge, t)
    t = t.replace("  \n", "<br>")
    return re.sub(r"\x00(\d+)\x00", lambda m: codes[int(m.group(1))], t)


# ------------------------------------------------------------------ blocks
class Ctx:
    def __init__(self, base_dir):
        self.base = base_dir
        self.fig_no = 0
        self.after_h1 = False
        self.todo_next = False
        self.eyebrow = None
        self.title = None


def ic(name, role):
    return f'<svg class="ico k-{role}" viewBox="0 0 24 24"><use href="#i-{name}"/></svg>'


# build_site.py sets this: mtimes in a fresh clone mean nothing, so always render from the .json
ALWAYS_RENDER = False


def figure(ctx, alt, src):
    path = os.path.normpath(os.path.join(ctx.base, src))
    stem, ext = os.path.splitext(path)
    spec = stem + ".json"
    stale = not os.path.exists(stem + ".svg") or os.path.getmtime(spec) > os.path.getmtime(stem + ".svg") if os.path.exists(spec) else False
    if os.path.exists(spec) and (ALWAYS_RENDER or stale):
        svg = render_figure.render_file(spec, standalone=True)
        with open(stem + ".svg", "w", encoding="utf-8") as f:
            f.write(svg + "\n")
        print(f"rendered {stem}.svg", file=sys.stderr)
    if ext == ".json":
        path = stem + ".svg"
    if not os.path.exists(path):
        warn(f"figure not found: {src}")
        return f'<p class="caption">[missing figure: {esc(src)}]</p>'
    if path.endswith(".svg"):
        svg = open(path, encoding="utf-8").read()
        svg = re.sub(r"<style>.*?</style>", "", svg, flags=re.S)  # the page supplies theme + figure CSS
        svg = re.sub(r"<\?xml[^>]*>", "", svg)
        body = svg
    else:
        body = f'<img src="{esc(src)}" alt="{esc(alt)}" style="max-width:100%">'
    ctx.fig_no += 1
    cap = inline(alt)
    if not re.match(r"Fig\.", alt):
        cap = f"Fig. {ctx.fig_no} &nbsp;{cap}"
    mw = re.search(r'<svg[^>]*\bwidth="(\d+)', body) if path.endswith(".svg") else None
    narrow = bool(mw) and int(mw.group(1)) <= 360  # fits a phone: no scrolling, no hint
    hint = '<p class="fighint">Scroll sideways, or turn your phone to see it whole</p>' if path.endswith(".svg") and not narrow else ""
    return f'<div class="figure"><div class="figscroll">{body}</div>{hint}<p class="caption">{cap}</p></div>'


def parse_table(lines):
    rows = [[c.strip() for c in l.strip().strip("|").split("|")] for l in lines]
    head, body = rows[0], rows[2:]
    cls = ""
    first = head[0].lower()
    if first in ("term", "terms", "name"):
        cls = "terms"
    elif first in ("design rule", "rule", "if you skip"):
        cls = "why"
    th = "".join(f"<th>{inline(c)}</th>" for c in head)
    trs = "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in body)
    return f'<table class="{cls}"><thead><tr>{th}</tr></thead><tbody>{trs}</tbody></table>'


MAX_CODE_COLS = 46  # fits a 375 px phone at the mobile code size (11 px)
# build_site.py turns this off for the older notebook pages, which are rendered as written
WARN_CODE_WIDTH = True
LIST_RE = re.compile(r"^(\s*)([-*]|\d+[.)])\s+(.*)$")


def parse_list(lines, ctx):
    m = LIST_RE.match(lines[0])
    ordered = m.group(2)[0].isdigit()
    base = len(m.group(1))
    items, cur = [], None
    for l in lines:
        mm = LIST_RE.match(l)
        if mm and len(mm.group(1)) == base:
            cur = [mm.group(3)]
            items.append(cur)
        else:
            cur.append(l[base + 2:] if l.startswith(" " * (base + 2)) else l.strip())
    tag = "ol" if ordered else "ul"
    cls = ' class="todo"' if (ordered and ctx.todo_next) else ""
    if ordered and ctx.todo_next:
        ctx.todo_next = False
    inner = []
    for it in items:
        content = blocks(it, ctx)
        if content.startswith("<p>") and content.count("<p>") == 1:
            content = content[3:].replace("</p>", "", 1)
        inner.append(f"<li><span>{content}</span></li>" if cls else f"<li>{content}</li>")
    return f"<{tag}{cls}>{''.join(inner)}</{tag}>"


def blocks(lines, ctx):
    out, i, n = [], 0, len(lines)
    para = []

    def flush():
        if para:
            text = " ".join(x.strip() for x in para)
            if ctx.after_h1:
                out.append(f'<p class="lead">{inline(text)}</p>')
                ctx.after_h1 = False
            else:
                out.append(f"<p>{inline(text)}</p>")
            para.clear()

    while i < n:
        l = lines[i]
        s = l.strip()
        if not s:
            flush(); i += 1; continue
        # html comment (eyebrow or ignored)
        if s.startswith("<!--"):
            flush()
            j = i
            while j < n and "-->" not in lines[j]:
                j += 1
            com = " ".join(lines[i:j + 1])
            m = re.search(r"<!--\s*eyebrow:\s*(.*?)\s*-->", com)
            if m:
                ctx.eyebrow = m.group(1)
                out.append(f'<p class="eyebrow">{inline(ctx.eyebrow)}</p>')
            i = j + 1; continue
        # fenced code
        m = re.match(r"^```\s*([\w+-]*)\s*(?:title=\"([^\"]*)\")?\s*$", s)
        if m:
            flush()
            lang, title = m.group(1), m.group(2)
            j = i + 1
            while j < n and not lines[j].strip().startswith("```"):
                j += 1
            code = "\n".join(lines[i + 1:j])
            if lang == "math":
                out.append(math_block(code, title, inline))
                i = j + 1; continue
            for ln in code.split("\n"):
                if WARN_CODE_WIDTH and len(ln) > MAX_CODE_COLS:
                    warn(f"code line longer than {MAX_CODE_COLS} columns will scroll: {ln.strip()[:50]}...")
            head = f'<div class="code-title">{esc(title)}</div>' if title else ""
            out.append(f'<figure class="codefig">{head}<pre><code>{highlight(code, lang)}</code></pre></figure>')
            i = j + 1; continue
        # horizontal rule
        if re.match(r"^(-{3,}|\*{3,}|_{3,})$", s):
            flush()
            out.append('<hr class="rule">')
            i += 1; continue
        # heading
        m = re.match(r"^(#{1,4})\s+(.*)$", s)
        if m:
            flush()
            lvl, text = len(m.group(1)), m.group(2).strip()
            mref = re.match(r"^reference\s*(?:[:·—-]\s*(.*))?$", text, re.I)
            if lvl == 2 and mref:
                sub = mref.group(1) or "Details for later"
                sub = sub[:1].upper() + sub[1:]
                out.append('<details class="ref" open><summary><span class="eyebrow">Reference</span>'
                           f'<span class="t">{inline(sub)}</span></summary>')
                rest = blocks(lines[i + 1:], ctx)
                out.append(rest + "</details>")
                return "\n".join(out)
            if lvl == 1:
                ctx.title = ctx.title or re.sub(r"[`*]", "", text)
                ctx.after_h1 = True
            ctx.todo_next = lvl == 2 and text.lower().startswith("your turn")
            out.append(f"<h{lvl}>{inline(text)}</h{lvl}>")
            i += 1; continue
        # figure: an image alone on its line
        m = re.match(r"^!\[(.*)\]\(([^)]+)\)$", s)
        if m:
            flush()
            out.append(figure(ctx, m.group(1), m.group(2)))
            i += 1; continue
        # table
        if s.startswith("|") and i + 1 < n and re.match(r"^\|?\s*:?-{3,}", lines[i + 1].strip()):
            flush()
            j = i
            while j < n and lines[j].strip().startswith("|"):
                j += 1
            out.append(parse_table(lines[i:j]))
            i = j; continue
        # blockquote / callout / status
        if s.startswith(">"):
            flush()
            j = i
            q = []
            while j < n and lines[j].strip().startswith(">"):
                q.append(re.sub(r"^\s*> ?", "", lines[j]))
                j += 1
            m = re.match(r"^\[!(\w+)\]\s*(.*)$", q[0].strip()) if q else None
            kind = m.group(1).upper() if m else None
            if kind == "STATUS":
                chips = []
                for item in q[1:]:
                    mm = re.match(r"^\s*-\s*(ok|red|info|effort)?\s*:?\s*(.*)$", item)
                    if mm and mm.group(2):
                        k = mm.group(1) or "info"
                        icn = {"ok": ("check", "signal"), "red": ("test", "alert"), "info": ("clock", "muted"),
                               "effort": ("clock", "worker")}[k]
                        chips.append(f'<span class="chip {k}">{ic(*icn)}{inline(mm.group(2))}</span>')
                out.append(f'<div class="status">{"".join(chips)}</div>')
            elif kind in CALLOUTS:
                cls, icn, role, default = CALLOUTS[kind]
                label = m.group(2).strip() or default
                body = blocks(q[1:], ctx)
                out.append(f'<div class="callout {cls}"><div class="head">{ic(icn, role)}{esc(label)}</div>{body}</div>')
            else:
                out.append(f'<div class="callout note">{blocks(q, ctx)}</div>')
            i = j; continue
        # list
        if LIST_RE.match(l):
            flush()
            j = i + 1
            while j < n and (LIST_RE.match(lines[j]) or (lines[j].startswith("  ") and lines[j].strip()) or
                             (not lines[j].strip() and j + 1 < n and (lines[j + 1].startswith("  ") or LIST_RE.match(lines[j + 1])))):
                j += 1
            out.append(parse_list([x for x in lines[i:j] if x.strip()], ctx))
            i = j; continue
        para.append(l)
        i += 1
    flush()
    return "\n".join(out)


TOGGLE_JS = """<script>
(function(){var k='bp-theme',r=document.documentElement,s=null;
try{s=localStorage.getItem(k);}catch(e){}
if(!s){s=(window.matchMedia&&matchMedia('(prefers-color-scheme: light)').matches)?'light':'dark';}
r.setAttribute('data-theme',s);
document.addEventListener('DOMContentLoaded',function(){var b=document.querySelector('.toggle');if(!b)return;
var lab=function(){b.textContent=r.getAttribute('data-theme')==='dark'?'Light':'Dark';};lab();
b.addEventListener('click',function(){var n=r.getAttribute('data-theme')==='dark'?'light':'dark';r.setAttribute('data-theme',n);lab();try{localStorage.setItem(k,n);}catch(e){}});});
})();
</script>"""


def page(md_text, base_dir, nav=None, fonts_html=FONTS_LINK, crumbs=None, extra_body=""):
    """nav = (prev, up, next): prev/next are (title, href) or None; up is an href or (label, href).
    crumbs = [(label, href or None), ...] shown above the page. extra_body is appended inside the article."""
    ctx = Ctx(base_dir)
    lines = md_text.replace("\r\n", "\n").split("\n")
    body = blocks(lines, ctx)
    title = ctx.title or "Notes"
    navhtml = ""
    if nav:
        prev, up, nxt = nav
        if isinstance(up, str):
            up = ("All notes", up)
        navhtml = ('<nav class="nav">' + (f'<a href="{prev[1]}">← {esc(prev[0])}</a>' if prev else "<span></span>") +
                   (f'<a href="{up[1]}">{esc(up[0])}</a>' if up else "") +
                   (f'<a href="{nxt[1]}">{esc(nxt[0])} →</a>' if nxt else "<span></span>") + "</nav>")
    crumbhtml = ""
    if crumbs:
        parts = [f'<a href="{h}">{esc(l)}</a>' if h else esc(l) for l, h in crumbs]
        crumbhtml = '<nav class="crumbs">' + '<span class="sep">/</span>'.join(parts) + "</nav>\n"
    return f"""<!DOCTYPE html>
<html lang="en" data-theme="dark"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title>{fonts_html}
<style>{theme_css_for_page()}{PAGE_CSS}{FIGURE_CSS}</style>{TOGGLE_JS}</head>
<body><button class="toggle" type="button">Light</button>
<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>{symbol_defs()}</defs></svg>
{crumbhtml}<article class="page">
{body}{extra_body}
</article>{navhtml}
</body></html>
"""


def title_of(md):
    m = re.search(r"^#\s+(.*)$", md, re.M)
    return re.sub(r"[`*]", "", m.group(1)).strip() if m else None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src", help="a .md file or a folder of them")
    ap.add_argument("-o", "--out", help="output .html file, or folder (default: <notes root>/html/)")
    args = ap.parse_args()
    src = os.path.abspath(args.src)
    files = sorted(os.path.join(src, f) for f in os.listdir(src) if f.endswith(".md")) if os.path.isdir(src) else [src]
    if not files:
        raise SystemExit("no .md files found")
    first_dir = os.path.dirname(files[0])
    if args.out and args.out.endswith(".html") and len(files) == 1:
        targets = [os.path.abspath(args.out)]
    else:
        out_dir = os.path.abspath(args.out) if args.out else os.path.join(os.path.dirname(first_dir) if os.path.isdir(src) else first_dir, "html")
        targets = [os.path.join(out_dir, os.path.splitext(os.path.basename(f))[0] + ".html") for f in files]
    texts = [open(f, encoding="utf-8").read() for f in files]
    titles = [title_of(t) or os.path.basename(f) for t, f in zip(texts, files)]
    multi = len(files) > 1
    for k, (f, t, out) in enumerate(zip(files, texts, targets)):
        nav = None
        if multi:
            prev = (titles[k - 1], os.path.basename(targets[k - 1])) if k > 0 else None
            nxt = (titles[k + 1], os.path.basename(targets[k + 1])) if k + 1 < len(files) else None
            nav = (prev, "index.html", nxt)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(page(t, os.path.dirname(f), nav))
        print(out)
    if multi:
        items = "".join(f'<li><a href="{os.path.basename(o)}">{esc(ti)}</a></li>' for ti, o in zip(titles, targets))
        idx = os.path.join(os.path.dirname(targets[0]), "index.html")
        md = "# Notes\n"
        h = page(md, first_dir).replace("<h1>Notes</h1>", f'<h1>Notes</h1><ul class="index">{items}</ul>')
        with open(idx, "w", encoding="utf-8") as fh:
            fh.write(h)
        print(idx)


if __name__ == "__main__":
    main()
