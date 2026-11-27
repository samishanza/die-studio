"""Bit-exact Python reference for mac8. The cocotb testbench and pytest both use this."""

from __future__ import annotations

from dataclasses import dataclass

ACC_BITS = 20


def to_signed(value: int, bits: int) -> int:
    value &= (1 << bits) - 1
    return value - (1 << bits) if value >> (bits - 1) else value


@dataclass
class Mac8Model:
    acc: int = 0

    def step(self, a: int, b: int, en: bool = True, clear: bool = False, rst: bool = False) -> int:
        """Advance one clock edge and return the new accumulator value (signed)."""
        if not (-128 <= a <= 127 and -128 <= b <= 127):
            raise ValueError("a and b are signed 8-bit")
        if rst or clear:
            self.acc = 0
        elif en:
            self.acc = to_signed(self.acc + a * b, ACC_BITS)
        return self.acc
