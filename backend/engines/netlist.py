"""Flat structural Verilog reader for the gate-level netlists OpenROAD writes (6_final.v).

Supports one module with scalar and vector ports and wires, cell instances with named connections, escaped
identifiers, bit selects, constants (1'b0 / 1'b1) and `assign a = b;`. That is everything OpenROAD emits for a flat
design; anything else raises instead of being silently skipped.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

_TOK = re.compile(r"\\\S+|\d+'[bBhHdD][0-9a-fA-FxXzZ_]+|[A-Za-z_][A-Za-z0-9_$]*|\d+|[()\[\]{};:,.=]")


@dataclass
class Instance:
    name: str
    cell: str
    pins: dict[str, str]  # pin -> net name ("" if unconnected)


@dataclass
class Netlist:
    module: str
    inputs: list[str]
    outputs: list[str]
    instances: dict[str, Instance]
    assigns: list[tuple[str, str]] = field(default_factory=list)  # (lhs, rhs)

    def nets(self) -> dict[str, list[tuple[str, str]]]:
        """net -> [(instance, pin)], with ports as ("", port)."""
        out: dict[str, list[tuple[str, str]]] = {}
        for p in self.inputs + self.outputs:
            out.setdefault(p, []).append(("", p))
        for inst in self.instances.values():
            for pin, net in inst.pins.items():
                if net:
                    out.setdefault(net, []).append((inst.name, pin))
        return out


def _name(tok: str) -> str:
    return tok.removeprefix("\\")


def parse(text: str) -> Netlist:
    text = re.sub(r"\(\*.*?\*\)", " ", text, flags=re.DOTALL)  # Yosys attributes (* ... *)
    text = re.sub(r"//[^\n]*|/\*.*?\*/", " ", text, flags=re.DOTALL)
    toks = _TOK.findall(text)
    i = 0

    def expect(t):
        nonlocal i
        if toks[i] != t:
            raise ValueError(f"netlist: expected {t!r}, got {toks[i]!r} near token {i}")
        i += 1

    def rng():
        nonlocal i
        if toks[i] != "[":
            return None
        hi, lo = int(toks[i + 1]), int(toks[i + 3])
        expect("[")
        i += 1
        expect(":")
        i += 1
        expect("]")
        return hi, lo

    vectors: dict[str, list[str]] = {}  # declared vector name -> its bits, most significant first

    def net_ref() -> str | list[str]:
        nonlocal i
        t = toks[i]
        i += 1
        if t == ")":
            i -= 1
            return ""
        if t == "{":  # concatenation: a list of bits, most significant first
            parts = []
            while toks[i] != "}":
                if toks[i] == ",":
                    i += 1
                    continue
                part = net_ref()
                parts += part if isinstance(part, list) else [part]
            i += 1
            return parts
        if re.match(r"\d+'", t):
            return "1'b1" if t.endswith("1") else "1'b0"
        n = _name(t)
        if i < len(toks) and toks[i] == "[" and not t.startswith("\\"):
            if toks[i + 2] == ":":  # part select [hi:lo]
                hi, lo = int(toks[i + 1]), int(toks[i + 3])
                i += 5
                step = -1 if hi >= lo else 1
                return [f"{n}[{b}]" for b in range(hi, lo + step, step)]
            n = f"{n}[{toks[i + 1]}]"
            i += 3
        elif n in vectors:  # a whole vector
            return list(vectors[n])
        return n

    expect("module")
    module = _name(toks[i])
    i += 1
    expect("(")
    while toks[i] != ")":
        i += 1
    i += 1
    expect(";")
    inputs, outputs, instances, assigns = [], [], {}, []
    while toks[i] != "endmodule":
        t = toks[i]
        if t in ("input", "output", "inout", "wire"):
            i += 1
            while toks[i] in ("signed", "wire", "reg"):
                i += 1
            r = rng()
            names = []
            while toks[i] != ";":
                if toks[i] != ",":
                    names.append(_name(toks[i]))
                i += 1
            i += 1
            bits = [f"{n}[{b}]" for n in names for b in range(r[0], r[1] - 1 if r[0] >= r[1] else r[1] + 1,
                                                                 -1 if r[0] >= r[1] else 1)] if r else names
            if r:
                for n in names:
                    vectors[n] = [b for b in bits if b.startswith(n + "[")]
            if t == "input":
                inputs += bits
            elif t == "output":
                outputs += bits
            elif t == "inout":
                raise ValueError("netlist: inout ports are not supported")
        elif t == "assign":
            i += 1
            lhs = net_ref()
            expect("=")
            rhs = net_ref()
            expect(";")
            if isinstance(lhs, list) or isinstance(rhs, list):
                lhs_l = lhs if isinstance(lhs, list) else [lhs]
                rhs_l = rhs if isinstance(rhs, list) else [rhs]
                assigns += list(zip(reversed(lhs_l), reversed(rhs_l)))  # pair bits from the least significant
            else:
                assigns.append((lhs, rhs))
        else:
            cell = _name(t)
            name = _name(toks[i + 1])
            i += 2
            expect("(")
            pins = {}
            while toks[i] != ")":
                if toks[i] == ",":
                    i += 1
                    continue
                expect(".")
                pin = toks[i]
                i += 1
                expect("(")
                ref = net_ref()
                if isinstance(ref, list):  # a bus pin: bit k of the pin takes the k-th bit from the right
                    for k, bit in enumerate(reversed(ref)):
                        pins[f"{pin}[{k}]"] = bit
                else:
                    pins[pin] = ref
                expect(")")
            i += 1
            expect(";")
            instances[name] = Instance(name, cell, pins)
    return Netlist(module, inputs, outputs, instances, assigns)


def load(path: str | Path) -> Netlist:
    path = Path(path)
    if path.suffix == ".gz":
        import gzip
        return parse(gzip.decompress(path.read_bytes()).decode())
    return parse(path.read_text())
