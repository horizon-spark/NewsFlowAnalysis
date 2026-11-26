from __future__ import annotations

import hashlib
import re

_TOKEN_RE = re.compile(r"[0-9a-zа-яё]+", re.IGNORECASE)
MASK64 = (1 << 64) - 1
SIGN64 = 1 << 63


def _tokens(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def simhash(text: str, shingle_size: int = 3) -> int:
    """64-битный SimHash по шинглам из слов: устойчив к перепечаткам и правкам пунктуации."""
    tokens = _tokens(text)
    if not tokens:
        return 0

    if len(tokens) < shingle_size:
        shingles = [" ".join(tokens)]
    else:
        shingles = [
            " ".join(tokens[index : index + shingle_size])
            for index in range(len(tokens) - shingle_size + 1)
        ]

    weights = [0] * 64
    for shingle in shingles:
        digest = hashlib.blake2b(shingle.encode("utf-8"), digest_size=8).digest()
        value = int.from_bytes(digest, "big")
        for bit in range(64):
            weights[bit] += 1 if value & (1 << bit) else -1

    fingerprint = 0
    for bit in range(64):
        if weights[bit] > 0:
            fingerprint |= 1 << bit
    return fingerprint


def hamming_distance(left: int, right: int) -> int:
    return ((left & MASK64) ^ (right & MASK64)).bit_count()


def to_signed_64(value: int) -> int:
    """PostgreSQL BIGINT знаковый, а SimHash — беззнаковый 64-битный."""
    value &= MASK64
    return value - (1 << 64) if value >= SIGN64 else value


def from_signed_64(value: int) -> int:
    return value & MASK64
