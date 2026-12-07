#!/usr/bin/env python3
"""Build the whole notes website from notes/ into a static folder.

    python3 build_site.py notes -o site

What it picks up in the notes root (anything missing is simply skipped):

    course-map.md            → index.html (home: the course map + a card per session)
    sessionNN.md             → sessionNN/notebook.html   (the running notebook, rendered as written)
    sessionNN/*.md           → sessionNN/<name>.html     (Blueprint step pages, natural order)
    sessionNN-eval.md        → sessionNN/eval.html
    effort.md, cheatsheet.md, evaluations.md → reference/<name>.html

Reading order (previous/next links) runs through every session: notebook, step pages, evaluation.
Fonts are copied next to the pages (no third-party requests). Figures are always re-rendered from
their .json specs. Standard library only, so it runs on a stock CI image.
"""
import argparse
import os
import re
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bp_common import FONTS_DIR, LOCAL_FONTS, QUIZ_HTML, esc, local_font_file, local_fonts_css, warn  # noqa: E402
import render_page  # noqa: E402

SITE_NAME = "LLM from scratch · notes"
REFERENCE = [("effort.md", "effort.html"), ("cheatsheet.md", "cheatsheet.html"),
             ("evaluations.md", "evaluations.html")]


def natural_key(name):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", name)]


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def h1_of(md):
    m = re.search(r"^#\s+(.*)$", md, re.M)
    return re.sub(r"[`*]", "", m.group(1)).strip() if m else None


def goal_of(md):
    """The first paragraph after the title, if it states the session's goal."""
    m = re.search(r"^#\s+.*\n+((?:.+\n)+)", md, re.M)
    if not m:
        return None
    para = " ".join(l.strip() for l in m.group(1).splitlines())
    if not para.lower().startswith("goal:"):
        return None
    para = re.sub(r"\s*\(Course map:.*?\)\s*$", "", para)
    para = para[5:].strip()
    return para[:1].upper() + para[1:]


def with_eyebrow(md, eyebrow):
    return md if "<!-- eyebrow:" in md else f"<!-- eyebrow: {eyebrow} -->\n{md}"


