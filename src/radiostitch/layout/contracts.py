"""The scan plan fixes the coordinate system of incoming correlations."""
from dataclasses import dataclass
import re

from ..database import DomainError


def label(value, field):
    if not isinstance(value, str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}', value):
        raise DomainError(f'{field} must be a short identifier')
    return value


def integer(value, field, *, minimum=0, maximum=2**63 - 1):
    if type(value) is not int or not minimum <= value <= maximum:
        raise DomainError(f'{field} must be an integer from {minimum} to {maximum}')
    return value


def object_list(value, field):
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise DomainError(f'{field} must be an array of objects')
    return value


def unique_labels(value, field):
    if not isinstance(value, list) or not value:
        raise DomainError(f'{field} must be a nonempty array of identifiers')
    result = sorted(label(item, field) for item in value)
    if len(set(result)) != len(result):
        raise DomainError(f'{field} contains duplicate identifiers')
    return tuple(result)


@dataclass(frozen=True, order=True)
class Interval:
    start: int
    end: int

    @classmethod
    def from_payload(cls, payload):
        start = integer(payload.get('start'), 'start')
        end = integer(payload.get('end'), 'end')
        if start >= end:
            raise DomainError('start must precede end')
        return cls(start, end)

    def contains(self, tick):
        return self.start <= tick < self.end

    def contains_interval(self, interval):
        return self.start <= interval.start < interval.end <= self.end

    def payload(self):
        return {'start': self.start, 'end': self.end}


@dataclass(frozen=True)
class Band:
    name: str
    lower_hz: int
    upper_hz: int

    @classmethod
    def from_payload(cls, payload):
        start = integer(payload.get('lower_hz'), 'lower_hz', minimum=1)
        end = integer(payload.get('upper_hz'), 'upper_hz', minimum=1)
        if start >= end:
            raise DomainError('frequency bounds must be increasing')
        return cls(label(payload.get('name'), 'band'), start, end)

    def payload(self):
        return {'name': self.name, 'lower_hz': self.lower_hz, 'upper_hz': self.upper_hz}


@dataclass(frozen=True)
class Scan:
    name: str
    clock: Interval
    antennas: tuple[str, ...]
    bands: tuple[Band, ...]

    @classmethod
    def from_payload(cls, payload):
        from .plan import validate_bands

        name = label(payload.get('scan'), 'scan')
        antennas = unique_labels(payload.get('antennas'), 'antennas')
        if len(antennas) < 2:
            raise DomainError('a correlation requires at least two antennas')
        bands = [Band.from_payload(band) for band in object_list(payload.get('bands'), 'bands')]
        return cls(name, Interval.from_payload(payload), antennas, validate_bands(bands))

    def payload(self):
        return {'scan': self.name, **self.clock.payload(), 'antennas': list(self.antennas),
                'bands': [band.payload() for band in self.bands]}

    def band_name(self, value):
        name = label(value, 'band')
        if all(band.name != name for band in self.bands):
            raise DomainError(f'band {name} is outside scan {self.name}')
        return name

    def antenna(self, value):
        name = label(value, 'antenna')
        if name not in self.antennas:
            raise DomainError(f'antenna {name} is outside scan {self.name}')
        return name

    def window(self, payload):
        interval = Interval.from_payload(payload)
        if not self.clock.contains_interval(interval):
            raise DomainError(f'interval must be inside scan {self.name}')
        return interval

    def tick(self, value):
        tick = integer(value, 'tick')
        if not self.clock.contains(tick):
            raise DomainError(f'tick {tick} is outside scan {self.name}')
        return tick
