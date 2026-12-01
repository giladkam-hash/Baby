# -*- coding: utf-8 -*-
__title__ = 'Clear\nMarks'
__doc__ = 'Delete the ArchDiff marker lines and notes.'

from pyrevit import revit, forms
import archdiff

doc = revit.doc
choice = forms.CommandSwitchWindow.show(
    ['This view only', 'Entire project'], message='Delete ArchDiff markers:')
if choice:
    view = doc.ActiveView if choice == 'This view only' else None
    n = archdiff.clear_marks(doc, view)
    forms.alert('Deleted {0} marker elements.'.format(n))
