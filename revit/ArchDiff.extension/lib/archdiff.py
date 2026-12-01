# -*- coding: utf-8 -*-
"""ArchDiff core - snapshot and compare a linked architectural model.

Written to run under pyRevit (IronPython 2.7 and CPython 3) on Revit 2024-2026.
The tool NEVER edits the linked model and never edits your model elements.
The only thing it adds to your model are removable marker lines/notes
(detail lines + text notes whose style/text starts with "ArchDiff").
"""
import os
import re
import json
import datetime

from pyrevit import revit, DB, forms, script
from System.Collections.Generic import List

BIC = DB.BuiltInCategory
BIP = DB.BuiltInParameter

# ---------------------------------------------------------------- settings
FT_MM = 304.8
M3_PER_FT3 = 0.028316846592
M2_PER_FT2 = 0.09290304

POS_TOL_MM = 5.0        # moves / size changes below this are ignored
VOL_ABS_TOL = 0.0002    # m3
VOL_REL_TOL = 0.0001
AREA_ABS_TOL = 0.002    # m2
MARK_PAD_MM = 300.0     # margin of the marker box around an element
MAX_MARKS = 1500        # safety limit for one marking run

# (label, category) - edit this list to add/remove what is compared
CATEGORIES = [
    ('Walls', BIC.OST_Walls),
    ('Floors', BIC.OST_Floors),
    ('Roofs', BIC.OST_Roofs),
    ('Ceilings', BIC.OST_Ceilings),
    ('Doors', BIC.OST_Doors),
    ('Windows', BIC.OST_Windows),
    ('Columns', BIC.OST_Columns),
    ('Stairs', BIC.OST_Stairs),
    ('Ramps', BIC.OST_Ramps),
]

STYLE_PREFIX = 'ArchDiff_'
NOTE_PREFIX = 'ArchDiff'
STYLES = {
    'added': ('ArchDiff_Added', (0, 176, 80)),
    'modified': ('ArchDiff_Modified', (255, 140, 0)),
    'deleted': ('ArchDiff_Deleted', (255, 0, 0)),
}


# ---------------------------------------------------------------- helpers
def id_int(element_id):
    """ElementId -> int, works for 2024+ (Value) and older (IntegerValue)."""
    try:
        return int(element_id.Value)
    except AttributeError:
        return int(element_id.IntegerValue)


def safe_name(e):
    if e is None:
        return ''
    try:
        return e.Name
    except Exception:
        try:
            return DB.Element.Name.GetValue(e)
        except Exception:
            return ''


def type_label(doc, el):
    try:
        t = doc.GetElement(el.GetTypeId())
    except Exception:
        t = None
    if t is None:
        return ''
    fam = ''
    try:
        fam = t.FamilyName
    except Exception:
        pass
    return u'{0}: {1}'.format(fam, safe_name(t))


def level_name(doc, el):
    try:
        lid = el.LevelId
        if lid is not None and lid != DB.ElementId.InvalidElementId:
            return safe_name(doc.GetElement(lid))
    except Exception:
        pass
    return ''


def param_num(el, bip, factor):
    try:
        p = el.get_Parameter(bip)
        if p is not None and p.HasValue:
            return round(p.AsDouble() * factor, 4)
    except Exception:
        pass
    return None


# ---------------------------------------------------------------- snapshot
def describe(doc, el, label):
    rec = {
        'cat': label,
        'id': id_int(el.Id),
        'type': type_label(doc, el),
        'level': level_name(doc, el),
        'bb': None,
        'vol': param_num(el, BIP.HOST_VOLUME_COMPUTED, M3_PER_FT3),
        'area': param_num(el, BIP.HOST_AREA_COMPUTED, M2_PER_FT2),
    }
    try:
        bb = el.get_BoundingBox(None)
        if bb is not None:
            rec['bb'] = [round(v * FT_MM, 1) for v in
                         (bb.Min.X, bb.Min.Y, bb.Min.Z,
                          bb.Max.X, bb.Max.Y, bb.Max.Z)]
    except Exception:
        pass
    return rec


