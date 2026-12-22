# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""What the phone shows before the fingerprint, for a free plan (N178 step 5, security review F8).

Pure and deterministic: the same plan and table give the same text, so the verifier can sign it and the phone can show
it without interpreting anything. Every line of the plan appears, in canonical form; the element it targets is named by
its role and name (cut at 40 characters with «…»); every character that is not plain printable ASCII is shown as
\\uXXXX, so a look-alike letter, an invisible character or a right-to-left mark cannot make a line look like another;
the totals (lines, characters typed, seconds waited) close the summary. Nothing here allows: it only shows.
"""
from __future__ import annotations

from .act_commands import Command
from .act_risk import plan_class

NAME_CHARS = 40


def visible(text: str) -> str:
    """Plain printable ASCII as is; anything else as \\uXXXX (or \\UXXXXXXXX), a backslash as \\\\."""
    out = []
    for ch in str(text):
        if ch == "\\":
            out.append("\\\\")
        elif ch in '"[]':                                 # review 3, M4: quotes and brackets cannot fake a line's end
            out.append(f"\\u{ord(ch):04X}")
        elif " " <= ch <= "~":
            out.append(ch)
        elif ord(ch) <= 0xFFFF:
            out.append(f"\\u{ord(ch):04X}")
        else:
            out.append(f"\\U{ord(ch):08X}")
    return "".join(out)


def _name(s: str) -> str:
    s = str(s or "")
    return visible(s if len(s) <= NAME_CHARS else s[:NAME_CHARS - 1] + "…")


def canonical(cmd: Command) -> str:
    """The command rewritten from its parsed parts (never the model's raw line)."""
    if cmd.verb in ("press", "focus"):
        return f"{cmd.verb} #{cmd.element}"
    if cmd.verb == "type":
        return f'type #{cmd.element} "{visible(cmd.text)}"'
    if cmd.verb == "key":
        return "key " + "+".join(visible(k) for k in cmd.keys)
    if cmd.verb == "scroll":
        return f"scroll {cmd.text} {cmd.amount}"
    if cmd.verb == "wait":
        return f"wait {cmd.amount}"
    return f'{cmd.verb} "{visible(cmd.text)}"'


def summary(commands: list[Command], table, machine: str, app: str, pointer: bool = False,
            target: str = "virtual") -> str:
    """The text for the phone: header (computer, app, class), one numbered line per command with its target and class,
    then the totals."""
    top, each = plan_class(commands, table)
    lines = [f"PC: {_name(machine)}", f"App: {_name(app)}", f"Classe: {top}",
             "Dove: il TUO desktop" if target == "desktop" else "Dove: il desktop virtuale"]
    if pointer:                                         # review 18 Dec #6: the phone says the mouse will move
        lines.append("Mouse: sì — il cursore si muove e clicca sullo schermo")
    lines.append("")
    for i, (cmd, (cls, _why)) in enumerate(zip(commands, each), start=1):
        target = ""
        if cmd.element is not None:
            el = table.get(cmd.element) if table is not None else None
            shown = (el.get("name") or el.get("ancestor") or "") if el else ""
            target = f"  → {visible(el['role'])} «{_name(shown)}»" if el else "  → (elemento assente)"
        lines.append(f"{i}. {canonical(cmd)}{target}  [{cls}]")
    typed = sum(len(c.text) for c in commands if c.verb == "type")
    waited = sum(c.amount for c in commands if c.verb == "wait") / 1000
    lines += ["", f"Righe: {len(commands)} · caratteri scritti: {typed} · attesa: {waited:g} s"]
    return "\n".join(lines)
