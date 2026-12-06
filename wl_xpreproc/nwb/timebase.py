"""`processing/timebase`: how every time in the file was put on one clock
(design spec `2026-09-28-nwb-builder-design.md` sections 3 and 4).

**Every time in the file is session seconds on the session's clock: the sync
box's barcode, the authoritative clock, or, where the sync box did not record
the session throughout, the NI's first sample (design spec
`2026-10-18-training-records-and-backup-clock-design.md`, amendments 46 and
50). A PTP stamp, when a device carries one, may appear here only as a column
labelled a cross-check, never as the timestamps of any data** (section 4.4;
wl-works' time-service design section 4). Every text is the sync box's unless
the NI kept time."""

from __future__ import annotations

from pynwb import NWBFile
from pynwb.core import DynamicTable

from wl_xpreproc.nwb.columns import column
from wl_xpreproc.timebase.bridges import BRIDGE_SOURCES


def _table(name: str, description: str, rows: list[dict], fields: dict[str, str]) -> DynamicTable:
    return DynamicTable(name=name, description=description,
                        columns=[column(field, text, [row[field] for row in rows]) for field, text in fields.items()])


# Each text that names the clock, by `timebase.SessionClock`'s source: the
# sync box's as they always were, and the NI's (part 3b-1).
_TEXTS = {
    "syncbox": {
        "module": ("How every time in this file was placed on session time: t = 0 is the sync box's first "
                   "barcode, the authoritative clock. PTP, where present, is a cross-check only."),
        "tier": "A to D (parent spec section 4.7).",
        "drift": "Clock drift against the sync box, parts per million.",
        "source": "barcode: the first barcode's own value (seconds since 2020-01-01 UTC); manifest: started_at.",
        "difference": "started_at minus the barcode's time of t = 0, seconds.",
        "worst_residual": "Largest barcode residual, microseconds.",
        "fitted_rate": "The rate fitted against the barcodes.",
        "residual_rms": "RMS barcode residual, microseconds.",
        "first_sample": "Native index of the segment's first barcode.",
    },
    "nidq": {
        "module": ("How every time in this file was placed on session time: t = 0 is the NI's first sample, the "
                   "NI keeping time because the sync box did not record the session throughout. PTP, where "
                   "present, is a cross-check only."),
        "tier": ("A to D, or N: the NI kept time and its codes hold every run (parent spec section 4.7; design "
                 "spec 2026-10-18 section 7)."),
        "drift": "Clock drift against the session's clock, parts per million.",
        "source": ("barcode: the first barcode's own value (seconds since 2020-01-01 UTC); manifest: started_at; "
                   "rig_clock: the rig's clock fit to session time (core.RigClock.rig_at_zero); nidq_meta: the "
                   "first NI file's fileCreateTime, in the NI machine's time zone. Under the NI, rig_clock, else "
                   "nidq_meta, else manifest, each within 60 s of started_at."),
        "difference": ("started_at minus the source's time of t = 0, seconds; for manifest, minus the first of "
                       "rig_clock and nidq_meta that disagreed, NaN where neither gave a time."),
        # Under the NI, SpikeGLX is on the identity map, Intan is fitted by its
        # strobe edges (part 3b-2), and the sync box, the eye tracker and the
        # cameras by the NI's own barcodes, over the part the box covered
        # (part 3b-3; amendment 63). Each text holds where the NI decoded no
        # barcode and so placed nothing by one.
        "worst_residual": ("Largest residual, microseconds: under the NI, 0 for SpikeGLX on the identity map, Intan's "
                           "largest strobe residual where it was fitted, the largest barcode residual of a system "
                           "the NI's barcodes placed, and the eye tracker's largest residual about its analog copy "
                           "where the copy placed it."),
        "fitted_rate": ("The rate on the session's clock: SpikeGLX's nominal rate on the identity map; Intan's rate "
                        "fitted against the NI's strobes; a system the NI's barcodes placed, its rate fitted against "
                        "them; the eye tracker placed by its analog copy, its rate fitted against the copy; NaN for "
                        "a system not placed on the NI's clock."),
        "residual_rms": ("RMS residual, microseconds: 0 for SpikeGLX on the identity map; Intan's RMS strobe "
                         "residual; a system the NI's barcodes placed, its RMS barcode residual; the eye tracker placed "
                         "by its analog copy, its RMS residual about the copy; NaN for a system not placed on the "
                         "NI's clock."),
        "first_sample": ("Native index the segment's offset is anchored to: 0 for SpikeGLX, the NI's first file "
                         "being session time; for Intan, the first strobe edge matched to the NI's; for a system the "
                         "NI's barcodes placed, the segment's first barcode; for the eye tracker placed by its analog "
                         "copy, the eye row at the copy's first pair."),
        # Ruling R15: `time_source` is the mechanism attempted, so a system
        # left out, or one whose barcode cable was dead, stores `barcode`
        # beside `unfittable`. Each mechanism is stated for both statuses, so
        # every row reads true.
        "time_source": ("How the system was placed on the NI's clock where fit_status is fitted, and how placing it "
                        "was attempted where it is unfittable: clock, SpikeGLX on the identity map; strobes, Intan "
                        "by its strobe edges matched to the NI's; barcode, by the NI's own barcodes, over the part "
                        "the sync box covered: where fitted they placed it, where unfittable they placed none of "
                        "it; analog, by its analog copy on the NI, matched over the whole recording: where fitted "
                        "it placed the whole file, where unfittable the copy was found but refused and none of the "
                        "file was placed; none, by no mechanism, not placed."),
    },
}


