"""Coverage is a worker clock acknowledgement, independent of usable samples."""
from dataclasses import dataclass

from ..layout.contracts import Interval


@dataclass(frozen=True)
class Completion:
    band: str
    interval: Interval
    worker: str

    @classmethod
    def from_payload(cls, scan, payload):
        from ..layout.contracts import label

        return cls(scan.band_name(payload.get('band')), scan.window(payload),
                   label(payload.get('worker'), 'worker'))


@dataclass(frozen=True)
class Readiness:
    band: str
    covered: tuple[Interval, ...]
    missing: tuple[Interval, ...]
    workers: tuple[str, ...]

    @property
    def complete(self):
        return not self.missing

    def payload(self):
        return {'band': self.band, 'complete': self.complete,
                'covered': [window.payload() for window in self.covered],
                'missing': [window.payload() for window in self.missing],
                'workers': list(self.workers)}
