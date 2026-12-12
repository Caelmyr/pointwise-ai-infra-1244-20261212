"""Fixed-point complex correlations on canonical cross-antenna baselines."""
from dataclasses import dataclass

from ..database import DomainError
from ..layout.contracts import integer


@dataclass(frozen=True, order=True)
class Cell:
    band: str
    tick: int
    first: str
    second: str

    def coordinates(self):
        return self.band, self.tick, self.first, self.second

    def payload(self):
        return {'band': self.band, 'tick': self.tick, 'first': self.first, 'second': self.second}

    @classmethod
    def orient(cls, scan, payload):
        band = scan.band_name(payload.get('band'))
        tick = scan.tick(payload.get('tick'))
        first = scan.antenna(payload.get('first'))
        second = scan.antenna(payload.get('second'))
        if first == second:
            raise DomainError('autocorrelation is outside the imaging feed')
        if first > second:
            return cls(band, tick, second, first), -1
        return cls(band, tick, first, second), 1


@dataclass(frozen=True)
class Sample:
    cell: Cell
    revision: int
    real: int
    imag: int
    weight: int
    valid: bool

    @classmethod
    def from_payload(cls, scan, payload):
        cell, sign = Cell.orient(scan, payload)
        valid = payload.get('valid', True)
        if type(valid) is not bool:
            raise DomainError('valid must be boolean')
        scale_limit = 10**18
        return cls(cell, integer(payload.get('revision'), 'revision'),
                   integer(payload.get('real'), 'real', minimum=-scale_limit, maximum=scale_limit),
                   sign * integer(payload.get('imag'), 'imag', minimum=-scale_limit, maximum=scale_limit),
                   integer(payload.get('weight'), 'weight', maximum=scale_limit), valid)

    @property
    def effective(self):
        return self.valid and self.weight > 0

    def payload(self):
        return {**self.cell.payload(), 'revision': self.revision, 'real': self.real,
                'imag': self.imag, 'weight': self.weight, 'valid': self.valid}
