# ArchDiff (pyRevit extension)

Marks differences between a linked architectural model and a saved baseline.
Read-only: it never changes the linked model or your elements.
Only adds removable marker detail-lines/notes (styles `ArchDiff_*`).

Install: copy the `ArchDiff.extension` folder into a folder registered in
pyRevit (Settings > Custom Extension Directories), then Reload.

Buttons: **Snapshot Baseline**, **Compare to Baseline**, **Clear Marks**.
Edit `CATEGORIES` / tolerances at the top of `lib/archdiff.py`.

## Core Check (read-only)
Compares your walls with the CORE of the linked architectural walls for the
active plan. Writes an HTML report to the temp folder; changes nothing in the
model (no transactions). **Inspect Element** prints the data of any picked
element (also inside a link) - read-only.
