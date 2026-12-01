# -*- coding: utf-8 -*-
"""CoreCheck - READ-ONLY comparison of YOUR structural walls against the CORE
of the architectural walls in a linked model, for ONE plan (one storey).

READ-ONLY GUARANTEE: this module never opens a Transaction and never calls
any Create/Delete/Set/Modify API on the model. It only reads geometry and
writes an HTML report file to disk.

How the architectural core is found (not by name):
  WallType.GetCompoundStructure() -> layers; the core is the layer range
  between the core boundaries (GetFirstCoreLayerIndex..GetLastCoreLayerIndex).
  The exact position of the wall is taken from the real exterior / interior
  side faces (HostObjectUtils.GetSideFaces), then the finish (shell) layer
  thicknesses are peeled off to get the core faces.
"""
import math
import codecs
import datetime

from pyrevit import DB
import archdiff

FT = 304.8                 # feet -> mm
MIN_CORE_MM = 150.0        # arch core thinner than this = not structural
TOL_MM = 10.0              # thickness / face position tolerance
MIN_RUN_MM = 200.0         # ignore uncovered stubs shorter than this
SAMPLE_MM = 25.0           # sampling step along the wall axis
Z_MARGIN_MM = 100.0        # wall must overlap the storey by more than this
SLAB_DEFAULT_MM = 250.0    # used if no slab of yours is found at the level
PAIR_ANGLE_COS = math.cos(math.radians(3.0))


