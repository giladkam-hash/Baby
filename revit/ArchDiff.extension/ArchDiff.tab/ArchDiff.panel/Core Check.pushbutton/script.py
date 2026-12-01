# -*- coding: utf-8 -*-
__title__ = 'Core\nCheck'
__doc__ = ('READ-ONLY. Compares your structural walls with the CORE of the '
           'architectural walls in the linked model, for the active plan '
           '(one storey). Writes an HTML report; changes nothing in the model.')

import os
import tempfile
import datetime

from pyrevit import revit, DB, forms, script
import archdiff
import corecheck as cc

doc = revit.doc
view = doc.ActiveView
output = script.get_output()

if not isinstance(view, DB.ViewPlan) or view.GenLevel is None:
    forms.alert('Open a floor plan view first (the check runs on one storey).',
                exitscript=True)

# --- read-only audit: count any document change events during the run ----
changes = [0]


def _on_change(sender, args):
    changes[0] += 1


app = doc.Application
try:
    app.DocumentChanged += _on_change
except Exception:
    app = None
was_modified = doc.IsModified

link = archdiff.pick_link(doc)
link_doc = link.GetLinkDocument()
T = link.GetTotalTransform()

rng = cc.storey_range(doc, view)
output.print_md('### Core Check - level **{0}**'.format(archdiff.safe_name(view.GenLevel)))
output.print_md('Z range: {0:.0f} .. {1:.0f} mm (level {2:.0f} mm, slab {3:.0f} mm{4}) '
                '| Link: **{5}**'.format(
                    rng['z_low'], rng['z_high'], rng['z_level'], rng['slab'],
                    '' if rng['slab_found'] else ', DEFAULT - no slab of yours found',
                    link_doc.Title))

arch_all, skipped_a = cc.collect_walls(link_doc, T, 'arch', rng)
mine, skipped_m = cc.collect_walls(doc, DB.Transform.Identity, 'mine', rng)

arch = [w for w in arch_all if w.core >= cc.MIN_CORE_MM]
arch_thin = [w for w in arch_all if w.core < cc.MIN_CORE_MM]
findings = cc.compare(arch, mine, arch_thin)

header = (u'מפלס: {0} | טווח גובה: {1:.0f}..{2:.0f} מ"מ | קישור: {3} | קירות אדריכל '
          u'עם ליבה &ge; {4:.0f} מ"מ: {5} (מחיצות שלא נבדקו: {6}) | הקירות שלך: {7}'
          .format(archdiff.safe_name(view.GenLevel), rng['z_low'], rng['z_high'],
                  link_doc.Title, cc.MIN_CORE_MM, len(arch), len(arch_thin),
                  len(mine)))

path = os.path.join(tempfile.gettempdir(), 'CoreCheck_{0}.html'.format(
    datetime.datetime.now().strftime('%Y%m%d_%H%M%S')))
cc.write_report(path, header, arch, arch_thin, mine, findings, skipped_a,
                skipped_m)

output.print_md('Arch walls analysed: **{0}** (core >= {1:.0f} mm), thin/partitions: '
                '{2}, yours: **{3}**, findings: **{4}**'.format(
                    len(arch), cc.MIN_CORE_MM, len(arch_thin), len(mine), len(findings)))
for n, f in enumerate(findings, 1):
    mine_link = output.linkify(DB.ElementId(f['mine'].id)) if f['mine'] else '-'
    output.print_md('{0}. **{1}** - {2} | yours: {3} | arch id: {4}'.format(
        n, f['kind'], f['text'], mine_link, f['arch'].id if f['arch'] else '-'))
if skipped_a or skipped_m:
    output.print_md('Not analysed: arch {0}, yours {1} (reasons are in the HTML report)'
                    .format(len(skipped_a), len(skipped_m)))

try:
    os.startfile(path)
except Exception:
    output.print_md('Report saved: `{0}`'.format(path))

if app is not None:
    try:
        app.DocumentChanged -= _on_change
    except Exception:
        pass
output.print_md('**Read-only check:** document-changed events during run = {0}; '
                'IsModified before/after = {1}/{2}'.format(
                    changes[0], was_modified, doc.IsModified))
