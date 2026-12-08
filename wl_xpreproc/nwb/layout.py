"""The layout number this code writes, and where a file keeps it (design spec
`2026-12-08-nwb-reader-design.md` sections 2 and 4).

A layout number describes the whole file as the builder writes it: any change
to what the builder writes, in shape or in meaning, is a new number, and the
reader (`read.py`) keeps a frozen branch for every number ever written. This
module imports nothing, so the reader can read it without the writer's
libraries."""

#: The layout the builder writes.
LAYOUT = 1

#: The one-row table that carries the layout number and the file's identity.
IDENTITY_MODULE = "wl_xpreproc"
IDENTITY_TABLE = "file_identity"
IDENTITY_PATH = f"/processing/{IDENTITY_MODULE}/{IDENTITY_TABLE}"