# ------------------------------------------------------------ small geometry
def _cross(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _inside(poly, p):
    sign = None
    for i in range(len(poly)):
        c = _cross(poly[i], poly[(i + 1) % len(poly)], p)
        if abs(c) < 1e-9:
            continue
        s = c > 0
        if sign is None:
            sign = s
        elif sign != s:
            return False
    return True


def _bbox(poly):
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    return (min(xs), min(ys), max(xs), max(ys))


def _lerp(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def _mid(a, b):
    return _lerp(a, b, 0.5)


def _dist(a, b):
    return math.hypot(b[0] - a[0], b[1] - a[1])


def _proj(p, v):
    return p[0] * v[0] + p[1] * v[1]


class Wall(object):
    """Core of one wall: quad [ext_min, ext_max, int_max, int_min] in mm."""

    def __init__(self, wid, label, core, total, poly, n, t, zmin, zmax, owner):
        self.id = wid
        self.label = label
        self.core = core
        self.total = total
        self.poly = poly
        self.n = n          # unit vector toward the exterior face
        self.t = t          # unit vector along the wall
        self.zmin = zmin
        self.zmax = zmax
        self.owner = owner  # 'arch' or 'mine'
        self.box = _bbox(poly)

    def lateral(self):
        e = _proj(_mid(self.poly[0], self.poly[1]), self.n)
        i = _proj(_mid(self.poly[3], self.poly[2]), self.n)
        return (min(e, i), max(e, i))

    def axial(self):
        s = [_proj(p, self.t) for p in self.poly]
        return (min(s), max(s))

    def covered_at(self, p):
        b = self.box
        if p[0] < b[0] or p[0] > b[2] or p[1] < b[1] or p[1] > b[3]:
            return False
        return _inside(self.poly, p)


# ------------------------------------------------------------ reading walls
def _side_face(wall, side):
    refs = DB.HostObjectUtils.GetSideFaces(wall, side)
    if not refs or len(refs) == 0:
        return None
    f = wall.GetGeometryObjectFromReference(refs[0])
    if isinstance(f, DB.PlanarFace):
        return f
    return None


def _face_s_range(face, T, t):
    ss = []
    for loop in face.GetEdgesAsCurveLoops():
        for c in loop:
            for i in (0, 1):
                p = T.OfPoint(c.GetEndPoint(i))
                ss.append(p.X * FT * t[0] + p.Y * FT * t[1])
    return min(ss), max(ss)


def read_wall(wall, T, owner):
    """Returns (Wall, None) or (None, reason). Reads only."""
    try:
        wt = wall.WallType
        if wt.Kind != DB.WallKind.Basic:
            return None, 'not a basic wall (stacked/curtain)'
        cs = wt.GetCompoundStructure()
        if cs is None:
            return None, 'no compound structure'
        loc = wall.Location
        if not isinstance(loc, DB.LocationCurve) or \
                not isinstance(loc.Curve, DB.Line):
            return None, 'curved wall (not analysed)'
        widths = [l.Width * FT for l in cs.GetLayers()]
        first = cs.GetFirstCoreLayerIndex()
        last = cs.GetLastCoreLayerIndex()
        if first < 0 or last < first:
            return None, 'no core defined'
        total = sum(widths)
        ext_shell = sum(widths[:first])
        core = sum(widths[first:last + 1])
        if total <= 0 or core <= 0:
            return None, 'zero width'

        fe = _side_face(wall, DB.ShellLayerType.Exterior)
        fi = _side_face(wall, DB.ShellLayerType.Interior)
        if fe is None or fi is None:
            return None, 'side faces not found'
        nv = T.OfVector(fe.FaceNormal)
        ln = math.hypot(nv.X, nv.Y)
        if ln < 1e-6:
            return None, 'wall face is not vertical'
        n = (nv.X / ln, nv.Y / ln)
        t = (-n[1], n[0])
        pe = T.OfPoint(fe.Origin)
        pi = T.OfPoint(fi.Origin)
        d_ext = _proj((pe.X * FT, pe.Y * FT), n)
        d_int = _proj((pi.X * FT, pi.Y * FT), n)
        if abs((d_ext - d_int) - total) > 3.0:
            return None, 'wall width differs from type width'

        se0, se1 = _face_s_range(fe, T, t)
        si0, si1 = _face_s_range(fi, T, t)
        fE = ext_shell / total
        fI = (ext_shell + core) / total
        c_ext = d_ext - ext_shell
        c_int = c_ext - core

        def pt(s, d):
            return (s * t[0] + d * n[0], s * t[1] + d * n[1])

        def smin(f):
            return se0 + (si0 - se0) * f

        def smax(f):
            return se1 + (si1 - se1) * f

        poly = [pt(smin(fE), c_ext), pt(smax(fE), c_ext),
                pt(smax(fI), c_int), pt(smin(fI), c_int)]

        bb = wall.get_BoundingBox(None)
        zs = [T.OfPoint(bb.Min).Z * FT, T.OfPoint(bb.Max).Z * FT]
        label = archdiff.type_label(wall.Document, wall)
        return Wall(archdiff.id_int(wall.Id), label, core, total, poly,
                    n, t, min(zs), max(zs), owner), None
    except Exception as ex:
        return None, 'error: {0}'.format(ex)


# ------------------------------------------------------------ storey range
def storey_range(doc, view):
    z = view.GenLevel.ProjectElevation * FT
    levels = sorted(l.ProjectElevation * FT for l in
                    DB.FilteredElementCollector(doc).OfClass(DB.Level))
    above = [x for x in levels if x > z + 100.0]
    z_next = above[0] if above else z + 3500.0
    ths = []
    for f in DB.FilteredElementCollector(doc).OfClass(DB.Floor):
        try:
            bb = f.get_BoundingBox(None)
            if bb is not None and abs(bb.Max.Z * FT - z) <= 60.0:
                ths.append((bb.Max.Z - bb.Min.Z) * FT)
        except Exception:
            pass
    ths.sort()
    slab = ths[len(ths) // 2] if ths else SLAB_DEFAULT_MM
    return {'z_level': z, 'z_next': z_next, 'slab': slab,
            'slab_found': bool(ths),
            'z_low': z - slab, 'z_high': z_next - slab}


def _in_storey(w, rng):
    return (w.zmax > rng['z_low'] + Z_MARGIN_MM and
            w.zmin < rng['z_high'] - Z_MARGIN_MM)


def collect_walls(src_doc, T, owner, rng):
    walls, skipped = [], []
    for w in DB.FilteredElementCollector(src_doc).OfClass(DB.Wall):
        # cheap z pre-filter before the heavy geometry work
        try:
            bb = w.get_BoundingBox(None)
            if bb is None:
                continue
            zs = [T.OfPoint(bb.Min).Z * FT, T.OfPoint(bb.Max).Z * FT]
            if max(zs) <= rng['z_low'] + Z_MARGIN_MM or \
                    min(zs) >= rng['z_high'] - Z_MARGIN_MM:
                continue
        except Exception:
            continue
        rec, why = read_wall(w, T, owner)
        if rec is None:
            skipped.append((archdiff.id_int(w.Id), why))
        elif _in_storey(rec, rng):
            walls.append(rec)
    return walls, skipped


# ------------------------------------------------------------ comparison
def uncovered_runs(wall, others):
    """Runs (s0,s1) along the wall centre line not inside any of `others`."""
    a = _mid(wall.poly[0], wall.poly[3])
    b = _mid(wall.poly[1], wall.poly[2])
    L = _dist(a, b)
    if L < 1.0:
        return L, []
    n = max(1, int(math.ceil(L / SAMPLE_MM)))
    runs, start = [], None
    for i in range(n):
        p = _lerp(a, b, (i + 0.5) / n)
        cov = False
        for o in others:
            if o.covered_at(p):
                cov = True
                break
        if not cov and start is None:
            start = i
        if cov and start is not None:
            runs.append((start * L / n, i * L / n))
            start = None
    if start is not None:
        runs.append((start * L / n, L))
    return L, [r for r in runs if r[1] - r[0] >= MIN_RUN_MM]


def run_poly(wall, s0, s1, L):
    u0, u1 = s0 / L, s1 / L
    p = wall.poly
    return [_lerp(p[0], p[1], u0), _lerp(p[0], p[1], u1),
            _lerp(p[3], p[2], u1), _lerp(p[3], p[2], u0)]


def _centroid(poly):
    return (sum(p[0] for p in poly) / len(poly),
            sum(p[1] for p in poly) / len(poly))


def compare(arch, mine, arch_thin):
    """arch = arch walls with core >= MIN_CORE_MM; mine = your walls."""
    F = []  # findings

    # 1. arch core with no wall of yours under it -> missed
    for a in arch:
        L, runs = uncovered_runs(a, mine)
        for s0, s1 in runs:
            F.append({'kind': 'MISSING', 'arch': a, 'mine': None,
                      'poly': run_poly(a, s0, s1, L),
                      'text': u'חסר קיר שלך: קטע באורך {0:.0f} מ"מ בליבה {1:.0f} מ"מ של '
                              u'הקיר האדריכלי'.format(s1 - s0, a.core)})

    # 2. your wall with no arch core under it -> extra / wrongly defined
    for b in mine:
        L, runs = uncovered_runs(b, arch)
        for s0, s1 in runs:
            poly = run_poly(b, s0, s1, L)
            c = _centroid(poly)
            why = u'אין קיר אדריכלי מתחתיו'
            for th in arch_thin:
                if th.covered_at(c):
                    why = (u'אצל האדריכל זו ליבה של {0:.0f} מ"מ בלבד (מחיצה / לא '
                           u'קונסטרוקטיבי)'.format(th.core))
                    break
            F.append({'kind': 'EXTRA', 'arch': None, 'mine': b, 'poly': poly,
                      'text': u'קטע באורך {0:.0f} מ"מ של הקיר שלך ללא קיר '
                              u'אדריכלי מתאים: {1}'.format(s1 - s0, why)})

    # 3. paired walls: thickness / position deviations
    for a in arch:
        a_lo, a_hi = a.lateral()
        a_s0, a_s1 = a.axial()
        for b in mine:
            if abs(a.t[0] * b.t[0] + a.t[1] * b.t[1]) < PAIR_ANGLE_COS:
                continue
            bb, ab = b.box, a.box
            if bb[0] > ab[2] or bb[2] < ab[0] or bb[1] > ab[3] or bb[3] < ab[1]:
                continue
            b_s = [_proj(p, a.t) for p in b.poly]
            if min(a_s1, max(b_s)) - max(a_s0, min(b_s)) < 100.0:
                continue
            e = _proj(_mid(b.poly[0], b.poly[1]), a.n)
            i = _proj(_mid(b.poly[3], b.poly[2]), a.n)
            b_lo, b_hi = min(e, i), max(e, i)
            if b_hi < a_lo or b_lo > a_hi:
                continue
            dthk = b.core - a.core
            dlo, dhi = b_lo - a_lo, b_hi - a_hi
            parts = []
            if abs(dthk) > TOL_MM:
                parts.append(u'עובי ליבה {0:.0f} מ"מ אצלך מול {1:.0f} מ"מ אצל '
                             u'האדריכל'.format(b.core, a.core))
            elif max(abs(dlo), abs(dhi)) > TOL_MM:
                parts.append(u'הקיר שלך מוסט {0:+.0f} מ"מ ביחס לליבה האדריכלית '
                             u'(חיובי = לכיוון הפנים החיצוניות)'
                             .format((dlo + dhi) / 2.0))
            if parts:
                F.append({'kind': 'DIM', 'arch': a, 'mine': b, 'poly': b.poly,
                          'text': u'; '.join(parts)})
    return F


# ------------------------------------------------------------ report (HTML)
KIND_HE = {'MISSING': u'חסר אצלך', 'EXTRA': u'עודף / הוגדר לא נכון',
           'DIM': u'סטיית מידה / מיקום'}


def _esc(s):
    return (u'{0}'.format(s).replace(u'&', u'&amp;').replace(u'<', u'&lt;')
            .replace(u'>', u'&gt;'))


def write_report(path, header, arch, arch_thin, mine, findings, skipped_a,
                 skipped_m):
    allpolys = [w.poly for w in arch + arch_thin + mine]
    for f in findings:
        allpolys.append(f['poly'])
    xs = [p[0] for poly in allpolys for p in poly] or [0, 1]
    ys = [p[1] for poly in allpolys for p in poly] or [0, 1]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    W, H, pad = 1400.0, 900.0, 40.0
    sc = min((W - 2 * pad) / max(x1 - x0, 1.0), (H - 2 * pad) / max(y1 - y0, 1.0))
    wpx, hpx = (x1 - x0) * sc + 2 * pad, (y1 - y0) * sc + 2 * pad

    def px(p):
        return u'{0:.1f},{1:.1f}'.format((p[0] - x0) * sc + pad,
                                         (y1 - p[1]) * sc + pad)

    def poly_svg(poly, style):
        return u'<polygon points="{0}" {1}/>'.format(
            u' '.join(px(p) for p in poly), style)

    svg = [u'<svg xmlns="http://www.w3.org/2000/svg" width="{0:.0f}" height="{1:.0f}" '
           u'style="background:#fff;border:1px solid #bbb">'.format(wpx, hpx)]
    for w in arch_thin:
        svg.append(poly_svg(w.poly, u'fill="none" stroke="#999" stroke-dasharray="4,3"'))
    for w in arch:
        svg.append(poly_svg(w.poly, u'fill="#ffd400" fill-opacity="0.5" stroke="#a88f00"'))
    for w in mine:
        svg.append(poly_svg(w.poly, u'fill="#1e6bff" fill-opacity="0.5" stroke="#0a3fa8"'))
    for n, f in enumerate(findings, 1):
        svg.append(poly_svg(f['poly'], u'fill="#ff0000" fill-opacity="0.28" '
                                       u'stroke="#e00000" stroke-width="2.5"'))
        c = _centroid(f['poly'])
        svg.append(u'<text x="{0}" y="{1}" font-size="15" font-weight="bold" fill="#c00000" '
                   u'stroke="#fff" stroke-width="3" paint-order="stroke">{2}</text>'
                   .format(px(c).split(',')[0], px(c).split(',')[1], n))
    svg.append(u'</svg>')

    rows = []
    for n, f in enumerate(findings, 1):
        rows.append(u'<tr><td>{0}</td><td>{1}</td><td>{2}</td><td>{3}</td><td>{4}</td></tr>'
                    .format(n, _esc(KIND_HE[f['kind']]), _esc(f['text']),
                            f['mine'].id if f['mine'] else u'-',
                            f['arch'].id if f['arch'] else u'-'))
    sk = []
    for tag, lst in ((u'אדריכלי', skipped_a), (u'שלך', skipped_m)):
        for wid, why in lst:
            sk.append(u'<li>{0} #{1}: {2}</li>'.format(tag, wid, _esc(why)))

    html = u"""<!doctype html><html lang="he" dir="rtl"><head><meta charset="utf-8">
<title>CoreCheck</title><style>
body{{font-family:Segoe UI,Arial,sans-serif;margin:16px;color:#222}}
table{{border-collapse:collapse;margin:12px 0}}td,th{{border:1px solid #bbb;padding:4px 8px;text-align:right}}
.k span{{display:inline-block;width:14px;height:14px;vertical-align:middle;margin-left:4px}}
</style></head><body>
<h2>CoreCheck - השוואת קירות קונסטרוקטיביים מול ליבת האדריכל</h2>
<p>{header}</p>
<p class="k"><span style="background:#ffd400"></span>ליבת אדריכל &nbsp;
<span style="background:#1e6bff"></span>הקירות שלך &nbsp;
<span style="background:#6fbf5f"></span>ירוק = חפיפה (כחול על צהוב) &nbsp;
<span style="background:#ff0000"></span>אדום = סטייה / פספוס &nbsp;
<span style="border:1px dashed #999"></span>ליבה אדריכלית &lt; {mincore:.0f} מ"מ (מחיצה - לא נבדק)</p>
{svg}
<h3>ממצאים ({count})</h3>
<table><tr><th>#</th><th>סוג</th><th>פירוט</th><th>Id קיר שלך</th><th>Id קיר אדריכלי</th></tr>
{rows}</table>
<h3>קירות שלא נותחו</h3><ul>{skipped}</ul>
<p style="color:#666">הדוח נוצר בקריאה בלבד - לא בוצע שום שינוי במודל. {stamp}</p>
</body></html>""".format(header=header, mincore=MIN_CORE_MM, svg=u''.join(svg),
                           count=len(findings), rows=u''.join(rows),
                           skipped=u''.join(sk) or u'<li>אין</li>',
                           stamp=datetime.datetime.now().strftime('%Y-%m-%d %H:%M'))
    with codecs.open(path, 'w', 'utf-8') as f:
        f.write(html)
