#!/usr/bin/env python3
"""Render a Blueprint Notes figure from a JSON spec to SVG.

    python3 render_figure.py notes/figures/s4-4-handoff.json            # writes s4-4-handoff.svg beside it
    python3 render_figure.py spec.json -o out.svg

Figure types: "timeline" (lanes over time), "pipeline" (boxes left to right) and
"codemap" (code pieces in stacked panels: built before / new now / later).
The spec format is documented in reference/figures.md. Layout problems (labels that
don't fit their span, unknown icons, overlapping ticks) are printed as warnings: fix
the spec until there are none.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bp_common import FIGURE_CSS, check_icon, esc, symbol_defs, theme_css_for_svg, warn  # noqa: E402

ROLES = ("main", "worker", "memory", "signal", "alert")
SANS_W, MONO_W = 6.7, 7.0  # average glyph widths (px) used for fit checks


def text_w(s, code=False, size=12):
    return len(s) * (MONO_W if code else SANS_W) * size / 12


# ------------------------------------------------------------------ shared SVG pieces
def defs(icon_names):
    m = []
    for role in ("main", "worker", "memory", "signal"):
        m.append(f'<pattern id="hatch-{role}" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
                 f'<rect width="6" height="6" style="fill:var(--{role}-tint, var(--surface))"/>'
                 f'<line x1="0" y1="0" x2="0" y2="6" style="stroke:var(--{role});stroke-width:1.5"/></pattern>')
    m.append('<pattern id="hatch-muted" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
             '<rect width="6" height="6" style="fill:var(--surface)"/>'
             '<line x1="0" y1="0" x2="0" y2="6" style="stroke:var(--ink-muted);stroke-width:1.5"/></pattern>')
    for k, var in (("ink", "ink-muted"), ("signal", "signal"), ("main", "main"), ("worker", "worker"), ("memory", "memory"), ("alert", "alert")):
        m.append(f'<marker id="ah-{k}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
                 f'<path d="M1 1 9 5 1 9" style="fill:none;stroke:var(--{var});stroke-width:1.5;stroke-linecap:round;stroke-linejoin:round"/></marker>')
    m.append('<pattern id="dots" width="16" height="16" patternUnits="userSpaceOnUse" class="gridpat"><circle cx="1" cy="1" r="1"/></pattern>')
    return f'<defs>{symbol_defs(sorted(set(icon_names)))}{"".join(m)}</defs>'


def icon(name, x, y, role, size=18):
    return f'<use href="#i-{name}" x="{x:.1f}" y="{y:.1f}" width="{size}" height="{size}" class="ico k-{role}"/>'


def legend_svg(items, x, y, max_x):
    """items: list of (kind, label). Returns (svg, height)."""
    out, cx, cy = [], x, y
    for kind, label in items:
        sw = 12 if kind == "exit" else 28
        need = sw + 8 + text_w(label) + 22
        if cx + need > max_x:
            cx, cy = x, cy + 22
        if kind == "work":
            out.append(f'<rect x="{cx+.75}" y="{cy-5.25}" width="26.5" height="10.5" rx="2" style="fill:var(--main-tint);stroke:var(--main);stroke-width:1.5"/>')
        elif kind == "lock":
            out.append(f'<rect x="{cx+.75}" y="{cy-5.25}" width="26.5" height="10.5" rx="2" style="fill:url(#hatch-muted);stroke:var(--ink-muted);stroke-width:1.5"/>')
        elif kind == "asleep":
            out.append(f'<rect x="{cx+.75}" y="{cy-5.25}" width="26.5" height="10.5" rx="2" style="fill:none;stroke:var(--ink-muted);stroke-width:1.5;stroke-dasharray:4 3"/>')
        elif kind == "signal":
            out.append(f'<path d="M{cx+1} {cy}H{cx+25}" style="stroke:var(--signal);stroke-width:1.5;stroke-dasharray:6 4" marker-end="url(#ah-signal)"/>')
        elif kind == "handoff":
            out.append(f'<path d="M{cx+1} {cy}H{cx+25}" style="stroke:var(--ink-muted);stroke-width:1.5" marker-end="url(#ah-ink)"/>')
        elif kind == "exit":
            out.append(f'<circle cx="{cx+6}" cy="{cy}" r="4.5" style="fill:var(--alert)"/>')
        out.append(f'<text x="{cx+sw+8}" y="{cy+4}" class="t-sub">{esc(label)}</text>')
        cx += need
    return "".join(out), cy - y + 14


def wrap_svg(inner, w, h, label, standalone, max_width=None):
    style = ""
    if standalone:
        style = f'<style>{theme_css_for_svg()}.bpfig{{background:var(--ground)}}{FIGURE_CSS}</style>'
    bg = f'<rect width="{w}" height="{h}" style="fill:var(--ground)"/>' if standalone else ""
    cap = f'style="max-width:{max_width}px;margin:0 auto" ' if max_width else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" class="bpfig" viewBox="0 0 {w:.0f} {h:.0f}" width="{w:.0f}" height="{h:.0f}" {cap}'
            f'role="img" aria-label="{esc(label)}">{style}{inner[0]}{bg}'
            f'<rect width="{w}" height="{h}" fill="url(#dots)"/>{inner[1]}</svg>')


# ------------------------------------------------------------------ timeline
STATE_DEFAULT_ICON = {"lock": "lock", "asleep": "sleep", "work": None}


def timeline(spec, standalone):
    W = spec.get("width", 860)
    X0, X1 = 150, W - 16
    lanes = spec["lanes"]
    lane_ids = [l["id"] for l in lanes]
    tracks = spec.get("tracks", [])
    spans, events, arrows, ticks = spec.get("spans", []), spec.get("events", []), spec.get("arrows", []), spec.get("ticks", [])
    tmax = spec.get("duration") or max([s["to"] for s in spans] + [e["at"] for e in events] + [t["at"] for t in ticks] + [0.001])
    X = lambda t: X0 + t / tmax * (X1 - X0)
    role_of = {l["id"]: l.get("role", "main") for l in lanes}
    for l in lanes:
        if role_of[l["id"]] not in ROLES:
            warn(f"lane '{l['id']}' has unknown role '{role_of[l['id']]}' (use one of {ROLES})")
            role_of[l["id"]] = "main"

    # ---- vertical layout
    H_LANE = 30
    y, ys, ytrack = 40, {}, {}
    after = spec.get("tracks_after", lane_ids[0])
    track_header_y = None
    for lid in lane_ids:
        ys[lid] = y
        y += H_LANE + 46
        if tracks and lid == after:
            track_header_y = y
            for t in tracks:
                ytrack[t["id"]] = y
                y += 28
            y += 30
    if tracks and track_header_y is None:
        warn(f"tracks_after '{after}' is not a lane id; tracks not drawn")
    y_axis = y - 16
    icons_used = {"slot"} if tracks else set()

    p = []
    # ---- lane headers + baselines
    for l in lanes:
        r, yl = role_of[l["id"]], ys[l["id"]]
        ic = check_icon(l.get("icon"))
        if ic:
            icons_used.add(ic)
            p.append(icon(ic, 8, yl + 2, r, 20))
        p.append(f'<text x="36" y="{yl+14}" class="t-label t-{r}">{esc(l.get("name", l["id"]))}</text>')
        if l.get("sub"):
            p.append(f'<text x="36" y="{yl+30}" class="t-sub">{esc(l["sub"])}</text>')
        if text_w(l.get("name", ""), size=13) > X0 - 44 or text_w(l.get("sub", "")) > X0 - 44:
            warn(f"lane '{l['id']}': name or sub is too long for the header column (~16 characters)")
        p.append(f'<line x1="{X0}" y1="{yl+H_LANE+6}" x2="{X1}" y2="{yl+H_LANE+6}" style="stroke:var(--{r});stroke-width:1;opacity:.35"/>')

    # ---- tracks
    if tracks and track_header_y is not None:
        hdr = spec.get("tracks_header", {"name": "shared", "sub": "under the mutex"})
        icons_used.add("slot")
        p.append(icon("slot", 8, track_header_y - 2, "memory", 20))
        p.append(f'<text x="36" y="{track_header_y+10}" class="t-label t-memory">{esc(hdr.get("name", ""))}</text>')
        if hdr.get("sub"):
            p.append(f'<text x="36" y="{track_header_y+26}" class="t-sub">{esc(hdr["sub"])}</text>')
        for t in tracks:
            yt = ytrack[t["id"]]
            p.append(f'<text x="{X0-6}" y="{yt+14}" text-anchor="end" class="t-code t-muted">{esc(t.get("name", t["id"]))}</text>')
            for seg in t.get("segments", []):
                x1, x2 = X(seg["from"]), X(seg["to"])
                stroke = "var(--alert)" if seg.get("alert") else "var(--memory)"
                sw = 1.5 if seg.get("strong") or seg.get("alert") else 1
                p.append(f'<rect x="{x1:.1f}" y="{yt+4}" width="{x2-x1:.1f}" height="14" rx="2" style="fill:var(--memory-tint);stroke:{stroke};stroke-width:{sw}"/>')
                if seg.get("label"):
                    cls = "t-alert" if seg.get("alert") else "t-memory"
                    p.append(f'<text x="{x1+8:.1f}" y="{yt+15}" class="t-code {cls}">{esc(seg["label"])}</text>')
                    if text_w(seg["label"], True) + 12 > x2 - x1:
                        warn(f"track '{t['id']}': label '{seg['label']}' doesn't fit its segment ({x2-x1:.0f}px)")

    # ---- spans
    states_used = set()
    for s in spans:
        if s["lane"] not in ys:
            warn(f"span on unknown lane '{s['lane']}'")
            continue
        r, yl = role_of[s["lane"]], ys[s["lane"]]
        st = s.get("state", "work")
        states_used.add(st)
        x1, x2 = X(s["from"]) + 3, X(s["to"]) - 3
        if st == "work":
            style = f"fill:var(--{r}-tint);stroke:var(--{r});stroke-width:1.5"
        elif st == "lock":
            style = f"fill:url(#hatch-{r});stroke:var(--{r});stroke-width:1.5"
        elif st == "asleep":
            style = f"fill:none;stroke:var(--{r});stroke-width:1.5;stroke-dasharray:4 3"
        else:
            warn(f"span state '{st}' unknown (work | lock | asleep)")
            continue
        p.append(f'<rect x="{x1:.1f}" y="{yl}" width="{x2-x1:.1f}" height="{H_LANE}" rx="2" style="{style}"/>')
        ic = s.get("icon", STATE_DEFAULT_ICON.get(st))
        ic = check_icon(ic)
        tx = x1 + 8
        if ic:
            icons_used.add(ic)
            p.append(icon(ic, x1 + 6, yl + 7, r, 16))
            tx = x1 + 27
        lab = s.get("label")
        if lab:
            code = s.get("code", False)
            need = (tx - x1) + text_w(lab, code) + 8
            if need > x2 - x1:
                warn(f"span '{lab}' on '{s['lane']}' needs ~{need:.0f}px but has {x2-x1:.0f}px: widen it, shorten the label, or drop the icon")
            if st == "lock":
                p.append(f'<rect x="{tx-4:.1f}" y="{yl+H_LANE/2-9}" width="{text_w(lab, code)+10:.1f}" height="18" rx="2" style="fill:var(--ground);opacity:.92"/>')
            p.append(f'<text x="{tx:.1f}" y="{yl+H_LANE/2+4}" class="{"t-code" if code else "t-sub"} t-ink">{esc(lab)}</text>')

    # ---- events
    kinds_used = set()
    for e in events:
        if e["lane"] not in ys:
            warn(f"event on unknown lane '{e['lane']}'")
            continue
        x, yl, k = X(e["at"]), ys[e["lane"]], e.get("kind", "notify")
        kinds_used.add(k)
        if k == "notify":
            icons_used.add("notify")
            p.append(icon("notify", x - 9, yl + 6, "signal", 18))
            lx = x + 13
        elif k == "exit":
            p.append(f'<circle cx="{x:.1f}" cy="{yl+H_LANE/2}" r="7" style="fill:var(--alert)"/>')
            lx = x + 14
        elif k == "done":
            icons_used.add("check")
            p.append(icon("check", x - 9, yl + 6, "signal", 18))
            lx = x + 13
        else:
            warn(f"event kind '{k}' unknown (notify | exit | done)")
            continue
        if e.get("label"):
            p.append(f'<text x="{lx:.1f}" y="{yl+H_LANE/2+4}" class="t-sub t-ink">{esc(e["label"])}</text>')

    # ---- arrows
    def endpoint(ref):
        target, t = ref
        if target.startswith("track:"):
            tid = target[6:]
            if tid not in ytrack:
                warn(f"arrow to unknown track '{tid}'")
                return None
            return X(t), ytrack[tid] + 4, ytrack[tid] + 18, "memory"
        if target not in ys:
            warn(f"arrow to unknown lane '{target}'")
            return None
        return X(t), ys[target], ys[target] + H_LANE, role_of[target]

    for a in arrows:
        f, t = endpoint(a["from"]), endpoint(a["to"])
        if not f or not t:
            continue
        k = a.get("kind", "handoff")
        kinds_used.add(k)
        (fx, ft, fb, frole), (tx_, tt, tb, _) = f, t
        down = tt > ft
        y1 = fb if down else ft - 2
        y2 = tt - 2 if down else tb + 2
        if k == "signal":
            style, mk = "stroke:var(--signal);stroke-width:1.5;stroke-dasharray:6 4", "signal"
        elif k == "write":
            style, mk = f"stroke:var(--{frole});stroke-width:1.5", frole if frole in ("main", "worker", "memory") else "ink"
        else:
            style, mk = "stroke:var(--ink-muted);stroke-width:1.5", "ink"
        if abs(fx - tx_) < 1:
            d = f"M{fx:.1f} {y1:.1f} V{y2:.1f}"
        else:
            my = (y1 + y2) / 2
            d = f"M{fx:.1f} {y1:.1f} C {fx:.1f} {my:.1f}, {tx_:.1f} {my:.1f}, {tx_:.1f} {y2:.1f}"
        p.append(f'<path d="{d}" style="fill:none;{style}" marker-end="url(#ah-{mk})"/>')
        if a.get("label"):
            lx, ly = max(fx, tx_) + 8, (y1 + y2) / 2 + (a.get("label_dy", 0))
            cls = "t-code t-signal" if k == "signal" else "t-sub"
            p.append(f'<text x="{lx:.1f}" y="{ly:.1f}" class="{cls}">{esc(a["label"])}</text>')

    # ---- time axis
    p.append(f'<line x1="{X0}" y1="{y_axis}" x2="{X1}" y2="{y_axis}" style="stroke:var(--hairline);stroke-width:1" marker-end="url(#ah-ink)"/>')
    rows_end = [-1e9, -1e9]
    top = min(ys.values()) - 10
    for tk in sorted(ticks, key=lambda t: t["at"]):
        x = X(tk["at"])
        name = tk.get("name", "")
        lab = tk.get("label", "")
        w = text_w(name, True) + (18 if name else 0) + text_w(lab) + 14
        row = 0 if x >= rows_end[0] else (1 if x >= rows_end[1] else None)
        if row is None:
            warn(f"tick at {tk['at']} ('{lab}') overlaps two neighbours: spread ticks out or shorten labels")
            row = 1
        rows_end[row] = x + w
        p.append(f'<line x1="{x:.1f}" y1="{y_axis-4}" x2="{x:.1f}" y2="{y_axis+4}" style="stroke:var(--ink-muted);stroke-width:1"/>')
        p.append(f'<line x1="{x:.1f}" y1="{top}" x2="{x:.1f}" y2="{y_axis-6}" style="stroke:var(--hairline);stroke-width:1;stroke-dasharray:2 4"/>')
        yy = y_axis + 18 + row * 18
        if name:
            p.append(f'<text x="{x:.1f}" y="{yy}" class="t-code t-ink">{esc(name)}</text>')
        p.append(f'<text x="{x + (text_w(name, True) + 6 if name else 0):.1f}" y="{yy}" class="t-sub">{esc(lab)}</text>')
    p.append(f'<text x="{X1}" y="{y_axis+34+ (18 if rows_end[1] > -1e9 else 0)}" text-anchor="end" class="t-sub">time →</text>')
    if X1 > W:
        warn("ticks run past the right edge")

    # ---- legend
    ly = y_axis + 62 + (18 if rows_end[1] > -1e9 else 0)
    items = []
    names = {"work": "working", "lock": "holding the mutex", "asleep": "asleep / blocked"}
    for st in ("work", "lock", "asleep"):
        if st in states_used:
            items.append((st, names[st]))
    if "signal" in kinds_used or "notify" in kinds_used:
        items.append(("signal", "notify (wakes a thread)"))
    if "handoff" in kinds_used:
        items.append(("handoff", "happens-before"))
    if "exit" in kinds_used:
        items.append(("exit", "thread exits"))
    if spec.get("legend", True) and items:
        lg, lh = legend_svg(items, 16, ly, W - 16)
        p.append(lg)
        H = ly + lh + 4
    else:
        H = ly - 20
    return wrap_svg((defs(icons_used), "".join(p)), W, H, spec.get("alt", "Timeline"), standalone)


# ------------------------------------------------------------------ pipeline
def pipeline(spec, standalone):
    W = spec.get("width", 760)
    boxes = spec["boxes"]
    n = len(boxes)
    if n > 5:
        warn("more than five boxes in one row: split the figure")
    gap = 28
    bw = min(150, (W - 32 - (n - 1) * gap) / n)
    x0 = (W - (n * bw + (n - 1) * gap)) / 2
    y0, bh = 92, 74
    xs = {b["id"]: x0 + i * (bw + gap) for i, b in enumerate(boxes)}
    icons_used = set(["lane"])
    p = []
    for band in spec.get("bands", []):
        ids = [i for i in band["boxes"] if i in xs]
        if not ids:
            continue
        r = band.get("role", "worker")
        x1, x2 = min(xs[i] for i in ids) - 10, max(xs[i] for i in ids) + bw + 10
        p.append(f'<rect x="{x1:.1f}" y="{y0-44}" width="{x2-x1:.1f}" height="{bh+60}" rx="8" style="fill:var(--{r}-tint);opacity:.55"/>')
        p.append(f'<line x1="{x1+12:.1f}" y1="{y0-26}" x2="{x2-12:.1f}" y2="{y0-26}" style="stroke:var(--{r});stroke-width:2.5"/>')
        p.append(icon("lane", x1 + 10, y0 - 42, r, 16))
        p.append(f'<text x="{x1+30:.1f}" y="{y0-30}" class="t-label t-{r}">{esc(band["label"])}</text>')
        if text_w(band["label"], size=13) + 34 > x2 - x1:
            warn(f"band label '{band['label']}' is wider than its band")
    rest = spec.get("rest")
    if rest:
        ids = [i for i in rest["boxes"] if i in xs]
        x1, x2 = min(xs[i] for i in ids), max(xs[i] for i in ids) + bw
        p.append(f'<text x="{x1:.1f}" y="{y0-30}" class="t-label t-memory">{esc(rest.get("label", "data at rest"))}</text>')
        p.append(f'<line x1="{x1:.1f}" y1="{y0-20}" x2="{x2:.1f}" y2="{y0-20}" style="stroke:var(--memory);stroke-width:1;opacity:.6"/>')
    for b in boxes:
        x, r = xs[b["id"]], b.get("role", "memory")
        p.append(f'<rect x="{x:.1f}" y="{y0}" width="{bw:.1f}" height="{bh}" rx="4" style="fill:var(--surface);stroke:var(--{r});stroke-width:1.5"/>')
        ic = check_icon(b.get("icon"))
        if ic:
            icons_used.add(ic)
            p.append(icon(ic, x + 12, y0 + 12, r, 22))
        p.append(f'<text x="{x+12:.1f}" y="{y0+52}" class="t-label">{esc(b["title"])}</text>')
        if b.get("sub"):
            p.append(f'<text x="{x+12:.1f}" y="{y0+67}" class="t-code t-muted" style="font-size:11px">{esc(b["sub"])}</text>')
        if text_w(b["title"], size=13) + 20 > bw or text_w(b.get("sub", ""), True, 11) + 20 > bw:
            warn(f"box '{b['id']}': title or sub doesn't fit ({bw:.0f}px wide)")
    for a in spec.get("arrows", []):
        if a["from"] not in xs or a["to"] not in xs:
            warn(f"arrow {a['from']} → {a['to']}: unknown box")
            continue
        r = a.get("role", "memory")
        ax, bx = xs[a["from"]] + bw, xs[a["to"]]
        y = y0 + bh / 2
        mk = r if r in ("main", "worker", "memory") else "ink"
        p.append(f'<path d="M{ax+3:.1f} {y} H{bx-3:.1f}" style="stroke:var(--{r});stroke-width:1.5" marker-end="url(#ah-{mk})"/>')
        if a.get("label"):
            mx = (ax + bx) / 2
            p.append(f'<line x1="{mx:.1f}" y1="{y+5}" x2="{mx:.1f}" y2="{y0+bh+16}" style="stroke:var(--hairline);stroke-width:1"/>')
            p.append(f'<text x="{mx:.1f}" y="{y0+bh+28}" text-anchor="middle" class="t-code t-muted" style="font-size:11px">{esc(a["label"])}</text>')
    H = y0 + bh + 48
    return wrap_svg((defs(icons_used), "".join(p)), W, H, spec.get("alt", "Pipeline"), standalone)


# ------------------------------------------------------------------ codemap
def codemap(spec, standalone):
    """Panels stacked top to bottom (e.g. built before / new now / later), each with rows of
    boxes; arrows go down between boxes, or around the right edge with "route": "right".
    Narrow by default (340) so it fits a phone without scrolling."""
    W = spec.get("width", 340)
    arrows = spec.get("arrows", [])
    right_lane = any(a.get("route") == "right" for a in arrows)
    same_row = any(a.get("route") == "across" for a in arrows)
    L, R, GAP = 12, (20 if right_lane else 12), (20 if same_row else 12)

    def stroke_of(r):
        return ("var(--ink-muted)", "ink") if r == "muted" else (f"var(--{r})", r)
    pos, panel_of, panel_hdr = {}, {}, {}
    icons_used, p = set(), []
    y = 4
    panels_svg = []
    for pi, panel in enumerate(spec["panels"]):
        rows = panel.get("rows") or [panel.get("boxes", [])]
        later = panel.get("later", False)
        top = y
        hdr_end = 14 + text_w(panel["title"]) + 10
        y += 26
        for row in rows:
            n = len(row)
            if n > 3:
                warn(f"panel '{panel['title']}': more than three boxes in a row")
            bw = (W - L - R - (n - 1) * GAP) / n
            rh = 0
            for k, b in enumerate(row):
                if b is None:
                    continue
                lines = b.get("lines", [])
                h = (30 + 14 * len(lines)) if later else (34 + 14 * len(lines))
                rh = max(rh, h)
            for k, b in enumerate(row):
                if b is None:  # an empty column, to place a box under a neighbour
                    continue
                x = L + k * (bw + GAP)
                pos[b["id"]] = (x, y, bw, rh)
                panel_of[b["id"]] = pi
                r = b.get("role", "muted" if later else "main")
                stroke = "var(--ink-muted)" if r == "muted" else f"var(--{r})"
                fill = "none" if (later or b.get("outline")) else f"var(--{r}-tint)"
                dash = ";stroke-dasharray:4 3" if later else ""
                p.append(f'<rect x="{x:.1f}" y="{y}" width="{bw:.1f}" height="{rh}" rx="4" style="fill:{fill};stroke:{stroke};stroke-width:1.5{dash}"/>')
                code = b.get("code", False)
                lines = b.get("lines", [])
                if later:
                    p.append(f'<text x="{x+8:.1f}" y="{y+18}" class="t-label t-muted">{esc(b["name"])}</text>')
                    ly0, tx = y + 34, x + 8
                else:
                    ic = check_icon(b.get("icon"))
                    nx = x + 8
                    if ic:
                        icons_used.add(ic)
                        p.append(icon(ic, x + 8, y + 8, "muted" if r == "muted" else r))
                        nx = x + 32
                    cls = "t-code" if code else f"t-label t-{r}"
                    p.append(f'<text x="{nx:.1f}" y="{y+22}" class="{cls}">{esc(b["name"])}</text>')
                    if (text_w(b["name"], code, 11.5 if code else 13) + nx - x + 8) > bw:
                        warn(f"box '{b['id']}': name doesn't fit ({bw:.0f}px wide)")
                    ly0, tx = y + 42, x + 8
                for li, line in enumerate(lines):
                    p.append(f'<text x="{tx:.1f}" y="{ly0 + li*14}" class="t-sub">{esc(line)}</text>')
                    if text_w(line) + 16 > bw:
                        warn(f"box '{b['id']}': line '{line}' doesn't fit ({bw:.0f}px wide)")
            y += rh + 24
        y -= 24
        bottom = y + 8
        dash = ";stroke-dasharray:5 4" if later else ""
        panels_svg.append(f'<rect x="4" y="{top}" width="{W-8}" height="{bottom-top}" rx="6" style="fill:none;stroke:var(--hairline);stroke-width:1{dash}"/>'
                          f'<text x="14" y="{top+18}" class="t-sub">{esc(panel["title"])}</text>')
        panel_hdr[pi] = (top, hdr_end)
        y = bottom + 28
    H = y - 28 + 4
    # arrows
    outgoing = {}
    for a in arrows:
        if a["from"] not in pos or a["to"] not in pos:
            warn(f"arrow {a['from']} → {a['to']}: unknown box")
            continue
        if a.get("route") not in ("right", "across"):
            outgoing.setdefault(a["from"], []).append(a)
    for src, lst in outgoing.items():
        sx, sy, sw, sh = pos[src]
        lst.sort(key=lambda a: pos[a["to"]][0])
        lo = sx + 10
        for a in lst:
            if panel_of[a["to"]] != panel_of[src]:
                lo = max(lo, panel_hdr[panel_of[a["to"]]][1])
        hi = sx + sw - 10
        if lo > hi:
            warn(f"arrows from '{src}' must cross a panel title: widen the box or shorten the title")
            lo = hi
        m = len(lst)
        for k, a in enumerate(lst):
            x1 = lo + (hi - lo) * (k + 1) / (m + 1) if m > 1 else (lo + hi) / 2
            tx, ty, tw, th = pos[a["to"]]
            x2 = min(max(x1, tx + 20), tx + tw - 20)
            r = a.get("role", "memory")
            st, mk = stroke_of(r)
            y1, y2 = sy + sh, ty - 5
            p.append(f'<path d="M{x1:.1f} {y1} L{x2:.1f} {y2}" style="fill:none;stroke:{st};stroke-width:1.5" marker-end="url(#ah-{mk})"/>')
            if a.get("label"):
                tc = "t-muted" if r == "muted" else f"t-{r}"
                p.append(f'<text x="{x1-6:.1f}" y="{(y1+ty)/2+4:.1f}" text-anchor="end" class="t-sub {tc}">{esc(a["label"])}</text>')
    for a in arrows:
        if a.get("route") != "across" or a["from"] not in pos or a["to"] not in pos:
            continue
        sx, sy, sw, sh = pos[a["from"]]
        tx, ty, tw, th = pos[a["to"]]
        if sy != ty:
            warn(f"arrow {a['from']} → {a['to']}: 'across' needs both boxes in the same row")
            continue
        st, mk = stroke_of(a.get("role", "memory"))
        yy = sy + min(sh, th) / 2
        x1, x2 = (sx + sw + 1, tx - 2) if tx > sx else (sx - 1, tx + tw + 2)
        p.append(f'<path d="M{x1:.1f} {yy:.1f} H{x2:.1f}" style="fill:none;stroke:{st};stroke-width:1.5" marker-end="url(#ah-{mk})"/>')
    for a in arrows:
        if a.get("route") != "right" or a["from"] not in pos or a["to"] not in pos:
            continue
        sx, sy, sw, sh = pos[a["from"]]
        tx, ty, tw, th = pos[a["to"]]
        st, mk = stroke_of(a.get("role", "main"))
        lane = W - 9
        p.append(f'<path d="M{sx+sw:.1f} {sy+sh/2:.1f} H{lane} V{ty+th/2:.1f} H{tx+tw+2:.1f}" style="fill:none;stroke:{st};stroke-width:1.5" marker-end="url(#ah-{mk})"/>')
    inner = "".join(panels_svg) + "".join(p)
    return wrap_svg((defs(icons_used), inner), W, H, spec.get("alt", "Code map"), standalone, max_width=W)


RENDERERS = {"timeline": timeline, "pipeline": pipeline, "codemap": codemap}


def render(spec, standalone=True):
    kind = spec.get("type")
    if kind not in RENDERERS:
        raise SystemExit(f"error: spec type '{kind}' unknown (one of {', '.join(RENDERERS)})")
    return RENDERERS[kind](spec, standalone)


def render_file(path, standalone=True):
    with open(path, encoding="utf-8") as f:
        spec = json.load(f)
    return render(spec, standalone)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("spec")
    ap.add_argument("-o", "--out")
    args = ap.parse_args()
    out = args.out or os.path.splitext(args.spec)[0] + ".svg"
    svg = render_file(args.spec, standalone=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(svg + "\n")
    print(out)


if __name__ == "__main__":
    main()