def collect(link_doc):
    """Dict {UniqueId: record} for the tracked categories of the link doc.
    Coordinates are in LINK coordinates (mm), so moving the link instance
    in your model does not create false differences."""
    data = {}
    for label, bic in CATEGORIES:
        col = (DB.FilteredElementCollector(link_doc)
               .OfCategory(bic).WhereElementIsNotElementType())
        for el in col:
            try:
                data[el.UniqueId] = describe(link_doc, el, label)
            except Exception:
                continue
    return data


def snapshot_path(host_doc, link_doc):
    base = os.path.join(os.environ.get('APPDATA') or os.path.expanduser('~'),
                        'ArchDiff')
    if not os.path.isdir(base):
        os.makedirs(base)
    raw = u'{0}__{1}'.format(host_doc.Title, link_doc.Title)
    name = re.sub(r'[\\/:*?"<>|\s]+', '_', raw)
    return os.path.join(base, name + '.json')


def save_snapshot(host_doc, link_doc, elements):
    payload = {
        'saved': datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'host': host_doc.Title,
        'link': link_doc.Title,
        'elements': elements,
    }
    path = snapshot_path(host_doc, link_doc)
    with open(path, 'w') as f:
        f.write(json.dumps(payload, ensure_ascii=True))
    return path


def load_snapshot(host_doc, link_doc):
    path = snapshot_path(host_doc, link_doc)
    if not os.path.isfile(path):
        return None
    with open(path, 'r') as f:
        return json.load(f)


# ---------------------------------------------------------------- compare
def _num_changed(a, b, abs_tol, rel_tol):
    if a is None or b is None:
        return (a is None) != (b is None)
    return abs(a - b) > max(abs_tol, rel_tol * max(abs(a), abs(b)))


def diff_rec(o, n, pos_tol=POS_TOL_MM):
    """List of human readable reasons why record o differs from n."""
    reasons = []
    if o.get('type') != n.get('type'):
        reasons.append(u'type: {0} -> {1}'.format(o.get('type'), n.get('type')))
    if o.get('level') != n.get('level'):
        reasons.append(u'level: {0} -> {1}'.format(o.get('level'), n.get('level')))

    ob, nb = o.get('bb'), n.get('bb')
    if ob and nb:
        osz = [ob[i + 3] - ob[i] for i in range(3)]
        nsz = [nb[i + 3] - nb[i] for i in range(3)]
        dsz = [nsz[i] - osz[i] for i in range(3)]
        if max(abs(d) for d in dsz) > pos_tol:
            reasons.append(u'resized dX={0:+.0f} dY={1:+.0f} dZ={2:+.0f} mm'
                           .format(dsz[0], dsz[1], dsz[2]))
        oc = [(ob[i] + ob[i + 3]) / 2.0 for i in range(3)]
        nc = [(nb[i] + nb[i + 3]) / 2.0 for i in range(3)]
        dc = [nc[i] - oc[i] for i in range(3)]
        if max(abs(d) for d in dc) > pos_tol:
            reasons.append(u'moved dX={0:+.0f} dY={1:+.0f} dZ={2:+.0f} mm'
                           .format(dc[0], dc[1], dc[2]))
    elif bool(ob) != bool(nb):
        reasons.append('geometry appeared/disappeared')

    if _num_changed(o.get('vol'), n.get('vol'), VOL_ABS_TOL, VOL_REL_TOL):
        reasons.append(u'volume: {0} -> {1} m3'.format(o.get('vol'), n.get('vol')))
    if _num_changed(o.get('area'), n.get('area'), AREA_ABS_TOL, VOL_REL_TOL):
        reasons.append(u'area: {0} -> {1} m2'.format(o.get('area'), n.get('area')))
    return reasons


def compare(old, new, pos_tol=POS_TOL_MM):
    """Returns (added, deleted, modified):
       added    = [(uid, rec)]
       deleted  = [(uid, rec)]   (rec from the OLD snapshot)
       modified = [(uid, rec, reasons)]  (rec from the NEW state)"""
    added, deleted, modified = [], [], []
    for uid, n in new.items():
        o = old.get(uid)
        if o is None:
            added.append((uid, n))
        else:
            reasons = diff_rec(o, n, pos_tol)
            if reasons:
                modified.append((uid, n, reasons))
    for uid, o in old.items():
        if uid not in new:
            deleted.append((uid, o))
    return added, deleted, modified


