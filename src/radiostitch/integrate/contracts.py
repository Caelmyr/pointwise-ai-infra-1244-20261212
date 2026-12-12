"""Published units carry exact fixed-point sums plus their sample witnesses."""
from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True)
class ComplexTotal:
    real_sum: int
    imag_sum: int
    weight: int
    count: int

    def mean(self):
        if not self.weight:
            return None
        return [str(Fraction(value, self.weight)) for value in (self.real_sum, self.imag_sum)]

    def payload(self):
        return {'real_sum': self.real_sum, 'imag_sum': self.imag_sum, 'weight': self.weight,
                'count': self.count, 'mean': self.mean()}


@dataclass(frozen=True)
class Witness:
    tick: int
    first: str
    second: str
    revision: int

    def payload(self):
        return {'tick': self.tick, 'first': self.first, 'second': self.second,
                'revision': self.revision}


@dataclass(frozen=True)
class Integration:
    band: str
    total: ComplexTotal
    baselines: tuple[tuple[str, str, ComplexTotal], ...]
    evidence: tuple[Witness, ...]
    masked: int
    ineligible: int

    @property
    def available(self):
        return self.total.weight > 0

    def payload(self, *, include_evidence=True):
        result = {'band': self.band, 'available': self.available, **self.total.payload(),
                  'baselines': [{'first': first, 'second': second, **value.payload()}
                                for first, second, value in self.baselines],
                  'masked': self.masked, 'ineligible': self.ineligible}
        if include_evidence:
            result['evidence'] = [item.payload() for item in self.evidence]
        return result
