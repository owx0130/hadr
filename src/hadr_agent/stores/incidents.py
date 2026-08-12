"""Mutable incident store: the agent's beliefs about suspected fires.

Day-1 warm-up: the dataclass and signatures ship; you implement the bodies to
the contracts in the docstrings below (acceptance scenarios STORE-I* in
features/incidents.feature). Unlike reports, incidents are revised as evidence
accrues: `update` merges new belief, `link` attaches supporting reports,
`close` retires an incident with a reason. The simulator never sees this store;
it is pure participant memory. Keep the store a dict.

`path` is a write-only JSON log for debugging: the constructor clears it (each
session starts fresh) and every mutation rewrites it. It is never read back.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

# Belief lifecycle.
STATUS_OPEN = "open"
STATUS_CLOSED = "closed"


@dataclass
class Incident:
    """The minimal starting belief. Fields you discover as evidence accrues
    (building_id, severity, headcount, contradiction, close_reason, a
    confidence/belief-strength of your own design, ...) are deliberately absent -
    add them when a scenario forces your hand. `open` and `update` take **fields,
    so the belief grows without changing their signatures."""

    incident_id: str
    incident_type: str
    coords: tuple[float, float]
    status: str = STATUS_OPEN
    report_ids: list[str] = field(default_factory=list)
    created_tick: int = 0
    updated_tick: int = 0
    # Grown because a scenario forced it: severity (STORE-I1, STORE-I3),
    # close_reason (close), building_id (an open() argument, so it must land
    # somewhere), notes (dispatch's file_incident_update passes it to update).
    building_id: str | None = None
    severity: str | None = None
    close_reason: str | None = None
    notes: str = ""


# The writable belief surface: update() rejects anything not named here.
_FIELD_NAMES = frozenset(f.name for f in fields(Incident))


class IncidentStore:
    def __init__(self, path: Path | None = None):
        # `_seq` backs fresh ids ("inc-1", "inc-2", ...).
        self._by_id: dict[str, Incident] = {}
        self._seq = 0
        self._path = path  # write-only debug log; clear it here if it exists
        if self._path:
            self._path.unlink(missing_ok=True)

    def _log(self) -> None:
        """Rewrite the whole debug log. Write-only; nothing ever reads it back."""
        if self._path:
            self._path.write_text(json.dumps([asdict(i) for i in self.all()], indent=2))

    def _require(self, incident_id: str) -> Incident:
        """The mutators return an Incident, so a bad id is an error, not None.
        Callers that may not hold a real id (dispatch._run_tool) check get() first."""
        inc = self._by_id.get(incident_id)
        if inc is None:
            raise KeyError(f"no such incident {incident_id!r}")
        return inc

    def open(
        self,
        incident_type: str,
        coords: tuple[float, float],
        tick: int,
        building_id: str | None = None,
        **fields,
    ) -> Incident:
        """Create a new incident with a fresh unique id, status open, and
        created/updated tick = tick (STORE-I1). Extra belief fields (severity,
        headcount, ...) arrive as kwargs. Log. Return it."""
        self._seq += 1
        inc = Incident(
            incident_id=f"inc-{self._seq}",
            incident_type=incident_type,
            coords=coords,
            status=STATUS_OPEN,
            created_tick=tick,
            updated_tick=tick,
            building_id=building_id,
            # An unknown belief field fails here, in the dataclass constructor.
            **fields,
        )
        self._by_id[inc.incident_id] = inc
        self._log()
        return inc

    def get(self, incident_id: str) -> Incident | None:
        """Return the incident, or None (STORE-I1)."""
        return self._by_id.get(incident_id)

    def all(self) -> list[Incident]:
        """All incidents."""
        return list(self._by_id.values())

    def find(
        self,
        near: tuple[float, float] | None = None,
        radius: float | None = None,
        incident_type: str | None = None,
        status: str | None = STATUS_OPEN,
    ) -> list[Incident]:
        """Incidents matching an optional status (default open; status=None
        matches any), an optional incident_type, and an optional spatial window
        (near+radius together), sorted NEAREST FIRST when `near` is given
        (STORE-I2, STORE-I5, STORE-I6). Signposts reconciliation's match step."""
        out: list[Incident] = []
        for inc in self.all():
            if status is not None and inc.status != status:
                continue
            if incident_type is not None and inc.incident_type != incident_type:
                continue
            # near+radius are a pair: one alone leaves the spatial filter off.
            if near is not None and radius is not None and math.dist(inc.coords, near) > radius:
                continue
            out.append(inc)
        if near is not None:
            out.sort(key=lambda i: math.dist(i.coords, near))
        return out

    def update(
        self, incident_id: str, tick: int | None = None, **fields
    ) -> Incident:
        """Set the given belief fields on an incident (an unknown field name is
        an error), bump updated_tick when `tick` is given, log, return it
        (STORE-I3)."""
        inc = self._require(incident_id)
        unknown = set(fields) - _FIELD_NAMES
        if unknown:
            raise ValueError(f"unknown incident field(s): {', '.join(sorted(unknown))}")
        for name, value in fields.items():
            setattr(inc, name, value)
        if tick is not None:
            inc.updated_tick = tick
        self._log()
        return inc

    def link(
        self, incident_id: str, report_id: str, tick: int | None = None
    ) -> Incident:
        """Attach a supporting report_id (idempotent - no duplicates), bump
        updated_tick when `tick` is given, log, return it (STORE-I4)."""
        inc = self._require(incident_id)
        if report_id not in inc.report_ids:
            inc.report_ids.append(report_id)
        if tick is not None:
            inc.updated_tick = tick
        self._log()
        return inc

    def close(
        self, incident_id: str, reason: str, tick: int | None = None
    ) -> Incident:
        """Retire an incident: status closed, close_reason = reason, bump
        updated_tick when `tick` is given, log. A closed incident is excluded
        from find(status="open") (STORE-I5)."""
        inc = self._require(incident_id)
        inc.status = STATUS_CLOSED
        inc.close_reason = reason
        if tick is not None:
            inc.updated_tick = tick
        self._log()
        return inc
