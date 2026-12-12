"""A released product has an immutable identity and evidence payload."""
from dataclasses import dataclass


@dataclass(frozen=True)
class ProductKey:
    scan: str
    band: str
    generation: int

    def payload(self):
        return {'scan': self.scan, 'band': self.band, 'generation': self.generation}


@dataclass(frozen=True)
class Product:
    key: ProductKey
    content: dict

    @property
    def available(self):
        return self.content['available']

    def payload(self):
        return {**self.content, **self.key.payload()}

    def fingerprint(self):
        import hashlib
        import json

        content = json.dumps(self.payload(), ensure_ascii=False, sort_keys=True, separators=(',', ':'))
        return hashlib.sha256(content.encode('utf-8')).hexdigest()

    def synopsis(self):
        return {**self.key.payload(), 'weight': self.content['weight'],
                'count': self.content['count'], 'available': self.available,
                'sha256': self.fingerprint()}
