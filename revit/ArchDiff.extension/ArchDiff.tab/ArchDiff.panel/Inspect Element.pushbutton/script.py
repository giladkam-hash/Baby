# -*- coding: utf-8 -*-
__title__ = 'Inspect\nElement'
__doc__ = ('READ-ONLY. Pick any element (also inside a link) and print its '
           'category, family, type, location and parameters.')

from pyrevit import revit, DB, forms, script
from Autodesk.Revit.UI.Selection import ObjectType
import archdiff

doc = revit.doc
uidoc = revit.uidoc
output = script.get_output()

choice = forms.CommandSwitchWindow.show(
    ['Element in a LINKED model', 'Element in MY model'],
    message='What do you want to inspect?')
if not choice:
    script.exit()

try:
    if choice.startswith('Element in a'):
        ref = uidoc.Selection.PickObject(ObjectType.LinkedElement,
                                         'Pick an element inside the link')
        inst = doc.GetElement(ref.ElementId)
        src = inst.GetLinkDocument()
        el = src.GetElement(ref.LinkedElementId)
        T = inst.GetTotalTransform()
    else:
        ref = uidoc.Selection.PickObject(ObjectType.Element, 'Pick an element')
        src = doc
        el = doc.GetElement(ref.ElementId)
        T = DB.Transform.Identity
except Exception:
    script.exit()

output.print_md('## {0}'.format(archdiff.safe_name(el)))
cat = el.Category.Name if el.Category else '-'
output.print_md('* Model: **{0}**\n* Class: `{1}`\n* Category: **{2}**\n* Type: **{3}**\n'
                '* Id: {4}\n* View-specific (OwnerViewId): {5}'.format(
                    src.Title, el.GetType().Name, cat,
                    archdiff.type_label(src, el), archdiff.id_int(el.Id),
                    archdiff.id_int(el.OwnerViewId)
                    if el.OwnerViewId != DB.ElementId.InvalidElementId else 'no'))
try:
    loc = el.Location
    if isinstance(loc, DB.LocationPoint):
        p = T.OfPoint(loc.Point)
        output.print_md('* Location (host mm): {0:.0f}, {1:.0f}, {2:.0f}'.format(
            p.X * 304.8, p.Y * 304.8, p.Z * 304.8))
    elif isinstance(loc, DB.LocationCurve):
        a = T.OfPoint(loc.Curve.GetEndPoint(0))
        b = T.OfPoint(loc.Curve.GetEndPoint(1))
        output.print_md('* Curve (host mm): ({0:.0f},{1:.0f},{2:.0f}) -> ({3:.0f},{4:.0f},{5:.0f})'
                        .format(a.X * 304.8, a.Y * 304.8, a.Z * 304.8,
                                b.X * 304.8, b.Y * 304.8, b.Z * 304.8))
except Exception:
    pass

rows = []
for p in el.Parameters:
    try:
        v = p.AsValueString()
        if v is None:
            v = p.AsString()
        rows.append([p.Definition.Name, str(p.StorageType), v if v is not None else ''])
    except Exception:
        pass
output.print_table(table_data=sorted(rows), title='Parameters',
                   columns=['Name', 'Storage', 'Value'])