# ---------------------------------------------------------------- UI helpers
def pick_link(doc):
    insts = [l for l in DB.FilteredElementCollector(doc)
             .OfClass(DB.RevitLinkInstance)
             if l.GetLinkDocument() is not None]
    if not insts:
        forms.alert('No loaded Revit links found in this model.',
                    exitscript=True)
    if len(insts) == 1:
        return insts[0]
    names = {}
    for l in insts:
        names[safe_name(l)] = l
    sel = forms.SelectFromList.show(sorted(names.keys()),
                                    title='Select the architectural link',
                                    button_name='Select')
    if not sel:
        script.exit()
    return names[sel]


def markable_view(view):
    return view.ViewType in (DB.ViewType.FloorPlan, DB.ViewType.CeilingPlan,
                             DB.ViewType.EngineeringPlan, DB.ViewType.AreaPlan,
                             DB.ViewType.Section, DB.ViewType.Elevation,
                             DB.ViewType.Detail)


# ---------------------------------------------------------------- marking
def _host_corners(rec, tr):
    b = rec.get('bb')
    if not b:
        return None
    xs = (b[0], b[3])
    ys = (b[1], b[4])
    zs = (b[2], b[5])
    pts = []
    for x in xs:
        for y in ys:
            for z in zs:
                p = DB.XYZ(x / FT_MM, y / FT_MM, z / FT_MM)
                pts.append(tr.OfPoint(p))
    return pts


def _plane_z(doc, vr, plane, default):
    try:
        lvl = doc.GetElement(vr.GetLevelId(plane))
        if lvl is None:
            return default
        return lvl.ProjectElevation + vr.GetOffset(plane)
    except Exception:
        return default


def _visible_test(doc, view):
    """Returns f(corners)->bool: is the element relevant for this view."""
    zrange = None
    if isinstance(view, DB.ViewPlan):
        try:
            vr = view.GetViewRange()
            top = _plane_z(doc, vr, DB.PlanViewPlane.TopClipPlane, 1e9)
            bottom = _plane_z(doc, vr, DB.PlanViewPlane.ViewDepthPlane, -1e9)
            cut = _plane_z(doc, vr, DB.PlanViewPlane.BottomClipPlane, bottom)
            zrange = (min(bottom, cut), top)
        except Exception:
            zrange = None

    crop = None
    try:
        is_plan = isinstance(view, DB.ViewPlan)
        if (not is_plan) or view.CropBoxActive:
            cb = view.CropBox
            crop = (cb.Transform.Inverse, cb.Min, cb.Max, is_plan)
    except Exception:
        crop = None

    def test(corners):
        if zrange is not None:
            zmin = min(p.Z for p in corners)
            zmax = max(p.Z for p in corners)
            if zmax < zrange[0] or zmin > zrange[1]:
                return False
        if crop is not None:
            inv, cmin, cmax, is_plan = crop
            loc = [inv.OfPoint(p) for p in corners]
            if (max(p.X for p in loc) < cmin.X or min(p.X for p in loc) > cmax.X
                    or max(p.Y for p in loc) < cmin.Y
                    or min(p.Y for p in loc) > cmax.Y):
                return False
            if not is_plan:
                if (max(p.Z for p in loc) < cmin.Z
                        or min(p.Z for p in loc) > cmax.Z):
                    return False
        return True
    return test


def _get_styles(doc):
    cats = doc.Settings.Categories
    lines = cats.get_Item(BIC.OST_Lines)
    out = {}
    for key, (name, rgb) in STYLES.items():
        if lines.SubCategories.Contains(name):
            sub = lines.SubCategories.get_Item(name)
        else:
            sub = cats.NewSubcategory(lines, name)
            sub.LineColor = DB.Color(rgb[0], rgb[1], rgb[2])
            sub.SetLineWeight(6, DB.GraphicsStyleType.Projection)
        out[key] = sub.GetGraphicsStyle(DB.GraphicsStyleType.Projection)
    return out


