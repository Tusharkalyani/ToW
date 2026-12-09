"""Handwritten mathematical equation parser, recursive layout tree, and ink-matched renderer."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from app.config import FONTS_DIR
from app.models.schemas import HumanizeSettings
from app.services.human_font_engine import apply_human_edge_roughness_and_pooling
from app.services.humanizer import (
    apply_thickness_adjustment,
    blit_alpha_layer,
    draw_handwritten_stroke_mask,
    humanize_glyph_with_anchor,
)
from app.services.style_extractor import GlyphTemplate

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# AST & Tokenizer / Safe Recursive-Descent LaTeX Parser
# ---------------------------------------------------------------------------


@dataclass
class MathBox:
    """Rasterized float32 equation bitmap anchored to a mathematical baseline."""

    alpha: np.ndarray               # float32 [H, W] in [0, 1]
    pooling_mask: np.ndarray        # float32 [H, W] in [0, 1]
    width_px: int
    height_px: int
    baseline_y: int
    fallback_used: bool = False


class MathNode:
    """Base node in the equation layout AST."""


@dataclass
class MathSeq(MathNode):
    items: list[MathNode] = field(default_factory=list)


@dataclass
class MathToken(MathNode):
    text: str
    kind: str = "ident"  # ident, digit, op, func, punct, space


@dataclass
class MathSymbol(MathNode):
    cmd: str
    unicode_ch: str


@dataclass
class MathFrac(MathNode):
    num: MathNode
    den: MathNode


@dataclass
class MathSqrt(MathNode):
    body: MathNode
    index: Optional[MathNode] = None


@dataclass
class MathScript(MathNode):
    base: MathNode
    sup: Optional[MathNode] = None
    sub: Optional[MathNode] = None


@dataclass
class MathBigOp(MathNode):
    op: str
    lower: Optional[MathNode] = None
    upper: Optional[MathNode] = None


@dataclass
class MathDelim(MathNode):
    left: str
    right: str
    body: MathNode


@dataclass
class MathMatrix(MathNode):
    env: str
    rows: list[list[MathNode]] = field(default_factory=list)


@dataclass
class MathAccent(MathNode):
    kind: str
    body: MathNode


@dataclass
class MathText(MathNode):
    text: str


_GREEK_AND_SYMBOL_MAP: dict[str, str] = {
    # Lowercase Greek
    "alpha": "α",
    "beta": "β",
    "gamma": "γ",
    "delta": "δ",
    "epsilon": "ε",
    "varepsilon": "ε",
    "zeta": "ζ",
    "eta": "η",
    "theta": "θ",
    "vartheta": "θ",
    "iota": "ι",
    "kappa": "κ",
    "lambda": "λ",
    "mu": "μ",
    "nu": "ν",
    "xi": "ξ",
    "pi": "π",
    "varpi": "π",
    "rho": "ρ",
    "varrho": "ρ",
    "sigma": "σ",
    "varsigma": "ς",
    "tau": "τ",
    "upsilon": "υ",
    "phi": "φ",
    "varphi": "φ",
    "chi": "χ",
    "psi": "ψ",
    "omega": "ω",
    # Uppercase Greek
    "Gamma": "Γ",
    "Delta": "Δ",
    "Theta": "Θ",
    "Lambda": "Λ",
    "Xi": "Ξ",
    "Pi": "Π",
    "Sigma": "Σ",
    "Upsilon": "Υ",
    "Phi": "Φ",
    "Psi": "Ψ",
    "Omega": "Ω",
    # Relations, arrows & calculus symbols
    "infty": "∞",
    "le": "≤",
    "leq": "≤",
    "leqslant": "≤",
    "ge": "≥",
    "geq": "≥",
    "geqslant": "≥",
    "neq": "≠",
    "ne": "≠",
    "approx": "≈",
    "equiv": "≡",
    "sim": "~",
    "simeq": "≃",
    "cong": "≅",
    "propto": "∝",
    "to": "→",
    "rightarrow": "→",
    "gets": "←",
    "leftarrow": "←",
    "leftrightarrow": "↔",
    "Rightarrow": "⇒",
    "Leftarrow": "⇐",
    "Leftrightarrow": "⇔",
    "implies": "⇒",
    "iff": "⇔",
    "mapsto": "↦",
    "pm": "±",
    "mp": "∓",
    "times": "×",
    "cdot": "·",
    "ast": "*",
    "div": "÷",
    "partial": "∂",
    "nabla": "∇",
    "in": "∈",
    "notin": "∉",
    "ni": "∋",
    "subset": "⊂",
    "subseteq": "⊆",
    "supset": "⊃",
    "supseteq": "⊇",
    "cup": "∪",
    "cap": "∩",
    "emptyset": "∅",
    "varnothing": "∅",
    "forall": "∀",
    "exists": "∃",
    "neg": "¬",
    "land": "∧",
    "lor": "∨",
    "therefore": "∴",
    "because": "∵",
    "angle": "∠",
    "perp": "⊥",
    "parallel": "∥",
    "degree": "°",
    "circ": "°",
    "prime": "'",
    "ell": "ℓ",
    "hbar": "ℏ",
    "Re": "Re",
    "Im": "Im",
    "dots": "…",
    "ldots": "…",
    "cdots": "⋯",
    "vdots": "⋮",
    "ddots": "⋱",
    "langle": "⟨",
    "rangle": "⟩",
    "lvert": "|",
    "rvert": "|",
    "lVert": "‖",
    "rVert": "‖",
    "{": "{",
    "}": "}",
    "%": "%",
    "&": "&",
    "_": "_",
    "#": "#",
    "$": "$",
}

_BIG_OPS = {"sum", "prod", "int", "iint", "iiint", "oint", "lim", "bigcup", "bigcap"}
_FUNC_NAMES = {
    "sin",
    "cos",
    "tan",
    "cot",
    "sec",
    "csc",
    "arcsin",
    "arccos",
    "arctan",
    "sinh",
    "cosh",
    "tanh",
    "log",
    "ln",
    "lg",
    "exp",
    "max",
    "min",
    "sup",
    "inf",
    "det",
    "arg",
    "deg",
    "dim",
    "gcd",
    "ker",
    "Pr",
    "mod",
}
_ACCENT_CMDS = {"vec", "hat", "widehat", "bar", "overline", "tilde", "widetilde", "dot", "ddot"}
_TEXT_CMDS = {"text", "textrm", "mathrm", "mathbf", "mathit", "mathsf", "mathcal", "operatorname"}
_SPACE_CMDS = {",": 0.16, ":": 0.22, ";": 0.26, " ": 0.28, "quad": 0.85, "qquad": 1.5, "!": 0.0}
_BINARY_OP_CHARS = set("+-=<>*/")


@dataclass
class _Tok:
    kind: str  # cmd, lbrace, rbrace, lbrack, rbrack, sup, sub, amp, newline, space, char
    val: str


def _tokenize_latex(src: str) -> list[_Tok]:
    tokens: list[_Tok] = []
    n = len(src)
    i = 0
    while i < n:
        ch = src[i]
        if ch in " \t\r\n":
            while i < n and src[i] in " \t\r\n":
                i += 1
            tokens.append(_Tok("space", " "))
            continue
        if ch == "\\":
            if i + 1 < n and src[i + 1] == "\\":
                tokens.append(_Tok("newline", "\\\\"))
                i += 2
                continue
            if i + 1 < n and not src[i + 1].isalpha():
                tokens.append(_Tok("cmd", src[i + 1]))
                i += 2
                continue
            j = i + 1
            while j < n and src[j].isalpha():
                j += 1
            cmd = src[i + 1 : j]
            tokens.append(_Tok("cmd", cmd))
            i = j
            continue
        if ch == "{":
            tokens.append(_Tok("lbrace", "{"))
            i += 1
            continue
        if ch == "}":
            tokens.append(_Tok("rbrace", "}"))
            i += 1
            continue
        if ch == "[":
            tokens.append(_Tok("lbrack", "["))
            i += 1
            continue
        if ch == "]":
            tokens.append(_Tok("rbrack", "]"))
            i += 1
            continue
        if ch == "^":
            tokens.append(_Tok("sup", "^"))
            i += 1
            continue
        if ch == "_":
            tokens.append(_Tok("sub", "_"))
            i += 1
            continue
        if ch == "&":
            tokens.append(_Tok("amp", "&"))
            i += 1
            continue
        # ASCII multi-char shorthands supported per spec: <=, >=, !=, ->, <-, +-
        two = src[i : i + 2]
        if two == "<=":
            tokens.append(_Tok("cmd", "le"))
            i += 2
            continue
        if two == ">=":
            tokens.append(_Tok("cmd", "ge"))
            i += 2
            continue
        if two == "!=":
            tokens.append(_Tok("cmd", "neq"))
            i += 2
            continue
        if two == "->":
            tokens.append(_Tok("cmd", "to"))
            i += 2
            continue
        if two == "<-":
            tokens.append(_Tok("cmd", "leftarrow"))
            i += 2
            continue
        if two == "+-":
            tokens.append(_Tok("cmd", "pm"))
            i += 2
            continue
        tokens.append(_Tok("char", ch))
        i += 1
    return tokens


class _LatexParser:
    def __init__(self, tokens: list[_Tok]) -> None:
        self.toks = tokens
        self.pos = 0
        self.n = len(tokens)

    def _peek(self, offset: int = 0) -> Optional[_Tok]:
        idx = self.pos + offset
        return self.toks[idx] if 0 <= idx < self.n else None

    def _next(self) -> Optional[_Tok]:
        tok = self._peek()
        if tok is not None:
            self.pos += 1
        return tok

    def _skip_spaces(self) -> None:
        while (t := self._peek()) is not None and t.kind == "space":
            self.pos += 1

    def _read_braced_raw(self) -> str:
        self._skip_spaces()
        t = self._peek()
        if t is None:
            return ""
        if t.kind != "lbrace":
            self._next()
            return t.val
        self._next()
        parts: list[str] = []
        depth = 1
        while (cur := self._next()) is not None:
            if cur.kind == "lbrace":
                depth += 1
                parts.append("{")
            elif cur.kind == "rbrace":
                depth -= 1
                if depth <= 0:
                    break
                parts.append("}")
            elif cur.kind == "cmd":
                parts.append("\\" + cur.val)
            else:
                parts.append(cur.val)
        return "".join(parts)

    def _read_delim_char(self) -> str:
        self._skip_spaces()
        t = self._next()
        if t is None:
            return ""
        if t.kind == "cmd":
            return _GREEK_AND_SYMBOL_MAP.get(t.val, t.val)
        return "" if t.val == "." else t.val

    def parse(self) -> MathSeq:
        return self._parse_seq(stop_kinds=set(), depth=0)

    def _parse_seq(
        self,
        stop_kinds: set[str],
        stop_cmds: set[str] | None = None,
        depth: int = 0,
    ) -> MathSeq:
        if depth > 24:
            return MathSeq([])
        items: list[MathNode] = []
        while (t := self._peek()) is not None:
            if t.kind in stop_kinds:
                break
            if t.kind == "cmd" and stop_cmds and t.val in stop_cmds:
                break
            node = self._parse_atom_with_scripts(depth=depth)
            if node is not None:
                items.append(node)
        return MathSeq(items)

    def _parse_arg(self, depth: int = 0) -> MathNode:
        self._skip_spaces()
        t = self._peek()
        if t is None or depth > 24:
            return MathSeq([])
        if t.kind == "lbrace":
            self._next()
            inner = self._parse_seq({"rbrace"}, depth=depth + 1)
            if self._peek() and self._peek().kind == "rbrace":  # type: ignore[union-attr]
                self._next()
            return inner
        return self._parse_single_atom(depth=depth + 1) or MathSeq([])

    def _parse_bracket_arg(self, depth: int = 0) -> Optional[MathNode]:
        self._skip_spaces()
        t = self._peek()
        if t is None or t.kind != "lbrack":
            return None
        self._next()
        inner = self._parse_seq({"rbrack"}, depth=depth + 1)
        if self._peek() and self._peek().kind == "rbrack":  # type: ignore[union-attr]
            self._next()
        return inner

    def _parse_atom_with_scripts(self, depth: int = 0) -> Optional[MathNode]:
        base = self._parse_single_atom(depth=depth)
        if base is None:
            return None

        sup: Optional[MathNode] = None
        sub: Optional[MathNode] = None
        while True:
            self._skip_spaces()
            t = self._peek()
            if t is None:
                break
            if t.kind == "sup" and sup is None:
                self._next()
                sup = self._parse_arg(depth=depth + 1)
            elif t.kind == "sub" and sub is None:
                self._next()
                sub = self._parse_arg(depth=depth + 1)
            elif t.kind == "sup":
                self._next()
                extra = self._parse_arg(depth=depth + 1)
                sup = MathSeq([sup, extra]) if sup else extra
            elif t.kind == "sub":
                self._next()
                extra = self._parse_arg(depth=depth + 1)
                sub = MathSeq([sub, extra]) if sub else extra
            else:
                break

        if isinstance(base, MathBigOp):
            if sub is not None:
                base.lower = sub
            if sup is not None:
                base.upper = sup
            return base
        if sup is not None or sub is not None:
            return MathScript(base=base, sup=sup, sub=sub)
        return base

    def _parse_single_atom(self, depth: int = 0) -> Optional[MathNode]:
        t = self._peek()
        if t is None or depth > 24:
            return None

        if t.kind == "space":
            self._next()
            return MathToken(" ", kind="space")

        if t.kind == "lbrace":
            self._next()
            seq = self._parse_seq({"rbrace"}, depth=depth + 1)
            if self._peek() and self._peek().kind == "rbrace":  # type: ignore[union-attr]
                self._next()
            return seq

        if t.kind in {"rbrace", "amp", "newline"}:
            # Stray unmatched token outside expected context: consume cleanly
            self._next()
            return None

        if t.kind in {"lbrack", "rbrack"}:
            self._next()
            return MathToken(t.val, kind="punct")

        if t.kind in {"sup", "sub"}:
            # Bare script with missing base
            self._next()
            arg = self._parse_arg(depth=depth + 1)
            return MathScript(
                base=MathToken("", kind="ident"),
                sup=arg if t.kind == "sup" else None,
                sub=arg if t.kind == "sub" else None,
            )

        if t.kind == "char":
            self._next()
            ch = t.val
            if ch.isdigit():
                # Merge consecutive digits cleanly
                digits = [ch]
                while (nt := self._peek()) is not None and nt.kind == "char" and nt.val.isdigit():
                    digits.append(nt.val)
                    self._next()
                return MathToken("".join(digits), kind="digit")
            if ch in _BINARY_OP_CHARS:
                return MathToken(ch, kind="op")
            if ch in ".,;:!?()|'\"":
                return MathToken(ch, kind="punct")
            return MathToken(ch, kind="ident")

        if t.kind == "cmd":
            self._next()
            cmd = t.val

            if cmd in {"frac", "dfrac", "tfrac"}:
                num = self._parse_arg(depth=depth + 1)
                den = self._parse_arg(depth=depth + 1)
                return MathFrac(num=num, den=den)

            if cmd == "sqrt":
                idx_node = self._parse_bracket_arg(depth=depth + 1)
                body = self._parse_arg(depth=depth + 1)
                return MathSqrt(body=body, index=idx_node)

            if cmd in _BIG_OPS:
                return MathBigOp(op=cmd)

            if cmd == "left":
                ldelim = self._read_delim_char()
                body = self._parse_seq(set(), stop_cmds={"right"}, depth=depth + 1)
                rdelim = ""
                if self._peek() and self._peek().kind == "cmd" and self._peek().val == "right":  # type: ignore[union-attr]
                    self._next()
                    rdelim = self._read_delim_char()
                return MathDelim(left=ldelim, right=rdelim, body=body)

            if cmd == "right":
                # Unmatched \right: skip delimiter cleanly
                self._read_delim_char()
                return None

            if cmd == "begin":
                env = self._read_braced_raw().strip() or "matrix"
                rows: list[list[MathNode]] = []
                cur_row: list[MathNode] = []
                while (cur := self._peek()) is not None:
                    if cur.kind == "cmd" and cur.val == "end":
                        self._next()
                        self._read_braced_raw()
                        break
                    cell = self._parse_seq({"amp", "newline"}, stop_cmds={"end"}, depth=depth + 1)
                    cur_row.append(cell)
                    nxt = self._peek()
                    if nxt and nxt.kind == "amp":
                        self._next()
                        continue
                    if nxt and nxt.kind == "newline":
                        self._next()
                        rows.append(cur_row)
                        cur_row = []
                        continue
                    if nxt and nxt.kind == "cmd" and nxt.val == "end":
                        continue
                    break
                if cur_row:
                    rows.append(cur_row)
                return MathMatrix(env=env, rows=rows)

            if cmd == "end":
                self._read_braced_raw()
                return None

            if cmd in _ACCENT_CMDS:
                body = self._parse_arg(depth=depth + 1)
                return MathAccent(kind=cmd, body=body)

            if cmd in _TEXT_CMDS:
                raw_txt = self._read_braced_raw()
                return MathText(raw_txt)

            if cmd in _FUNC_NAMES:
                return MathToken(cmd, kind="func")

            if cmd in _SPACE_CMDS:
                return MathToken(cmd, kind="space")

            if cmd in _GREEK_AND_SYMBOL_MAP:
                return MathSymbol(cmd=cmd, unicode_ch=_GREEK_AND_SYMBOL_MAP[cmd])

            # Unknown LaTeX command fallback: render readable identifier
            return MathToken(cmd, kind="func")

        return None


def parse_latex_ast(latex: str) -> MathSeq:
    """Safely tokenize and parse a LaTeX math string into a MathSeq AST."""
    toks = _tokenize_latex(latex.strip())
    return _LatexParser(toks).parse()


# ---------------------------------------------------------------------------
# Procedural Hand-Drawn Math Symbol & Structural Stroke Generators
# ---------------------------------------------------------------------------

# Stroke definitions in normalized [0, 1] x [0, 1] space (0=top, 1=bottom).
# Optional tuple key "base_offset" specifies baseline offset relative to xh.
_SYMBOL_STROKES: dict[str, dict[str, Any]] = {
    "α": {
        "w": 0.85,
        "h": 0.95,
        "base": 0.04,
        "paths": [
            [(0.90, 0.20), (0.64, 0.62), (0.40, 0.88), (0.18, 0.84), (0.10, 0.54), (0.20, 0.24), (0.44, 0.16), (0.68, 0.42), (0.82, 0.82), (0.94, 0.88)],
        ],
    },
    "β": {
        "w": 0.72,
        "h": 1.48,
        "base": 0.34,
        "paths": [
            [(0.16, 0.98), (0.22, 0.56), (0.30, 0.18), (0.46, 0.06), (0.72, 0.08), (0.82, 0.22), (0.66, 0.38), (0.38, 0.44), (0.70, 0.48), (0.84, 0.64), (0.72, 0.82), (0.40, 0.84), (0.24, 0.72)],
        ],
    },
    "γ": {
        "w": 0.76,
        "h": 1.32,
        "base": 0.36,
        "paths": [
            [(0.10, 0.22), (0.28, 0.16), (0.46, 0.50), (0.52, 0.82), (0.44, 0.96), (0.36, 0.84), (0.48, 0.52), (0.88, 0.12)],
        ],
    },
    "δ": {
        "w": 0.72,
        "h": 1.42,
        "base": 0.04,
        "paths": [
            [(0.74, 0.12), (0.48, 0.06), (0.32, 0.18), (0.56, 0.44), (0.82, 0.64), (0.78, 0.88), (0.46, 0.96), (0.18, 0.84), (0.18, 0.56), (0.42, 0.42), (0.66, 0.46)],
        ],
    },
    "ε": {
        "w": 0.66,
        "h": 0.95,
        "base": 0.04,
        "paths": [
            [(0.82, 0.20), (0.48, 0.10), (0.20, 0.24), (0.22, 0.46), (0.62, 0.50), (0.20, 0.54), (0.16, 0.80), (0.46, 0.92), (0.84, 0.82)],
        ],
    },
    "θ": {
        "w": 0.68,
        "h": 1.38,
        "base": 0.04,
        "paths": [
            [(0.58, 0.08), (0.30, 0.16), (0.16, 0.48), (0.20, 0.84), (0.46, 0.94), (0.74, 0.82), (0.86, 0.46), (0.78, 0.14), (0.56, 0.08)],
            [(0.20, 0.50), (0.82, 0.48)],
        ],
    },
    "λ": {
        "w": 0.80,
        "h": 1.42,
        "base": 0.03,
        "paths": [
            [(0.18, 0.12), (0.36, 0.10), (0.54, 0.48), (0.76, 0.88), (0.88, 0.90)],
            [(0.52, 0.46), (0.14, 0.92)],
        ],
    },
    "μ": {
        "w": 0.82,
        "h": 1.32,
        "base": 0.34,
        "paths": [
            [(0.14, 0.94), (0.26, 0.44), (0.32, 0.14), (0.26, 0.60), (0.42, 0.72), (0.64, 0.54), (0.72, 0.16), (0.68, 0.62), (0.86, 0.72)],
        ],
    },
    "π": {
        "w": 0.88,
        "h": 0.96,
        "base": 0.03,
        "paths": [
            [(0.08, 0.28), (0.46, 0.22), (0.90, 0.22)],
            [(0.34, 0.26), (0.28, 0.64), (0.22, 0.90)],
            [(0.66, 0.24), (0.64, 0.68), (0.74, 0.90), (0.88, 0.82)],
        ],
    },
    "ρ": {
        "w": 0.70,
        "h": 1.32,
        "base": 0.36,
        "paths": [
            [(0.22, 0.94), (0.24, 0.52), (0.32, 0.18), (0.58, 0.10), (0.82, 0.22), (0.80, 0.48), (0.54, 0.60), (0.26, 0.54)],
        ],
    },
    "σ": {
        "w": 0.86,
        "h": 0.96,
        "base": 0.04,
        "paths": [
            [(0.90, 0.20), (0.50, 0.22), (0.22, 0.34), (0.14, 0.66), (0.32, 0.88), (0.60, 0.84), (0.72, 0.54), (0.60, 0.26), (0.42, 0.22)],
        ],
    },
    "τ": {
        "w": 0.76,
        "h": 0.95,
        "base": 0.03,
        "paths": [
            [(0.10, 0.26), (0.48, 0.20), (0.88, 0.22)],
            [(0.50, 0.22), (0.44, 0.64), (0.54, 0.88), (0.76, 0.82)],
        ],
    },
    "φ": {
        "w": 0.84,
        "h": 1.36,
        "base": 0.34,
        "paths": [
            [(0.44, 0.18), (0.18, 0.32), (0.14, 0.58), (0.38, 0.70), (0.74, 0.62), (0.86, 0.36), (0.66, 0.18), (0.44, 0.18)],
            [(0.58, 0.06), (0.48, 0.50), (0.40, 0.94)],
        ],
    },
    "ω": {
        "w": 0.96,
        "h": 0.94,
        "base": 0.04,
        "paths": [
            [(0.22, 0.20), (0.10, 0.58), (0.20, 0.86), (0.42, 0.82), (0.50, 0.44), (0.56, 0.82), (0.78, 0.86), (0.90, 0.54), (0.78, 0.20)],
        ],
    },
    "Δ": {
        "w": 0.96,
        "h": 1.38,
        "base": 0.03,
        "paths": [
            [(0.50, 0.08), (0.12, 0.90), (0.88, 0.90), (0.50, 0.08)],
        ],
    },
    "Σ": {
        "w": 0.88,
        "h": 1.42,
        "base": 0.04,
        "paths": [
            [(0.86, 0.14), (0.14, 0.14), (0.54, 0.52), (0.14, 0.90), (0.88, 0.90)],
        ],
    },
    "Ω": {
        "w": 0.94,
        "h": 1.38,
        "base": 0.03,
        "paths": [
            [(0.12, 0.88), (0.36, 0.88), (0.22, 0.56), (0.24, 0.22), (0.50, 0.08), (0.76, 0.22), (0.78, 0.56), (0.64, 0.88), (0.88, 0.88)],
        ],
    },
    "∞": {
        "w": 1.15,
        "h": 0.82,
        "base": -0.10,
        "paths": [
            [
                (0.50, 0.50),
                (0.34, 0.18),
                (0.14, 0.22),
                (0.10, 0.50),
                (0.16, 0.78),
                (0.36, 0.82),
                (0.50, 0.50),
                (0.66, 0.18),
                (0.86, 0.22),
                (0.90, 0.50),
                (0.84, 0.78),
                (0.64, 0.82),
                (0.50, 0.50),
            ],
        ],
    },
    "≤": {
        "w": 0.82,
        "h": 1.10,
        "base": 0.05,
        "paths": [
            [(0.84, 0.14), (0.16, 0.42), (0.84, 0.70)],
            [(0.16, 0.88), (0.84, 0.88)],
        ],
    },
    "≥": {
        "w": 0.82,
        "h": 1.10,
        "base": 0.05,
        "paths": [
            [(0.16, 0.14), (0.84, 0.42), (0.16, 0.70)],
            [(0.16, 0.88), (0.84, 0.88)],
        ],
    },
    "≠": {
        "w": 0.86,
        "h": 1.06,
        "base": 0.02,
        "paths": [
            [(0.12, 0.36), (0.88, 0.36)],
            [(0.12, 0.64), (0.88, 0.64)],
            [(0.72, 0.10), (0.28, 0.90)],
        ],
    },
    "→": {
        "w": 1.10,
        "h": 0.80,
        "base": -0.14,
        "paths": [
            [(0.08, 0.50), (0.90, 0.50)],
            [(0.66, 0.20), (0.92, 0.50), (0.66, 0.80)],
        ],
    },
    "←": {
        "w": 1.10,
        "h": 0.80,
        "base": -0.14,
        "paths": [
            [(0.92, 0.50), (0.10, 0.50)],
            [(0.34, 0.20), (0.08, 0.50), (0.34, 0.80)],
        ],
    },
    "⇒": {
        "w": 1.14,
        "h": 0.86,
        "base": -0.10,
        "paths": [
            [(0.08, 0.36), (0.78, 0.36)],
            [(0.08, 0.64), (0.78, 0.64)],
            [(0.62, 0.14), (0.92, 0.50), (0.62, 0.86)],
        ],
    },
    "±": {
        "w": 0.84,
        "h": 1.10,
        "base": 0.04,
        "paths": [
            [(0.14, 0.42), (0.86, 0.42)],
            [(0.50, 0.12), (0.50, 0.72)],
            [(0.14, 0.88), (0.86, 0.88)],
        ],
    },
    "×": {
        "w": 0.78,
        "h": 0.84,
        "base": -0.10,
        "paths": [
            [(0.16, 0.16), (0.84, 0.84)],
            [(0.84, 0.16), (0.16, 0.84)],
        ],
    },
    "·": {
        "w": 0.36,
        "h": 0.72,
        "base": -0.32,
        "paths": [
            [(0.42, 0.46), (0.58, 0.46), (0.52, 0.54), (0.42, 0.46)],
        ],
    },
    "≈": {
        "w": 0.90,
        "h": 0.84,
        "base": -0.12,
        "paths": [
            [(0.10, 0.34), (0.34, 0.18), (0.66, 0.42), (0.90, 0.26)],
            [(0.10, 0.68), (0.34, 0.52), (0.66, 0.76), (0.90, 0.60)],
        ],
    },
    "∂": {
        "w": 0.72,
        "h": 1.36,
        "base": 0.04,
        "paths": [
            [(0.24, 0.22), (0.48, 0.08), (0.76, 0.22), (0.80, 0.58), (0.62, 0.88), (0.32, 0.90), (0.16, 0.72), (0.24, 0.48), (0.52, 0.42), (0.76, 0.54)],
        ],
    },
    "∇": {
        "w": 0.92,
        "h": 1.34,
        "base": 0.04,
        "paths": [
            [(0.12, 0.12), (0.88, 0.12), (0.50, 0.90), (0.12, 0.12)],
        ],
    },
    "∈": {
        "w": 0.76,
        "h": 1.04,
        "base": 0.04,
        "paths": [
            [(0.82, 0.14), (0.36, 0.16), (0.16, 0.50), (0.36, 0.84), (0.82, 0.86)],
            [(0.18, 0.50), (0.76, 0.50)],
        ],
    },
    "ℏ": {
        "w": 0.76,
        "h": 1.48,
        "base": 0.03,
        "paths": [
            [(0.22, 0.08), (0.20, 0.54), (0.18, 0.92)],
            [(0.08, 0.30), (0.48, 0.24)],
            [(0.20, 0.56), (0.44, 0.44), (0.68, 0.48), (0.74, 0.76), (0.84, 0.90)],
        ],
    },
}


@lru_cache(maxsize=8)
def _find_unicode_math_font() -> Optional[Path]:
    """Locate the best bundled or system TTF font supporting Greek/math Unicode symbols."""
    candidates = [
        FONTS_DIR / "Kalam-Regular.ttf",
        FONTS_DIR / "PatrickHand-Regular.ttf",
        FONTS_DIR / "Caveat-Regular.ttf",
        Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"),
        Path("/System/Library/Fonts/Apple Symbols.ttf"),
        Path("/System/Library/Fonts/Helvetica.ttc"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]
    for p in candidates:
        if p.exists():
            try:
                ImageFont.truetype(str(p), size=48)
                return p
            except Exception:
                continue
    return None


@lru_cache(maxsize=512)
def _rasterize_unicode_symbol_ttf(ch: str) -> Optional[GlyphTemplate]:
    """Rasterize a Unicode symbol from the best available TTF font as fallback."""
    # Prefer bundled handwriting fonts first when they contain the glyph, else Arial Unicode / DejaVu
    try:
        from fontTools.ttLib import TTFont  # lightweight check cached via lru_cache
    except Exception:
        TTFont = None  # type: ignore[assignment]

    font_candidates = [
        FONTS_DIR / "Kalam-Regular.ttf",
        FONTS_DIR / "PatrickHand-Regular.ttf",
        FONTS_DIR / "Caveat-Regular.ttf",
        Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"),
        Path("/System/Library/Fonts/Apple Symbols.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]
    chosen_font: Optional[Path] = None
    for p in font_candidates:
        if not p.exists():
            continue
        if TTFont is not None and p.suffix.lower() == ".ttf":
            try:
                cmap = TTFont(p, fontNumber=0).getBestCmap() or {}
                if ord(ch) in cmap:
                    chosen_font = p
                    break
            except Exception:
                pass
        elif chosen_font is None:
            chosen_font = p
    if chosen_font is None:
        chosen_font = _find_unicode_math_font()
    if chosen_font is None:
        return None

    try:
        font = ImageFont.truetype(str(chosen_font), size=140)
    except Exception:
        return None

    ref_canvas = Image.new("L", (240, 240), 0)
    baseline_y = 180.0
    ImageDraw.Draw(ref_canvas).text((40, int(baseline_y)), "x", fill=255, font=font, anchor="ls")
    ref_ys = np.where(np.array(ref_canvas) > 25)[0]
    xh = max(24.0, float(ref_ys.max() - ref_ys.min() + 1)) if len(ref_ys) else 62.0

    canvas = Image.new("L", (300, 300), 0)
    draw = ImageDraw.Draw(canvas)
    try:
        draw.text((55, int(baseline_y)), ch, fill=255, font=font, anchor="ls")
    except Exception:
        draw.text((55, 45), ch, fill=255, font=font)

    arr = np.array(canvas, dtype=np.float32) / 255.0
    ys, xs = np.where(arr > 0.04)
    if len(ys) == 0:
        return None
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    alpha = arr[y0:y1, x0:x1].astype(np.float32)
    return GlyphTemplate(
        char=ch,
        alpha=alpha,
        intensity=np.clip(alpha * 0.92, 0.0, 1.0).astype(np.float32),
        baseline_offset=(y1 - baseline_y) / xh,
        height_ratio=(y1 - y0) / xh,
        width_ratio=(x1 - x0) / xh,
        source="synthesized",
    )


def _draw_smooth_strokes_mask(
    width: int,
    height: int,
    paths: list[list[tuple[float, float]]],
    thickness: float,
    seed: int,
    wobble: float = 0.75,
) -> np.ndarray:
    """Draw normalized multi-stroke symbol/operator with smooth hand jitter and full pen ink density."""
    mask = np.zeros((max(4, height), max(4, width)), dtype=np.float32)
    rng = np.random.default_rng(seed)
    t_px = max(1.8, thickness)

    for _p_idx, pts in enumerate(paths):
        if len(pts) < 2:
            continue
        dense: list[tuple[float, float]] = []
        for idx in range(len(pts) - 1):
            x0, y0 = pts[idx]
            x1, y1 = pts[idx + 1]
            dist = math.hypot(x1 - x0, y1 - y0)
            steps = max(5, int(dist / 3.0))
            for s in range(steps + (1 if idx == len(pts) - 2 else 0)):
                u = s / steps
                px = x0 + (x1 - x0) * u + float(rng.normal(0.0, wobble * 0.22))
                py = y0 + (y1 - y0) * u + float(rng.normal(0.0, wobble * 0.22))
                dense.append((px, py))

        arr = np.array(dense, dtype=np.float32)
        pts_i = np.round(arr).astype(np.int32).reshape(-1, 1, 2)
        thick_i = max(2, int(round(t_px)))
        cv2.polylines(mask, [pts_i], isClosed=False, color=1.0, thickness=thick_i, lineType=cv2.LINE_AA)
        if t_px - int(t_px) > 0.25 and len(pts_i) > 2:
            cv2.polylines(mask, [pts_i], isClosed=False, color=0.58, thickness=thick_i + 1, lineType=cv2.LINE_AA)

    return np.clip(mask, 0.0, 1.0).astype(np.float32)


def _render_procedural_symbol(
    ch: str,
    target_xh: float,
    nib_px: float,
    seed: int,
) -> Optional[tuple[np.ndarray, float]]:
    """Render a core Greek/math symbol using procedural hand strokes; returns (alpha, baseline_offset_ratio)."""
    spec = _SYMBOL_STROKES.get(ch)
    if spec is None:
        return None
    sym_scale = 1.18
    w = max(10, int(round(spec["w"] * target_xh * sym_scale)) + 6)
    h = max(10, int(round(spec["h"] * target_xh * sym_scale)) + 6)
    pad = 3
    paths_px = [
        [(pad + px * (w - pad * 2), pad + py * (h - pad * 2)) for (px, py) in stroke]
        for stroke in spec["paths"]
    ]
    alpha = _draw_smooth_strokes_mask(w, h, paths_px, thickness=nib_px * 0.94, seed=seed, wobble=max(0.3, target_xh * 0.015))
    ys, xs = np.where(alpha > 0.03)
    if len(ys) == 0:
        return None
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    crop = alpha[y0:y1, x0:x1]
    return crop, float(spec["base"]) * sym_scale


# ---------------------------------------------------------------------------
# Recursive Math Layout Renderer
# ---------------------------------------------------------------------------


def _empty_box(width: int = 8, height: int = 16, baseline_y: int = 12) -> MathBox:
    w = max(2, int(width))
    h = max(2, int(height))
    return MathBox(
        alpha=np.zeros((h, w), dtype=np.float32),
        pooling_mask=np.zeros((h, w), dtype=np.float32),
        width_px=w,
        height_px=h,
        baseline_y=int(baseline_y),
    )


def _humanize_and_pool(
    alpha: np.ndarray,
    intensity: np.ndarray,
    slant_deg: float,
    prepared: Any,
    settings: HumanizeSettings,
    seed: int,
    pressure_mult: float = 1.0,
) -> tuple[np.ndarray, np.ndarray, int]:
    rng = np.random.default_rng(seed)
    bj = settings.baseline_jitter
    kj = settings.kerning_jitter
    pv = settings.pressure_variance

    rot_deg = float(np.clip(rng.normal(0.0, 1.15 * (0.2 + bj)), -2.6, 2.6))
    sx = float(np.clip(1.0 + rng.normal(0.0, 0.03 * (0.2 + kj)), 0.94, 1.06))
    sy = float(np.clip(1.0 + rng.normal(0.0, 0.028 * (0.2 + bj)), 0.95, 1.05))
    elastic_amp = float(0.40 + 0.65 * max(bj, kj))
    p_mult = float(np.clip(pressure_mult * (1.0 + rng.normal(0.0, 0.045 * pv)), 0.78, 1.20))

    h_a, _h_i, bottom_shift = humanize_glyph_with_anchor(
        alpha=alpha,
        intensity=intensity,
        slant_deg=float(np.clip(slant_deg, -25.0, 25.0)),
        rotation_deg=rot_deg,
        scale_x=sx,
        scale_y=sy,
        elastic_amp=elastic_amp,
        pressure_mult=p_mult,
        pressure_variance=pv,
        seed=seed,
        ink_texture_patch=getattr(prepared.style_data, "ink_texture_patch", None) if prepared else None,
    )
    priors = getattr(prepared, "priors", None)
    if priors is not None:
        h_a, h_pool = apply_human_edge_roughness_and_pooling(h_a, priors, rng, pv)
    else:
        core = cv2.GaussianBlur(h_a, (3, 3), 0.6)
        h_pool = np.clip((core - 0.74) / 0.24, 0.0, 1.0).astype(np.float32)
    return h_a, h_pool, bottom_shift


def _render_char_box(
    ch: str,
    engine: Any,
    prepared: Any,
    settings: HumanizeSettings,
    node_xh: float,
    seed: int,
    italic_bias: float = 0.0,
    is_math_symbol: bool = False,
) -> MathBox:
    if ch == " ":
        return _empty_box(width=max(5, int(round(node_xh * 0.30))), height=max(10, int(round(node_xh * 1.2))), baseline_y=int(round(node_xh * 0.95)))

    prof = prepared.style_data.profile
    target_slant = settings.slant_override if settings.slant_override is not None else prof.slant_angle_deg
    nib_px = max(1.8, prof.stroke_width_ratio * node_xh * settings.stroke_thickness * 1.24)

    # 1. Procedural hand-drawn Greek/math symbol first if designated symbol
    if ch in _SYMBOL_STROKES:
        proc = _render_procedural_symbol(ch, node_xh, nib_px, seed)
        if proc is not None:
            raw_a, base_off = proc
            h_a, h_pool, b_shift = _humanize_and_pool(
                raw_a,
                raw_a,
                slant_deg=target_slant * 0.55 + italic_bias,
                prepared=prepared,
                settings=settings,
                seed=seed,
            )
            gh, gw = h_a.shape
            base_y = max(1, gh - int(round(base_off * node_xh + b_shift)))
            return MathBox(alpha=h_a, pooling_mask=h_pool, width_px=gw, height_px=gh, baseline_y=base_y)

    # 2. User's active HandwritingEngine (user extracted bank / dataset / style-matched TTF)
    fetched = None
    if engine is not None and hasattr(engine, "_get_base_glyph"):
        fetched = engine._get_base_glyph(ch, prepared, seed, node_xh, settings.stroke_thickness)

    if fetched is not None:
        tmpl, is_user_extracted = fetched
        if is_user_extracted:
            gh = max(2, int(round(tmpl.height_ratio * node_xh)))
            gw = max(2, int(round(tmpl.width_ratio * node_xh)))
            interp = cv2.INTER_AREA if gh < tmpl.alpha.shape[0] else cv2.INTER_CUBIC
            raw_a = np.clip(cv2.resize(tmpl.alpha, (gw, gh), interpolation=interp), 0.0, 1.0).astype(np.float32)
            raw_i = np.clip(cv2.resize(tmpl.intensity, (gw, gh), interpolation=interp), 0.0, 1.0).astype(np.float32)
            if abs(settings.stroke_thickness - 1.0) > 0.07:
                raw_a = apply_thickness_adjustment(raw_a, settings.stroke_thickness)
                nh, nw = raw_a.shape
                raw_i = cv2.resize(raw_i, (nw, nh), interpolation=cv2.INTER_LINEAR)
            base_slant = (
                (settings.slant_override - prof.slant_angle_deg)
                if settings.slant_override is not None
                else 0.0
            )
        else:
            raw_a, raw_i = tmpl.alpha, tmpl.intensity
            if tmpl.source == "dataset":
                base_slant = target_slant * 0.65
            else:
                base_slant = target_slant - getattr(prepared, "font_natural_slant", 3.5)

        h_a, h_pool, b_shift = _humanize_and_pool(
            raw_a,
            raw_i,
            slant_deg=base_slant + italic_bias,
            prepared=prepared,
            settings=settings,
            seed=seed,
        )
        gh, gw = h_a.shape
        base_y = int(round(gh - tmpl.baseline_offset * node_xh - b_shift))
        return MathBox(alpha=h_a, pooling_mask=h_pool, width_px=gw, height_px=gh, baseline_y=base_y)

    # 3. Unicode math TTF fallback matched to user's nib thickness & slant
    fb_tmpl = _rasterize_unicode_symbol_ttf(ch)
    if fb_tmpl is not None:
        gh = max(3, int(round(fb_tmpl.height_ratio * node_xh)))
        gw = max(3, int(round(fb_tmpl.width_ratio * node_xh)))
        interp = cv2.INTER_AREA if gh < fb_tmpl.alpha.shape[0] else cv2.INTER_CUBIC
        raw_a = np.clip(cv2.resize(fb_tmpl.alpha, (gw, gh), interpolation=interp), 0.0, 1.0).astype(np.float32)
        stroke_corr = float(np.clip((prof.stroke_width_ratio / 0.10) * settings.stroke_thickness, 0.70, 1.45))
        if abs(stroke_corr - 1.0) > 0.08:
            raw_a = apply_thickness_adjustment(raw_a, stroke_corr)
        h_a, h_pool, b_shift = _humanize_and_pool(
            raw_a,
            raw_a,
            slant_deg=target_slant * 0.55 + italic_bias,
            prepared=prepared,
            settings=settings,
            seed=seed,
        )
        gh2, gw2 = h_a.shape
        base_y = int(round(gh2 - fb_tmpl.baseline_offset * node_xh - b_shift))
        return MathBox(alpha=h_a, pooling_mask=h_pool, width_px=gw2, height_px=gh2, baseline_y=base_y)

    return _empty_box(width=max(6, int(round(node_xh * 0.45))), height=max(10, int(round(node_xh))), baseline_y=int(round(node_xh * 0.8)))


def _compose_horizontal(
    boxes: list[tuple[MathBox, int]],
    gap_px: int = 0,
) -> MathBox:
    """Place a list of (MathBox, extra_y_offset_down) horizontally aligned by baseline_y."""
    if not boxes:
        return _empty_box()

    min_top = min(-(b.baseline_y - dy) for b, dy in boxes)
    max_bot = max((b.height_px - b.baseline_y + dy) for b, dy in boxes)
    total_h = max(4, int(math.ceil(max_bot - min_top)) + 2)
    baseline_y = int(-min_top) + 1
    total_w = sum(b.width_px for b, _ in boxes) + max(0, len(boxes) - 1) * gap_px
    total_w = max(4, int(total_w))

    alpha = np.zeros((total_h, total_w), dtype=np.float32)
    pool = np.zeros((total_h, total_w), dtype=np.float32)
    cur_x = 0
    fallback = False
    for b, dy in boxes:
        paste_y = baseline_y - b.baseline_y + dy
        blit_alpha_layer(alpha, b.alpha, cur_x, paste_y)
        pool_region_x0 = max(0, cur_x)
        blit_alpha_layer(pool, b.pooling_mask, pool_region_x0, paste_y)
        cur_x += b.width_px + gap_px
        fallback = fallback or b.fallback_used

    return MathBox(
        alpha=alpha,
        pooling_mask=pool,
        width_px=total_w,
        height_px=total_h,
        baseline_y=baseline_y,
        fallback_used=fallback,
    )


def _draw_tall_delimiter(delim: str, target_h: int, nib_px: float, slant_deg: float, seed: int) -> MathBox:
    """Draw hand-sketched tall (, ), [, ], {, }, or | scaled to target_h."""
    h = max(24, int(target_h))
    if delim in {"(", ")"}:
        w = max(16, int(round(h * 0.26)) + 8)
        pts = []
        for idx in range(15):
            t = idx / 14.0
            y = 3.0 + (h - 6.0) * t
            bulge = math.cos((t - 0.5) * math.pi)
            if delim == "(":
                x = w * 0.78 - w * 0.54 * bulge
            else:
                x = w * 0.22 + w * 0.54 * bulge
            pts.append((float(x), float(y)))
        paths = [pts]
    elif delim in {"[", "]"}:
        w = max(14, int(round(h * 0.20)) + 8)
        x_bar = w * (0.30 if delim == "[" else 0.70)
        x_tip = w * (0.82 if delim == "[" else 0.18)
        paths = [[(x_tip, 4.0), (x_bar, 4.0), (x_bar, h - 4.0), (x_tip, h - 4.0)]]
    elif delim in {"{", "}"}:
        w = max(18, int(round(h * 0.28)) + 8)
        s = 1.0 if delim == "{" else -1.0
        xm = w * 0.50
        paths = [[
            (xm + s * w * 0.30, 4.0),
            (xm + s * w * 0.05, h * 0.10),
            (xm + s * w * 0.05, h * 0.42),
            (xm - s * w * 0.32, h * 0.50),
            (xm + s * w * 0.05, h * 0.58),
            (xm + s * w * 0.05, h * 0.90),
            (xm + s * w * 0.30, h - 4.0),
        ]]
    else:  # "|", "‖"
        w = max(10, int(round(nib_px * (4.2 if delim == "‖" else 2.6))) + 6)
        if delim == "‖":
            paths = [[(w * 0.33, 3.0), (w * 0.33, h - 3.0)], [(w * 0.67, 3.0), (w * 0.67, h - 3.0)]]
        else:
            paths = [[(w * 0.50, 3.0), (w * 0.50, h - 3.0)]]

    mask = _draw_smooth_strokes_mask(w, h, paths, thickness=nib_px, seed=seed, wobble=min(1.5, h * 0.012))
    # Subtle slant tilt
    if abs(slant_deg) > 0.5:
        shear = math.tan(math.radians(float(np.clip(slant_deg * 0.45, -14.0, 14.0))))
        pad_x = max(2, int(abs(shear) * h) + 2)
        cw = w + pad_x * 2
        padded = np.pad(mask, ((0, 0), (pad_x, pad_x)), mode="constant", constant_values=0.0)
        M = np.array([[1.0, -shear, shear * h * 0.5], [0.0, 1.0, 0.0]], dtype=np.float32)
        mask = cv2.warpAffine(padded, M, (cw, h), flags=cv2.INTER_LINEAR, borderValue=0.0)
    ys, xs = np.where(mask > 0.03)
    if len(ys) == 0:
        return _empty_box(8, h, int(h * 0.6))
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    crop = mask[:, x0:x1]
    pool = np.clip((cv2.GaussianBlur(crop, (3, 3), 0.6) - 0.72) / 0.24, 0.0, 1.0).astype(np.float32)
    return MathBox(alpha=crop, pooling_mask=pool, width_px=crop.shape[1], height_px=crop.shape[0], baseline_y=int(round(h * 0.55)))


def _draw_big_op_glyph(op: str, xh: float, nib_px: float, slant_deg: float, display_mode: bool, seed: int) -> MathBox:
    """Draw handwritten integral, summation, or product operator scaled nicely for display/inline."""
    scale = (1.95 if op in {"int", "iint", "iiint", "oint"} else 1.55) if display_mode else (1.42 if op in {"int", "iint", "iiint", "oint"} else 1.20)
    h = max(24, int(round(xh * scale)))
    if op in {"int", "iint", "iiint", "oint"}:
        count = 2 if op == "iint" else (3 if op == "iiint" else 1)
        single_w = max(18, int(round(h * 0.34)))
        gap = max(2, int(round(single_w * 0.35)))
        w = single_w * count + gap * (count - 1)
        paths: list[list[tuple[float, float]]] = []
        for idx in range(count):
            ox = idx * (single_w + gap)
            paths.append([
                (ox + single_w * 0.86, 4.0 + h * 0.08),
                (ox + single_w * 0.74, 3.0),
                (ox + single_w * 0.56, h * 0.14),
                (ox + single_w * 0.50, h * 0.50),
                (ox + single_w * 0.44, h * 0.86),
                (ox + single_w * 0.26, h - 3.0),
                (ox + single_w * 0.14, h - 4.0 - h * 0.08),
            ])
        if op == "oint":
            cx, cy = w * 0.50, h * 0.50
            rx, ry = max(5.0, single_w * 0.28), max(5.0, single_w * 0.28)
            loop_pts = [
                (cx + rx * math.cos(a), cy + ry * math.sin(a))
                for a in np.linspace(0.0, math.tau, 17)
            ]
            paths.append(loop_pts)
        t_use = nib_px * 1.10
    elif op == "prod":
        w = max(22, int(round(h * 0.78)))
        paths = [
            [(3.0, 5.0), (w - 3.0, 5.0)],
            [(w * 0.26, 5.0), (w * 0.26, h - 4.0)],
            [(w * 0.74, 5.0), (w * 0.74, h - 4.0)],
        ]
        t_use = nib_px * 1.12
    else:  # "sum"
        w = max(22, int(round(h * 0.72)))
        paths = [
            [(w - 4.0, 5.0), (4.0, 5.0), (w * 0.52, h * 0.50), (4.0, h - 5.0), (w - 4.0, h - 5.0)],
        ]
        t_use = nib_px * 1.15

    mask = _draw_smooth_strokes_mask(w, h, paths, thickness=t_use, seed=seed, wobble=min(1.4, xh * 0.025))
    if abs(slant_deg) > 0.5:
        shear = math.tan(math.radians(float(np.clip(slant_deg * 0.65, -16.0, 16.0))))
        pad_x = max(3, int(abs(shear) * h) + 3)
        cw = w + pad_x * 2
        padded = np.pad(mask, ((0, 0), (pad_x, pad_x)), mode="constant", constant_values=0.0)
        M = np.array([[1.0, -shear, shear * h * 0.5], [0.0, 1.0, 0.0]], dtype=np.float32)
        mask = cv2.warpAffine(padded, M, (cw, h), flags=cv2.INTER_LINEAR, borderValue=0.0)

    ys, xs = np.where(mask > 0.03)
    if len(ys) == 0:
        return _empty_box(16, h, int(h * 0.62))
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    crop = mask[y0:y1, x0:x1]
    pool = np.clip((cv2.GaussianBlur(crop, (3, 3), 0.6) - 0.70) / 0.25, 0.0, 1.0).astype(np.float32)
    return MathBox(
        alpha=crop,
        pooling_mask=pool,
        width_px=crop.shape[1],
        height_px=crop.shape[0],
        baseline_y=int(round(crop.shape[0] * 0.62)),
    )


def _layout_node(
    node: MathNode,
    engine: Any,
    prepared: Any,
    settings: HumanizeSettings,
    node_xh: float,
    display_mode: bool,
    seed: int,
) -> MathBox:
    prof = prepared.style_data.profile
    target_slant = settings.slant_override if settings.slant_override is not None else prof.slant_angle_deg
    nib_px = max(1.8, prof.stroke_width_ratio * node_xh * settings.stroke_thickness * 1.22)
    char_sp = max(1, int(round(prof.char_spacing_ratio * node_xh * 0.68)))

    if isinstance(node, MathSeq):
        if not node.items:
            return _empty_box(width=4, height=max(8, int(round(node_xh))), baseline_y=int(round(node_xh * 0.8)))
        boxes: list[tuple[MathBox, int]] = []
        for idx, child in enumerate(node.items):
            c_box = _layout_node(child, engine, prepared, settings, node_xh, display_mode, seed + idx * 31)
            # Extra breathing room around binary operators & relations
            is_op = (
                (isinstance(child, MathToken) and child.kind == "op")
                or (isinstance(child, MathSymbol) and child.unicode_ch in "≤≥≠≈≡∝→←⇒⇐⇔±∓×÷∈∉⊂⊆∪∩")
            )
            if is_op:
                pad_sp = max(3, int(round(node_xh * 0.22)))
                boxes.append((_empty_box(pad_sp, 4, 2), 0))
                boxes.append((c_box, 0))
                boxes.append((_empty_box(pad_sp, 4, 2), 0))
            else:
                boxes.append((c_box, 0))
        return _compose_horizontal(boxes, gap_px=char_sp)

    if isinstance(node, MathToken):
        if node.kind == "space":
            mult = _SPACE_CMDS.get(node.text, 0.26)
            w_sp = max(2, int(round(node_xh * mult)))
            return _empty_box(width=w_sp, height=max(8, int(round(node_xh))), baseline_y=int(round(node_xh * 0.8)))
        if node.kind == "op":
            # Render '=', '+', '-', '<', '>' centered nicely near math axis
            glyph_box = _render_char_box(node.text, engine, prepared, settings, node_xh, seed)
            if node.text in {"-", "+", "="}:
                # Nudge small dash/plus/equals vertically if font placed them slightly low/high
                target_mid = glyph_box.height_px * 0.5 + node_xh * 0.36
                if abs(glyph_box.baseline_y - target_mid) > node_xh * 0.35:
                    glyph_box.baseline_y = int(round(target_mid))
            return glyph_box
        # Multi-char digit or function token (e.g. "12", "sin", "cos")
        boxes = []
        bias = -target_slant * 0.45 if node.kind == "func" else 0.0
        for idx, ch in enumerate(node.text):
            boxes.append((_render_char_box(ch, engine, prepared, settings, node_xh, seed + idx * 13, italic_bias=bias), 0))
        return _compose_horizontal(boxes, gap_px=char_sp)

    if isinstance(node, MathText):
        if not node.text:
            return _empty_box(4, int(round(node_xh)), int(round(node_xh * 0.8)))
        boxes = []
        for idx, ch in enumerate(node.text):
            boxes.append((_render_char_box(ch, engine, prepared, settings, node_xh * 0.94, seed + idx * 17, italic_bias=-target_slant * 0.4), 0))
        return _compose_horizontal(boxes, gap_px=char_sp)

    if isinstance(node, MathSymbol):
        return _render_char_box(node.unicode_ch, engine, prepared, settings, node_xh, seed, is_math_symbol=True)

    if isinstance(node, MathFrac):
        sub_scale = 0.82 if display_mode else 0.70
        sub_xh = max(13.0, node_xh * sub_scale)
        num_box = _layout_node(node.num, engine, prepared, settings, sub_xh, False, seed + 101)
        den_box = _layout_node(node.den, engine, prepared, settings, sub_xh, False, seed + 203)
        bar_w = max(num_box.width_px, den_box.width_px) + max(12, int(round(node_xh * 0.40)))
        bar_h = max(12, int(round(nib_px * 3.0)) + 8)
        bar_mask = draw_handwritten_stroke_mask(
            bar_w,
            bar_h,
            [(3.0, bar_h * 0.5), (bar_w - 3.0, bar_h * 0.5)],
            thickness=max(1.5, nib_px * 0.95),
            seed=seed + 307,
            wobble=min(1.5, max(0.6, node_xh * 0.025)),
        )
        bar_pool = np.clip((cv2.GaussianBlur(bar_mask, (3, 3), 0.5) - 0.74) / 0.24, 0.0, 1.0).astype(np.float32)

        gap_v = max(4, int(round(node_xh * 0.16)))
        total_h = num_box.height_px + gap_v + bar_h + gap_v + den_box.height_px
        total_w = bar_w + 4
        alpha = np.zeros((total_h, total_w), dtype=np.float32)
        pool = np.zeros((total_h, total_w), dtype=np.float32)

        num_x = (total_w - num_box.width_px) // 2
        den_x = (total_w - den_box.width_px) // 2
        bar_y = num_box.height_px + gap_v
        den_y = bar_y + bar_h + gap_v

        blit_alpha_layer(alpha, num_box.alpha, num_x, 0)
        blit_alpha_layer(pool, num_box.pooling_mask, num_x, 0)
        blit_alpha_layer(alpha, bar_mask, 2, bar_y)
        blit_alpha_layer(pool, bar_pool, 2, bar_y)
        blit_alpha_layer(alpha, den_box.alpha, den_x, den_y)
        blit_alpha_layer(pool, den_box.pooling_mask, den_x, den_y)

        # Math axis sits near bar center; baseline sits ~0.35 * xh below math axis
        axis_y = bar_y + bar_h // 2
        baseline_y = int(round(axis_y + node_xh * 0.35))
        return MathBox(alpha=alpha, pooling_mask=pool, width_px=total_w, height_px=total_h, baseline_y=baseline_y)

    if isinstance(node, MathSqrt):
        body_box = _layout_node(node.body, engine, prepared, settings, node_xh, display_mode, seed + 131)
        idx_box = (
            _layout_node(node.index, engine, prepared, settings, max(12.0, node_xh * 0.56), False, seed + 173)
            if node.index is not None
            else None
        )

        rad_pad_top = max(8, int(round(node_xh * 0.24)))
        rad_pad_bot = max(3, int(round(node_xh * 0.08)))
        rad_left_w = max(18, int(round(node_xh * 0.62)))
        rad_right_pad = max(6, int(round(node_xh * 0.20)))
        idx_extra_w = max(0, (idx_box.width_px - int(rad_left_w * 0.42))) if idx_box is not None else 0

        inner_h = body_box.height_px + rad_pad_top + rad_pad_bot
        total_w = idx_extra_w + rad_left_w + body_box.width_px + rad_right_pad
        total_h = inner_h + (max(0, idx_box.height_px - int(inner_h * 0.45)) if idx_box is not None else 0)
        y_off = total_h - inner_h

        x_start = idx_extra_w + 2
        x_dip = idx_extra_w + int(rad_left_w * 0.36)
        x_apex = idx_extra_w + rad_left_w - 2
        x_end = total_w - 3
        y_top_bar = y_off + max(3, int(round(nib_px * 1.1)))
        y_dip = y_off + inner_h - max(3, int(round(nib_px * 1.1)))
        y_tick = y_off + int(round(inner_h * 0.58))

        radical_pts = [
            (float(x_start), float(y_tick)),
            (float(x_start + (x_dip - x_start) * 0.45), float(y_tick - nib_px * 0.6)),
            (float(x_dip), float(y_dip)),
            (float(x_apex), float(y_top_bar)),
            (float(x_end), float(y_top_bar)),
        ]
        rad_mask = _draw_smooth_strokes_mask(
            total_w,
            total_h,
            [radical_pts],
            thickness=max(1.5, nib_px * 0.98),
            seed=seed + 257,
            wobble=min(1.3, max(0.5, node_xh * 0.02)),
        )
        rad_pool = np.clip((cv2.GaussianBlur(rad_mask, (3, 3), 0.5) - 0.72) / 0.24, 0.0, 1.0).astype(np.float32)

        alpha = rad_mask.copy()
        pool = rad_pool.copy()
        body_x = idx_extra_w + rad_left_w
        body_y = y_off + rad_pad_top
        blit_alpha_layer(alpha, body_box.alpha, body_x, body_y)
        blit_alpha_layer(pool, body_box.pooling_mask, body_x, body_y)

        if idx_box is not None:
            ix = max(0, x_dip - idx_box.width_px - 2)
            iy = max(0, y_tick - idx_box.height_px - 2)
            blit_alpha_layer(alpha, idx_box.alpha, ix, iy)
            blit_alpha_layer(pool, idx_box.pooling_mask, ix, iy)

        return MathBox(
            alpha=alpha,
            pooling_mask=pool,
            width_px=total_w,
            height_px=total_h,
            baseline_y=body_y + body_box.baseline_y,
        )

    if isinstance(node, MathScript):
        base_box = _layout_node(node.base, engine, prepared, settings, node_xh, display_mode, seed + 19)
        script_xh = max(14.0, node_xh * 0.72)
        sup_box = (
            _layout_node(node.sup, engine, prepared, settings, script_xh, False, seed + 47)
            if node.sup is not None
            else None
        )
        sub_box = (
            _layout_node(node.sub, engine, prepared, settings, script_xh, False, seed + 83)
            if node.sub is not None
            else None
        )

        # Position sup above base top-right and sub near base bottom-right
        base_top = -base_box.baseline_y
        base_bot = base_box.height_px - base_box.baseline_y

        sup_base_rel = -int(round(node_xh * 0.62))
        if sup_box is not None:
            # Ensure exponent clears base top comfortably if base is tall (like fraction/parens)
            desired_sup_bot = min(int(round(-node_xh * 0.36)), base_top + int(round(node_xh * 0.38)))
            sup_base_rel = min(sup_base_rel, desired_sup_bot - (sup_box.height_px - sup_box.baseline_y))
            sup_top = sup_base_rel - sup_box.baseline_y
            sup_bot = sup_base_rel + (sup_box.height_px - sup_box.baseline_y)
        else:
            sup_top, sup_bot = base_top, base_top

        sub_base_rel = int(round(node_xh * 0.32))
        if sub_box is not None:
            sub_base_rel = max(sub_base_rel, base_bot - int(round(node_xh * 0.16)))
            sub_top = sub_base_rel - sub_box.baseline_y
            sub_bot = sub_base_rel + (sub_box.height_px - sub_box.baseline_y)
        else:
            sub_top, sub_bot = base_bot, base_bot

        min_y = min(base_top, sup_top, sub_top)
        max_y = max(base_bot, sup_bot, sub_bot)
        total_h = max(6, max_y - min_y + 2)
        baseline_y = -min_y + 1

        script_w = max(sup_box.width_px if sup_box else 0, sub_box.width_px if sub_box else 0)
        gap_x = max(1, int(round(node_xh * 0.06)))
        total_w = base_box.width_px + (gap_x + script_w if script_w > 0 else 0)

        alpha = np.zeros((total_h, total_w), dtype=np.float32)
        pool = np.zeros((total_h, total_w), dtype=np.float32)
        blit_alpha_layer(alpha, base_box.alpha, 0, baseline_y - base_box.baseline_y)
        blit_alpha_layer(pool, base_box.pooling_mask, 0, baseline_y - base_box.baseline_y)

        sx_start = base_box.width_px + gap_x
        if sup_box is not None:
            blit_alpha_layer(alpha, sup_box.alpha, sx_start, baseline_y + sup_base_rel - sup_box.baseline_y)
            blit_alpha_layer(pool, sup_box.pooling_mask, sx_start, baseline_y + sup_base_rel - sup_box.baseline_y)
        if sub_box is not None:
            blit_alpha_layer(alpha, sub_box.alpha, sx_start, baseline_y + sub_base_rel - sub_box.baseline_y)
            blit_alpha_layer(pool, sub_box.pooling_mask, sx_start, baseline_y + sub_base_rel - sub_box.baseline_y)

        return MathBox(alpha=alpha, pooling_mask=pool, width_px=total_w, height_px=total_h, baseline_y=baseline_y)

    if isinstance(node, MathBigOp):
        lim_xh = max(14.0, node_xh * 0.68)
        lower_box = (
            _layout_node(node.lower, engine, prepared, settings, lim_xh, False, seed + 61)
            if node.lower is not None
            else None
        )
        upper_box = (
            _layout_node(node.upper, engine, prepared, settings, lim_xh, False, seed + 97)
            if node.upper is not None
            else None
        )

        if node.op == "lim":
            op_box = _layout_node(MathToken("lim", kind="func"), engine, prepared, settings, node_xh, display_mode, seed + 11)
        else:
            op_box = _draw_big_op_glyph(node.op, node_xh, nib_px, target_slant, display_mode, seed + 11)

        # In display mode, place limits above/below sum/prod/lim, and tucked top/bottom-right on integrals
        stack_vertical = display_mode and node.op in {"sum", "prod", "lim", "bigcup", "bigcap"}
        if stack_vertical and (lower_box is not None or upper_box is not None):
            gap_v = max(3, int(round(node_xh * 0.14)))
            total_w = max(
                op_box.width_px,
                upper_box.width_px if upper_box else 0,
                lower_box.width_px if lower_box else 0,
            ) + 4
            up_h = (upper_box.height_px + gap_v) if upper_box else 0
            lo_h = (gap_v + lower_box.height_px) if lower_box else 0
            total_h = up_h + op_box.height_px + lo_h
            alpha = np.zeros((total_h, total_w), dtype=np.float32)
            pool = np.zeros((total_h, total_w), dtype=np.float32)

            if upper_box is not None:
                ux = (total_w - upper_box.width_px) // 2
                blit_alpha_layer(alpha, upper_box.alpha, ux, 0)
                blit_alpha_layer(pool, upper_box.pooling_mask, ux, 0)
            ox = (total_w - op_box.width_px) // 2
            oy = up_h
            blit_alpha_layer(alpha, op_box.alpha, ox, oy)
            blit_alpha_layer(pool, op_box.pooling_mask, ox, oy)
            if lower_box is not None:
                lx = (total_w - lower_box.width_px) // 2
                ly = up_h + op_box.height_px + gap_v
                blit_alpha_layer(alpha, lower_box.alpha, lx, ly)
                blit_alpha_layer(pool, lower_box.pooling_mask, lx, ly)
            return MathBox(alpha=alpha, pooling_mask=pool, width_px=total_w, height_px=total_h, baseline_y=oy + op_box.baseline_y)

        # Side-tucked limits (integrals or inline big ops)
        lim_w = max(upper_box.width_px if upper_box else 0, lower_box.width_px if lower_box else 0)
        gap_x = max(2, int(round(node_xh * 0.08)))
        pad_top = max(0, (upper_box.height_px // 2) if upper_box else 0)
        pad_bot = max(0, (lower_box.height_px // 2) if lower_box else 0)
        total_h = op_box.height_px + pad_top + pad_bot
        total_w = op_box.width_px + (gap_x + lim_w if lim_w > 0 else 0) + max(4, int(round(node_xh * 0.14)))
        alpha = np.zeros((total_h, total_w), dtype=np.float32)
        pool = np.zeros((total_h, total_w), dtype=np.float32)

        blit_alpha_layer(alpha, op_box.alpha, 0, pad_top)
        blit_alpha_layer(pool, op_box.pooling_mask, 0, pad_top)
        if upper_box is not None:
            ux = op_box.width_px + gap_x
            uy = max(0, pad_top - upper_box.height_px // 3)
            blit_alpha_layer(alpha, upper_box.alpha, ux, uy)
            blit_alpha_layer(pool, upper_box.pooling_mask, ux, uy)
        if lower_box is not None:
            lx = max(0, op_box.width_px - int(op_box.width_px * 0.18) + gap_x)
            ly = min(total_h - lower_box.height_px, pad_top + op_box.height_px - int(lower_box.height_px * 0.65))
            blit_alpha_layer(alpha, lower_box.alpha, lx, max(0, ly))
            blit_alpha_layer(pool, lower_box.pooling_mask, lx, max(0, ly))
        return MathBox(
            alpha=alpha,
            pooling_mask=pool,
            width_px=total_w,
            height_px=total_h,
            baseline_y=pad_top + op_box.baseline_y,
        )

    if isinstance(node, MathDelim):
        body_box = _layout_node(node.body, engine, prepared, settings, node_xh, display_mode, seed + 53)
        target_h = max(int(round(node_xh * 1.4)), body_box.height_px + 6)
        parts: list[tuple[MathBox, int]] = []
        if node.left:
            l_box = _draw_tall_delimiter(node.left, target_h, nib_px, target_slant, seed + 7)
            l_box.baseline_y = body_box.baseline_y + (l_box.height_px - body_box.height_px) // 2
            parts.append((l_box, 0))
        parts.append((body_box, 0))
        if node.right:
            r_box = _draw_tall_delimiter(node.right, target_h, nib_px, target_slant, seed + 13)
            r_box.baseline_y = body_box.baseline_y + (r_box.height_px - body_box.height_px) // 2
            parts.append((r_box, 0))
        return _compose_horizontal(parts, gap_px=max(2, int(round(node_xh * 0.08))))

    if isinstance(node, MathMatrix):
        if not node.rows:
            return _empty_box(16, int(round(node_xh * 1.4)), int(round(node_xh)))
        ncols = max(len(r) for r in node.rows)
        cell_xh = max(13.0, node_xh * 0.88)
        rendered_rows: list[list[MathBox]] = []
        col_widths = [0] * ncols
        for r_idx, row in enumerate(node.rows):
            r_boxes: list[MathBox] = []
            for c_idx in range(ncols):
                c_node = row[c_idx] if c_idx < len(row) else MathSeq([])
                cb = _layout_node(c_node, engine, prepared, settings, cell_xh, False, seed + r_idx * 97 + c_idx * 29)
                r_boxes.append(cb)
                col_widths[c_idx] = max(col_widths[c_idx], cb.width_px)
            rendered_rows.append(r_boxes)

        col_gap = max(14, int(round(node_xh * 0.55)))
        row_gap = max(10, int(round(node_xh * 0.35)))
        row_above = [max((cb.baseline_y for cb in row), default=int(cell_xh)) for row in rendered_rows]
        row_below = [max((cb.height_px - cb.baseline_y for cb in row), default=int(cell_xh * 0.4)) for row in rendered_rows]
        row_heights = [row_above[r] + row_below[r] for r in range(len(rendered_rows))]

        grid_w = sum(col_widths) + col_gap * max(0, ncols - 1)
        grid_h = sum(row_heights) + row_gap * max(0, len(rendered_rows) - 1)
        grid_alpha = np.zeros((max(4, grid_h), max(4, grid_w)), dtype=np.float32)
        grid_pool = np.zeros((max(4, grid_h), max(4, grid_w)), dtype=np.float32)

        cur_y = 0
        for r_idx, r_boxes in enumerate(rendered_rows):
            cur_x = 0
            row_base = cur_y + row_above[r_idx]
            for c_idx, cb in enumerate(r_boxes):
                cx = cur_x + (col_widths[c_idx] - cb.width_px) // 2
                cy = row_base - cb.baseline_y
                blit_alpha_layer(grid_alpha, cb.alpha, cx, cy)
                blit_alpha_layer(grid_pool, cb.pooling_mask, cx, cy)
                cur_x += col_widths[c_idx] + col_gap
            cur_y += row_heights[r_idx] + row_gap

        grid_box = MathBox(
            alpha=grid_alpha,
            pooling_mask=grid_pool,
            width_px=grid_w,
            height_px=grid_h,
            baseline_y=int(round(grid_h * 0.50 + node_xh * 0.30)),
        )
        delim_map = {
            "pmatrix": ("(", ")"),
            "bmatrix": ("[", "]"),
            "vmatrix": ("|", "|"),
            "Vmatrix": ("‖", "‖"),
            "Bmatrix": ("{", "}"),
            "cases": ("{", ""),
            "matrix": ("", ""),
        }
        ld, rd = delim_map.get(node.env, ("(", ")"))
        if not ld and not rd:
            return grid_box
        parts = []
        if ld:
            lb = _draw_tall_delimiter(ld, grid_h + 10, nib_px, target_slant, seed + 501)
            lb.baseline_y = grid_box.baseline_y + (lb.height_px - grid_box.height_px) // 2
            parts.append((lb, 0))
        parts.append((grid_box, 0))
        if rd:
            rb = _draw_tall_delimiter(rd, grid_h + 10, nib_px, target_slant, seed + 509)
            rb.baseline_y = grid_box.baseline_y + (rb.height_px - grid_box.height_px) // 2
            parts.append((rb, 0))
        return _compose_horizontal(parts, gap_px=max(4, int(round(node_xh * 0.14))))

    if isinstance(node, MathAccent):
        body_box = _layout_node(node.body, engine, prepared, settings, node_xh, display_mode, seed + 41)
        acc_w = max(12, body_box.width_px + 4)
        acc_h = max(10, int(round(node_xh * 0.36)))
        if node.kind in {"vec"}:
            paths = [[(2.0, acc_h * 0.60), (acc_w - 3.0, acc_h * 0.60)], [(acc_w - 8.0, 2.0), (acc_w - 2.0, acc_h * 0.60), (acc_w - 8.0, acc_h - 2.0)]]
        elif node.kind in {"hat", "widehat"}:
            paths = [[(3.0, acc_h - 2.0), (acc_w * 0.5, 2.0), (acc_w - 3.0, acc_h - 2.0)]]
        elif node.kind in {"tilde", "widetilde"}:
            paths = [[(3.0, acc_h * 0.7), (acc_w * 0.33, 2.0), (acc_w * 0.67, acc_h - 2.0), (acc_w - 3.0, acc_h * 0.3)]]
        elif node.kind == "dot":
            cx = acc_w * 0.5
            paths = [[(cx - 1.5, acc_h * 0.55), (cx + 1.5, acc_h * 0.55)]]
        elif node.kind == "ddot":
            paths = [
                [(acc_w * 0.35 - 1.2, acc_h * 0.55), (acc_w * 0.35 + 1.2, acc_h * 0.55)],
                [(acc_w * 0.65 - 1.2, acc_h * 0.55), (acc_w * 0.65 + 1.2, acc_h * 0.55)],
            ]
        else:  # bar, overline
            paths = [[(2.0, acc_h * 0.55), (acc_w - 2.0, acc_h * 0.55)]]

        acc_mask = _draw_smooth_strokes_mask(acc_w, acc_h, paths, thickness=max(1.3, nib_px * 0.85), seed=seed + 71, wobble=0.5)
        acc_pool = np.clip((cv2.GaussianBlur(acc_mask, (3, 3), 0.5) - 0.72) / 0.24, 0.0, 1.0).astype(np.float32)

        gap = 2
        total_w = max(acc_w, body_box.width_px)
        total_h = acc_h + gap + body_box.height_px
        alpha = np.zeros((total_h, total_w), dtype=np.float32)
        pool = np.zeros((total_h, total_w), dtype=np.float32)
        blit_alpha_layer(alpha, acc_mask, (total_w - acc_w) // 2, 0)
        blit_alpha_layer(pool, acc_pool, (total_w - acc_w) // 2, 0)
        blit_alpha_layer(alpha, body_box.alpha, (total_w - body_box.width_px) // 2, acc_h + gap)
        blit_alpha_layer(pool, body_box.pooling_mask, (total_w - body_box.width_px) // 2, acc_h + gap)
        return MathBox(
            alpha=alpha,
            pooling_mask=pool,
            width_px=total_w,
            height_px=total_h,
            baseline_y=acc_h + gap + body_box.baseline_y,
        )

    return _empty_box(8, int(round(node_xh)), int(round(node_xh * 0.8)))


def render_equation_box(
    latex: str,
    engine: Any,
    prepared: Any,
    settings: HumanizeSettings,
    target_x_height_px: float,
    seed: int = 42,
    display_mode: bool = True,
    max_width_px: Optional[float] = None,
) -> MathBox:
    """Render a LaTeX math expression into an ink-matched, humanized MathBox (never raises)."""
    clean_latex = (latex or "").strip()
    if not clean_latex:
        return _empty_box(8, max(12, int(round(target_x_height_px * 1.4))), int(round(target_x_height_px)))

    xh = max(14.0, float(target_x_height_px) * (1.06 if display_mode else 0.98))
    fallback_used = False
    try:
        ast = parse_latex_ast(clean_latex)
        box = _layout_node(ast, engine, prepared, settings, xh, display_mode, seed)
        if box.width_px <= 2 or box.height_px <= 2 or float(box.alpha.max()) < 0.01:
            raise ValueError("Empty math layout")
    except Exception as exc:
        logger.debug("Equation layout fallback for '%s': %s", clean_latex, exc)
        fallback_used = True
        boxes = [
            (_render_char_box(ch, engine, prepared, settings, target_x_height_px, seed + idx * 11), 0)
            for idx, ch in enumerate(clean_latex)
        ]
        box = _compose_horizontal(boxes, gap_px=max(1, int(round(target_x_height_px * 0.10))))
        box.fallback_used = True

    if max_width_px is not None and box.width_px > max_width_px > 24:
        scale = float(max_width_px) / float(box.width_px)
        new_w = max(16, int(round(box.width_px * scale)))
        new_h = max(10, int(round(box.height_px * scale)))
        box = MathBox(
            alpha=cv2.resize(box.alpha, (new_w, new_h), interpolation=cv2.INTER_AREA),
            pooling_mask=cv2.resize(box.pooling_mask, (new_w, new_h), interpolation=cv2.INTER_AREA),
            width_px=new_w,
            height_px=new_h,
            baseline_y=max(2, int(round(box.baseline_y * scale))),
            fallback_used=box.fallback_used or fallback_used,
        )
    return box


def estimate_equation_width(
    latex: str,
    engine: Any,
    prepared: Any,
    settings: HumanizeSettings,
    target_x_height_px: float,
    display_mode: bool = False,
) -> float:
    """Fast width estimation for inline/table line wrapping."""
    try:
        box = render_equation_box(
            latex,
            engine=engine,
            prepared=prepared,
            settings=settings,
            target_x_height_px=target_x_height_px,
            seed=settings.seed + len(latex),
            display_mode=display_mode,
        )
        return float(box.width_px)
    except Exception:
        return max(target_x_height_px, len(latex) * target_x_height_px * 0.55)