class Site:
    def __init__(self, notes, out):
        self.notes, self.out = notes, out
        self.pages = []      # reading order: dicts with src, href (site-relative), title, eyebrow, session
        self.links = {}      # notes-relative .md path → site-relative href
        self.sessions = []   # (n, title, goal, [page dicts])

    # ---------------------------------------------------------- discovery
    def discover(self):
        nums = set()
        for name in os.listdir(self.notes):
            m = re.match(r"^session(\d+)(?:-eval)?(?:\.md)?$", name)
            if m:
                nums.add(int(m.group(1)))
        for n in sorted(nums):
            tag = f"session{n:02d}"
            group = []
            nb = os.path.join(self.notes, tag + ".md")
            if os.path.isfile(nb):
                group.append(self.add(nb, f"{tag}/notebook.html", f"Session {n} · Notebook", n))
            step_dir = os.path.join(self.notes, tag)
            if os.path.isdir(step_dir):
                for f in sorted((f for f in os.listdir(step_dir) if f.endswith(".md")), key=natural_key):
                    group.append(self.add(os.path.join(step_dir, f), f"{tag}/{f[:-3]}.html", None, n))
            ev = os.path.join(self.notes, tag + "-eval.md")
            if os.path.isfile(ev):
                group.append(self.add(ev, f"{tag}/eval.html", f"Session {n} · Evaluation", n))
            if not group:
                continue
            md = read(nb) if os.path.isfile(nb) else ""
            title = h1_of(md) or f"Session {n}"
            title = re.sub(r"^Session\s+\d+\s*[—–-]\s*", "", title)
            self.sessions.append((n, title, goal_of(md), group))
        for src, dst in REFERENCE:
            p = os.path.join(self.notes, src)
            if os.path.isfile(p):
                self.add(p, f"reference/{dst}", "Reference", None)
        cm = os.path.join(self.notes, "course-map.md")
        if os.path.isfile(cm):
            self.links["course-map.md"] = "index.html"

    def add(self, src, href, eyebrow, session):
        md = read(src)
        pg = {"src": src, "href": href, "title": h1_of(md) or os.path.basename(src),
              "eyebrow": eyebrow, "session": session}
        self.pages.append(pg)
        self.links[os.path.relpath(src, self.notes).replace(os.sep, "/")] = href
        return pg

    # ---------------------------------------------------------- rendering helpers
    @staticmethod
    def rel(from_href, to_href):
        up = "../" * from_href.count("/")
        return up + to_href

    def fix_links(self, md, page_href, src):
        """Point [text](x.md) links at the built pages."""
        def sub(m):
            target = m.group(2)
            if re.match(r"^[a-z]+:", target) or not target.split("#")[0].endswith(".md"):
                return m.group(0)
            path, _, frag = target.partition("#")
            key = os.path.normpath(os.path.join(os.path.relpath(os.path.dirname(src), self.notes), path)).replace(os.sep, "/")
            key = key[len("notes/"):] if key.startswith("notes/") else key
            href = self.links.get(key)
            if not href:
                warn(f"{os.path.relpath(src, self.notes)}: link to {target} has no page")
                return m.group(0)
            return f"[{m.group(1)}]({self.rel(page_href, href)}{'#' + frag if frag else ''})"
        return re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", sub, md)

    def fonts(self, href):
        return f"<style>{local_fonts_css(self.rel(href, 'fonts/'))}</style>"

    def write(self, href, html):
        path = os.path.join(self.out, href)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        print(path)

    def crumbs(self, href, session, title):
        c = [("Notes", self.rel(href, "index.html"))]
        if session is not None:
            c.append((f"Session {session}", self.rel(href, f"session{session:02d}/index.html")))
        elif href.startswith("reference/"):
            c.append(("Reference", None))
        c.append((title, None))
        return c

    # ---------------------------------------------------------- pages
    def build_pages(self):
        for k, pg in enumerate(self.pages):
            href = pg["href"]
            md = self.fix_links(read(pg["src"]), href, pg["src"])
            if pg["eyebrow"]:
                md = with_eyebrow(md, pg["eyebrow"])
            prev = self.pages[k - 1] if k > 0 else None
            nxt = self.pages[k + 1] if k + 1 < len(self.pages) else None
            up = (f"Session {pg['session']}", self.rel(href, f"session{pg['session']:02d}/index.html")) \
                if pg["session"] is not None else ("All notes", self.rel(href, "index.html"))
            nav = ((prev["title"], self.rel(href, prev["href"])) if prev else None, up,
                   (nxt["title"], self.rel(href, nxt["href"])) if nxt else None)
            short = "Notebook" if href.endswith("notebook.html") else "Evaluation" if href.endswith("eval.html") \
                else pg["title"]
            # the 46-column rule is for Blueprint step pages; older notes are rendered as written
            render_page.WARN_CODE_WIDTH = os.path.dirname(pg["src"]) != self.notes
            html = render_page.page(md, os.path.dirname(pg["src"]), nav, fonts_html=self.fonts(href),
                                    crumbs=self.crumbs(href, pg["session"], short),
                                    extra_body=QUIZ_HTML if href.endswith("eval.html") else "")
            self.write(href, html)

    def card(self, from_href, n, title, goal, group):
        idx = self.rel(from_href, f"session{n:02d}/index.html")
        steps = [p for p in group if not p["href"].endswith(("notebook.html", "eval.html"))]
        links = []
        for p in group:
            if p["href"].endswith("notebook.html"):
                links.append(f'<a href="{self.rel(from_href, p["href"])}">Notebook</a>')
        if steps:
            links.append(f'<a href="{idx}">{len(steps)} step page{"s" if len(steps) > 1 else ""}</a>')
        for p in group:
            if p["href"].endswith("eval.html"):
                links.append(f'<a href="{self.rel(from_href, p["href"])}">Evaluation</a>')
        d = f'<div class="d">{render_page.inline(goal)}</div>' if goal else ""
        return (f'<li><a class="t" href="{idx}">Session {n} · {esc(title)}</a>{d}'
                f'<div class="links">{"".join(links)}</div></li>')

    def build_session_indexes(self):
        for n, title, goal, group in self.sessions:
            href = f"session{n:02d}/index.html"
            items = []
            for p in group:
                kind = "Notebook · everything as it was written during the session" if p["href"].endswith("notebook.html") \
                    else "Evaluation" if p["href"].endswith("eval.html") else "Step page"
                items.append(f'<li><a class="t" href="{self.rel(href, p["href"])}">{esc(p["title"])}</a>'
                             f'<div class="d">{esc(kind)}</div></li>')
            md = f"<!-- eyebrow: Session {n} -->\n# {title}\n"
            if goal:
                md += f"\n{goal}\n"
            body = f'<ul class="sessions">{"".join(items)}</ul>'
            nav = (None, ("All notes", self.rel(href, "index.html")), None)
            html = render_page.page(md, self.notes, nav, fonts_html=self.fonts(href),
                                    crumbs=self.crumbs(href, None, f"Session {n}"), extra_body=body)
            self.write(href, html)

    def build_home(self):
        href = "index.html"
        cards = "".join(self.card(href, *s) for s in self.sessions)
        refs = "".join(f'<li><a class="t" href="{p["href"]}">{esc(p["title"])}</a></li>'
                       for p in self.pages if p["href"].startswith("reference/"))
        extra = f'<h2>Sessions</h2><ul class="sessions">{cards}</ul>'
        if refs:
            extra += f'<h2>Reference</h2><ul class="sessions">{refs}</ul>'
        cm = os.path.join(self.notes, "course-map.md")
        if os.path.isfile(cm):
            # sessions first (what you open most), then the course map, its title demoted under the page's
            md = re.sub(r"^# ", "## ", self.fix_links(read(cm), href, cm), count=1, flags=re.M)
            extra += render_page.blocks(md.split("\n"), render_page.Ctx(self.notes))
        html = render_page.page(f"<!-- eyebrow: {SITE_NAME} -->\n# Notes\n", self.notes, None,
                                fonts_html=self.fonts(href), extra_body=extra)
        self.write(href, html)

    def copy_static(self):
        fdir = os.path.join(self.out, "fonts")
        os.makedirs(fdir, exist_ok=True)
        for fam, w, st in LOCAL_FONTS:
            shutil.copy2(os.path.join(FONTS_DIR, local_font_file(fam, w, st)), fdir)
        shutil.copy2(os.path.join(FONTS_DIR, "OFL.txt"), fdir)
        # private notes: keep them out of search engines even if the access policy is ever lifted
        with open(os.path.join(self.out, "_headers"), "w") as f:
            f.write("/*\n  X-Robots-Tag: noindex, nofollow\n")
        with open(os.path.join(self.out, "robots.txt"), "w") as f:
            f.write("User-agent: *\nDisallow: /\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("notes", help="the notes root (e.g. notes)")
    ap.add_argument("-o", "--out", default="site", help="output folder (default: site); wiped first")
    args = ap.parse_args()
    notes, out = os.path.abspath(args.notes), os.path.abspath(args.out)
    if os.path.commonpath([notes, out]) == notes:
        raise SystemExit("output folder must not be inside the notes folder")
    if os.path.isdir(out):
        # only wipe a folder this script built (it always writes _headers), or an empty one
        if os.listdir(out) and not os.path.isfile(os.path.join(out, "_headers")):
            raise SystemExit(f"{out} exists and wasn't built by this script; pick another -o")
        shutil.rmtree(out)
    render_page.ALWAYS_RENDER = True
    site = Site(notes, out)
    site.discover()
    site.build_pages()
    site.build_session_indexes()
    site.build_home()
    site.copy_static()


if __name__ == "__main__":
    main()