def _draw_box(doc, view, style, corners, pad_ft, note_text, note_type_id):
    o, r, u = view.Origin, view.RightDirection, view.UpDirection
    rs, us = [], []
    for p in corners:
        v = p - o
        rs.append(v.DotProduct(r))
        us.append(v.DotProduct(u))
    r0, r1 = min(rs) - pad_ft, max(rs) + pad_ft
    u0, u1 = min(us) - pad_ft, max(us) + pad_ft

    def at(a, b):
        return o.Add(r.Multiply(a)).Add(u.Multiply(b))

    pts = [at(r0, u0), at(r1, u0), at(r1, u1), at(r0, u1)]
    for i in range(4):
        line = DB.Line.CreateBound(pts[i], pts[(i + 1) % 4])
        dc = doc.Create.NewDetailCurve(view, line)
        dc.LineStyle = style
    if note_type_id is not None:
        try:
            DB.TextNote.Create(doc, view.Id, at(r0, u1), note_text, note_type_id)
        except Exception:
            pass


def mark_changes(doc, view, tr, added, deleted, modified):
    """Draws coloured boxes (detail lines) around changed elements in `view`.
    Returns (drawn, skipped_outside_view, failed)."""
    items = []
    for uid, rec in added:
        items.append(('added', rec, u'NEW'))
    for uid, rec, reasons in modified:
        short = 'MOD'
        if any(x.startswith('moved') for x in reasons):
            short += ' moved'
        if any(x.startswith('resized') for x in reasons):
            short += ' resized'
        if any(x.startswith('type') for x in reasons):
            short += ' type'
        items.append(('modified', rec, short))
    for uid, rec in deleted:
        items.append(('deleted', rec, u'DELETED'))

    visible = _visible_test(doc, view)
    pad = MARK_PAD_MM / FT_MM
    drawn = skipped = failed = 0
    with revit.Transaction('ArchDiff - mark changes'):
        styles = _get_styles(doc)
        try:
            note_type = doc.GetDefaultElementTypeId(
                DB.ElementTypeGroup.TextNoteType)
        except Exception:
            note_type = None
        for kind, rec, label in items:
            if drawn >= MAX_MARKS:
                break
            corners = _host_corners(rec, tr)
            if not corners or not visible(corners):
                skipped += 1
                continue
            text = u'{0} {1} #{2}'.format(NOTE_PREFIX, label, rec.get('id'))
            try:
                _draw_box(doc, view, styles[kind], corners, pad, text, note_type)
                drawn += 1
            except Exception:
                failed += 1
    return drawn, skipped, failed


def clear_marks(doc, view=None):
    """Delete all ArchDiff markers (whole project, or only `view`)."""
    ids = []
    if view is not None:
        col = DB.FilteredElementCollector(doc, view.Id)
    else:
        col = DB.FilteredElementCollector(doc)
    for e in col.OfCategory(BIC.OST_Lines).WhereElementIsNotElementType():
        if isinstance(e, DB.DetailCurve):
            try:
                if safe_name(e.LineStyle).startswith(STYLE_PREFIX):
                    ids.append(e.Id)
            except Exception:
                pass
    if view is not None:
        col = DB.FilteredElementCollector(doc, view.Id)
    else:
        col = DB.FilteredElementCollector(doc)
    for e in col.OfClass(DB.TextNote):
        try:
            if e.Text.startswith(NOTE_PREFIX):
                ids.append(e.Id)
        except Exception:
            pass
    if ids:
        with revit.Transaction('ArchDiff - clear marks'):
            doc.Delete(List[DB.ElementId](ids))
    return len(ids)


# ---------------------------------------------------------------- report
def print_report(output, added, deleted, modified):
    output.print_md('## ArchDiff report')
    output.print_md('**Added:** {0} | **Modified:** {1} | **Deleted:** {2}'
                    .format(len(added), len(modified), len(deleted)))
    cols = ['Category', 'Id (in link)', 'Type', 'Level', 'Details']
    if added:
        rows = [[r['cat'], r['id'], r['type'], r['level'], 'new element']
                for _, r in sorted(added, key=lambda x: x[1]['cat'])]
        output.print_table(table_data=rows, title='Added', columns=cols)
    if modified:
        rows = [[r['cat'], r['id'], r['type'], r['level'], '; '.join(rs)]
                for _, r, rs in sorted(modified, key=lambda x: x[1]['cat'])]
        output.print_table(table_data=rows, title='Modified', columns=cols)
    if deleted:
        rows = [[r['cat'], r['id'], r['type'], r['level'], 'no longer in link']
                for _, r in sorted(deleted, key=lambda x: x[1]['cat'])]
        output.print_table(table_data=rows, title='Deleted', columns=cols)
