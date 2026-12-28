"""The original Lab's 32-bit linear congruential generator, as an immutable value.

It is weak: nearby seeds give nearly the same first draw. It is kept because every published result
depends on it. See the audit, findings N-1 and N-2.
"""

from __future__ import annotations

from dataclasses import dataclass

_MODULUS = 1 << 32


@dataclass(frozen=True, slots=True)
class LegacyRng:
    """Generator position. ``draw`` returns a value in [0, 1) and the next position."""

    word: int

    @classmethod
    def from_seed(cls, seed: int) -> LegacyRng:
        return cls(seed % _MODULUS)

    def __post_init__(self) -> None:
        if type(self.word) is not int or not 0 <= self.word < _MODULUS:
            raise ValueError("The generator word must be an integer in [0, 2**32)")

    def draw(self) -> tuple[float, LegacyRng]:
        word = (self.word * 1664525 + 1013904223) % _MODULUS
        return word / 4294967296, LegacyRng(word)


class DrawStream:
    """A mutable cursor over ``LegacyRng``, for code that takes many draws in a row."""

    def __init__(self, seed: int) -> None:
        self.position = LegacyRng.from_seed(seed)

    def __call__(self) -> float:
        value, self.position = self.position.draw()
        return value
