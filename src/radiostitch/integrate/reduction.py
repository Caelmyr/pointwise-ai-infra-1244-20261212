"""Keep weight and both complex axes in the same contribution unit."""
from dataclasses import dataclass, field

from .contracts import ComplexTotal, Integration, Witness


@dataclass
class Accumulator:
    real_sum: int = 0
    imag_sum: int = 0
    weight: int = 0
    count: int = 0

    def add(self, sample):
        self.real_sum += sample.real * sample.weight
        self.imag_sum += sample.imag * sample.weight
        self.weight += sample.weight
        self.count += 1

    def freeze(self):
        return ComplexTotal(self.real_sum, self.imag_sum, self.weight, self.count)


@dataclass
class BandFold:
    band: str
    total: Accumulator = field(default_factory=Accumulator)
    baselines: dict = field(default_factory=dict)
    evidence: list = field(default_factory=list)
    masked: int = 0
    ineligible: int = 0

    def feed(self, samples, exclusions):
        for sample in samples:
            cell = sample.cell
            if not sample.effective:
                self.ineligible += 1
                continue
            if exclusions.matches(cell):
                self.masked += 1
                continue
            baseline = (cell.first, cell.second)
            if baseline not in self.baselines:
                self.baselines[baseline] = Accumulator()
            self.baselines[baseline].add(sample)
            self.total.add(sample)
            self.evidence.append(Witness(cell.tick, cell.first, cell.second, sample.revision))

    def finish(self):
        baselines = tuple((first, second, accumulator.freeze())
                          for (first, second), accumulator in sorted(self.baselines.items()))
        return Integration(self.band, self.total.freeze(), baselines, tuple(self.evidence),
                           self.masked, self.ineligible)


def witness_set(content):
    return {(row['tick'], row['first'], row['second'], row['revision']) for row in content['evidence']}


def evidence_delta(before, after):
    old = witness_set(before)
    new = witness_set(after)
    return {'removed': sorted(old - new), 'added': sorted(new - old)}