# Lab time (part 4a; design spec `2026-10-18-training-records-and-backup-clock-
# design.md` amendments 21-24): the rig's own clock keeps the time, its timed
# event log the session's codes. No system is placed by a barcode on it: each
# is left out and named (section 6.4), so its rows read as not placed.
_TEXTS["lab"] = {
    "module": ("How every time in this file was placed on session time: t = 0 is the rig's open, on the rig's own "
               "clock, lab time keeping time because neither the sync box nor the NI recorded the session "
               "throughout; the session's codes are the rig's timed event log, each word at the instant read just "
               "after it was sent, whose offset from the strobe is not yet measured. No other system is placed on "
               "this clock."),
    "tier": ("A to D, N, or L: lab time kept time, the rig's log decoding with no loss, every process of the rig "
             "joined, no sync box having recorded a part, whose cross-check is not yet built, and no other device "
             "recorded, none being placeable on lab time yet (design spec 2026-10-18 amendments 24, 88 to 90 and "
             "100)."),
    "drift": "Clock drift against the session's clock, parts per million; NaN for a system not placed on it.",
    "source": ("lab_time: the rig's open, its computer synchronised then; rig_clock: the rig's open, its computer "
               "not confirmed synchronised then. Under lab time t = 0 is always the rig's open."),
    "difference": "started_at minus the rig's open, seconds.",
    "worst_residual": "Largest residual, microseconds: 0, since no system is fitted under lab time.",
    "fitted_rate": "The rate on the session's clock: NaN for every system, none being placed on lab time.",
    "residual_rms": "RMS residual, microseconds: NaN for every system, none being placed on lab time.",
    "first_sample": "Native index the segment's offset is anchored to: no segment is placed under lab time.",
}


