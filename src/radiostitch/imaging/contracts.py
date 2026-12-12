"""Imaging accepts a single-generation set and returns a signed-off artifact ID."""
from dataclasses import dataclass
import re

from ..database import DomainError
from ..layout.contracts import label, unique_labels


@dataclass(frozen=True)
class Claim:
    ticket: str
    imager: str
    bands: tuple[str, ...]

    @classmethod
    def from_payload(cls, scan, payload):
        bands = unique_labels(payload.get('bands'), 'bands')
        for band in bands:
            scan.band_name(band)
        return cls(label(payload.get('ticket'), 'ticket'), label(payload.get('imager'), 'imager'), bands)


@dataclass(frozen=True)
class ImageSeal:
    imager: str
    artifact: str
    sha256: str

    @classmethod
    def from_payload(cls, payload):
        sha256 = payload.get('sha256')
        if not isinstance(sha256, str) or not re.fullmatch('[0-9a-f]{64}', sha256):
            raise DomainError('sha256 must be a lowercase hexadecimal image checksum')
        return cls(label(payload.get('imager'), 'imager'), label(payload.get('artifact'), 'artifact'), sha256)

    def payload(self):
        return {'imager': self.imager, 'artifact': self.artifact, 'sha256': self.sha256}
