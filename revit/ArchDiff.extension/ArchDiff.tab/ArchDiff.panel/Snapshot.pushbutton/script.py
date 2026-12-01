# -*- coding: utf-8 -*-
__title__ = 'Snapshot\nBaseline'
__doc__ = ('Save the current state of the linked architectural model as the '
           'baseline that Compare will check against.')

from pyrevit import revit, forms
import archdiff

doc = revit.doc
link = archdiff.pick_link(doc)
link_doc = link.GetLinkDocument()

elements = archdiff.collect(link_doc)
path = archdiff.save_snapshot(doc, link_doc, elements)

forms.alert('Baseline saved.\n\nLink: {0}\nElements: {1}\n\n{2}'
            .format(link_doc.Title, len(elements), path))