def add_timebase(nwb: NWBFile, provenance: dict, clocks: list[dict], segments: list[dict],
                 clock_reference: dict, clock: str) -> None:
    """The session's timing provenance, every system's clock fit, every
    segment's placement on session time, and where the wall-clock time of
    t = 0 came from, described by `clock`, the session's clock
    (`timebase.SessionClock.source`). With `system_clocks` and `segments`
    every native timestamp is recoverable (parent spec section 4.5)."""
    texts = _TEXTS[clock]
    module = nwb.create_processing_module(name="timebase", description=texts["module"])
    module.add(_table("timing_provenance", "TimingProvenance: the session's timing tier and its evidence.", [provenance], {
        "tier": texts["tier"],
        "n_systems_aligned": "Systems placed on session time.",
        "n_segments": "Segments aligned.",
        "n_rejected_segments": "Segments that could not be aligned.",
        "worst_residual_us": texts["worst_residual"],
        "worst_drift_ppm": "Largest clock drift, parts per million.",
    }))
    module.add(_table("system_clocks", "SystemTimebase: each system's fitted clock.", clocks, {
        "system": "Acquisition system.",
        "fit_status": "fitted, no_recording or unfittable.",
        "nominal_rate_hz": "The system's nominal sampling rate.",
        "fitted_rate_hz": texts["fitted_rate"],
        "drift_ppm": texts["drift"],
        "residual_us_rms": texts["residual_rms"],
        # Only the NI's clock places systems differently; the sync box's file
        # is as it was.
        **({"time_source": texts["time_source"]} if clock == "nidq" else {}),
    }))
    module.add(_table("segments", "core.Segment: each recording file's placement on session time.", segments, {
        "system": "Acquisition system.",
        "file_path": "The recording file, relative to its system's folder.",
        "first_sample": texts["first_sample"],
        "offset_s": "session_s = native_s / scale + offset_s.",
        "start_s": "Session time of the file's first sample.",
        "end_s": "Session time one sample past the file's last.",
        "n_samples": "True samples spanned, dropped frames included.",
    }))
    module.add(_table("clock_reference", "Where the wall-clock time of session t = 0 came from (section 4.2).",
                      [clock_reference], {
        "source": texts["source"],
        "reference_datetime": "The wall-clock time of t = 0, ISO 8601 UTC.",
        "manifest_started_at": "The session manifest's started_at, ISO 8601 UTC.",
        "started_at_difference_s": texts["difference"],
    }))


def bridge_notes(bridges: list[dict], segments: list[dict]) -> list[str]:
    """The timing notes a sync box restart adds (design spec
    `2026-12-01-syncbox-bridges-design.md` section 5.5, rulings R17 and P12):
    one line per `TimingProvenance.Bridge` row, in `box_clock` order, joined
    to its first segment's `file_path`. A placed clock names its bridge and
    precision, an unplaced one its reason; the downtime follows, filled or
    lost, or "no downtime" where the row has none. Then one line per segment
    placed through a placed clock (`core.Segment.box_clock`). Empty without a
    bridge row, so a file with no restart gains nothing."""
    by_clock = {row["box_clock"]: row for row in bridges}
    notes = []
    for row in sorted(bridges, key=lambda row: row["box_clock"]):
        head = f"the sync box restarted: its clock from {row['file_path']} is "
        if row["bridge"] == "none":
            note = head + f"not placed on session time: {row['bridge_through']}"
        else:
            source = BRIDGE_SOURCES.get(row["bridge_through"], row["bridge_through"])
            note = (head + f"placed on session time by {source} over {row['bridge_pairs']} pairs, to "
                    f"{row['bridge_residual_ms_rms']:.3f} ms RMS and {row['bridge_residual_ms_max']:.3f} ms at most")
        if row["downtime_start_s"] is None or row["downtime_stop_s"] is None:
            note += "; no downtime"
        else:
            span = f"; its downtime, {row['downtime_start_s']:.3f} s to {row['downtime_stop_s']:.3f} s, "
            note += span + (f"is filled from the NI's {row['filled_words']} code words"
                            if row["filled_words"] is not None else "lost the box's code words")
        notes.append(note)
    for row in sorted((row for row in segments if row["box_clock"] is not None),
                      key=lambda row: (row["box_clock"], row["system"], row["segment_id"])):
        bridge = by_clock.get(row["box_clock"])
        if bridge is None or bridge["bridge"] == "none":
            continue
        notes.append(f"{row['system']} file {row['segment_id']} is placed through the sync box's clock from "
                     f"{bridge['file_path']}, so its times are as good as that clock's bridge, "
                     f"{bridge['bridge_residual_ms_max']:.3f} ms at most")
    return notes
