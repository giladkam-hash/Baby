# ArchDiff (pyRevit extension)

Marks differences between a linked architectural model and a saved baseline.
Read-only: it never changes the linked model or your elements.
Only adds removable marker detail-lines/notes (styles `ArchDiff_*`).

Install: copy the `ArchDiff.extension` folder into a folder registered in
pyRevit (Settings > Custom Extension Directories), then Reload.

Buttons: **Snapshot Baseline**, **Compare to Baseline**, **Clear Marks**.
Edit `CATEGORIES` / tolerances at the top of `lib/archdiff.py`.
