# -*- coding: utf-8 -*-
__title__ = 'Compare\nto Baseline'
__doc__ = ('Compare the linked architectural model with the saved baseline, '
           'print a report and (optionally) mark the differences in the '
           'active view. Nothing is modified in the link or in your elements.')

from pyrevit import revit, forms, script
import archdiff

doc = revit.doc
view = doc.ActiveView
output = script.get_output()

link = archdiff.pick_link(doc)
link_doc = link.GetLinkDocument()
tr = link.GetTotalTransform()

baseline = archdiff.load_snapshot(doc, link_doc)
if baseline is None:
    if forms.alert('No baseline exists yet for link "{0}".\n\n'
                   'Create one now from the current state?'
                   .format(link_doc.Title), yes=True, no=True):
        els = archdiff.collect(link_doc)
        archdiff.save_snapshot(doc, link_doc, els)
        forms.alert('Baseline saved ({0} elements). Run Compare again after '
                    'the architect updates the model.'.format(len(els)))
    script.exit()

current = archdiff.collect(link_doc)
added, deleted, modified = archdiff.compare(baseline['elements'], current)

output.print_md('Baseline saved: **{0}**  |  Link: **{1}**'
                .format(baseline.get('saved'), link_doc.Title))
archdiff.print_report(output, added, deleted, modified)

total = len(added) + len(deleted) + len(modified)
if total == 0:
    forms.alert('No differences found.')
else:
    if archdiff.markable_view(view):
        if forms.alert('{0} differences found.\n\nMark them in the active view '
                       '"{1}"?\n(green = new, orange = modified, red = deleted)'
                       .format(total, view.Name), yes=True, no=True):
            drawn, skipped, failed = archdiff.mark_changes(
                doc, view, tr, added, deleted, modified)
            output.print_md('Marked **{0}** | outside view: {1} | failed: {2}'
                            .format(drawn, skipped, failed))
    else:
        forms.alert('{0} differences found (see report).\n\nMarking works in '
                    'plan / section / elevation views, not in 3D or sheets.'
                    .format(total))

if forms.alert('Set the current state as the new baseline?',
               yes=True, no=True):
    archdiff.save_snapshot(doc, link_doc, current)
    output.print_md('New baseline saved.')
