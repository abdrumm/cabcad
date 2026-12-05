"""Warehouse work-order defaults: vehicle (Van / Box Truck), crew count and start time.

Only the defaults and the header text live here (Brook, t847u, Dec 5, 2026). There is no full
work-order generator yet. The defaults are data in config/warehouse_wo.json so a shop can change
them; CABCAD_WO_CONFIG points at another file. Unknown values print TBD.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from . import jobheader as jh

REPO = Path(__file__).resolve().parents[1]
BUILTIN = {
    "default_time": "8:00 AM",
    "vehicles": ["Van", "Box Truck"],
    "types": {
        "delivery": {"label": "Delivery (meeting the installers on site)", "vehicle": "", "crew": 1, "note": ""},
        "pickup_vendor": {"label": "Pickup from a vendor", "vehicle": "Van", "crew": 1, "note": ""},
        "pickup_rework": {"label": "Pickup from a jobsite for rework", "vehicle": "", "crew": 2, "note": ""},
    },
}


class WOError(ValueError):
    pass


def config() -> dict:
    path = Path(os.environ.get("CABCAD_WO_CONFIG") or REPO / "config" / "warehouse_wo.json")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return BUILTIN
    return {**BUILTIN, **data, "types": {**BUILTIN["types"], **data.get("types", {})}}


def wo_types() -> list[str]:
    return list(config()["types"])


def defaults_for(wo_type: str) -> dict:
    """{'type', 'label', 'vehicle', 'crew', 'time', 'note'} for a WO type. Vehicle is '' when the load decides."""
    cfg = config()
    if wo_type not in cfg["types"]:
        raise WOError(f"Unknown WO type {wo_type!r}; use one of {', '.join(cfg['types'])}.")
    t = cfg["types"][wo_type]
    return {"type": wo_type, "label": t.get("label", wo_type), "vehicle": t.get("vehicle", ""),
            "crew": int(t.get("crew", 1)), "time": cfg.get("default_time", "8:00 AM"), "note": t.get("note", "")}


def wo_lines(wo_type: str, *, vehicle: str | None = None, crew: int | None = None, time: str | None = None,
             **header) -> list[str]:
    """The top of a warehouse WO: job header, then vehicle, crew and time (defaults unless given)."""
    d = defaults_for(wo_type)
    veh = jh.tbd(vehicle if vehicle is not None else d["vehicle"])
    if veh != jh.TBD and veh not in config()["vehicles"]:
        raise WOError(f"Vehicle is one of {', '.join(config()['vehicles'])}.")
    n = crew if crew is not None else d["crew"]
    return [d["label"], ""] + jh.header_lines(**header) + [
        f"Time: {jh.tbd(time or d['time'])}", f"Vehicle: {veh}", f"Warehouse workers: {n}"]
