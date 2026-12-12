"""An antenna operator sign-off scoped to clock ticks and frequency bands."""
from dataclasses import dataclass

from ..database import DomainError
from ..layout.contracts import Interval, label, unique_labels


@dataclass(frozen=True)
class AntennaFlag:
    notice: str
    antenna: str
    bands: tuple[str, ...]
    window: Interval
    reason: str

    @classmethod
    def from_payload(cls, scan, payload):
        notice = label(payload.get('notice'), 'notice')
        antenna = scan.antenna(payload.get('antenna'))
        bands = unique_labels(payload.get('bands'), 'bands')
        for band in bands:
            scan.band_name(band)
        reason = payload.get('reason')
        if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 240:
            raise DomainError('reason must have 1 to 240 characters')
        return cls(notice, antenna, bands, scan.window(payload), reason.strip())

    def payload(self):
        return {'notice': self.notice, 'antenna': self.antenna, 'bands': list(self.bands),
                **self.window.payload(), 'reason': self.reason}

    def intersects(self, interval):
        return self.window.start < interval.end and interval.start < self.window.end
