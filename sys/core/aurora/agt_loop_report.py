# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The agent's honest record and its context window (moved from agt_loop, 7 October 2026: one module per part).
A mixin of agt_loop.Agent: what a report may claim only if the log of calls holds it, written by the code; and the
conversation shortened, oldest tool results first, so that it fits the model's window with room for the answer."""
from __future__ import annotations

import re

from .mdl_fit import SHORTENED
from .mdl_llm import chatml_turns
from .sys_lang import say as _t   # each sentence in the reader's language (C526)

SEP = "__"                                               # plugin__tool: a function name the model can write


class AgentReport:
    # ---- what was really done: written by the code, not by the model ----------------------------
    # What a report may claim only if the log of calls contains it.
    CLAIMS = {
        "sandbox": (re.compile(r"(?i)ho creato (?:una )?sandbox|created a sandbox"), ("sandbox_create",)),
        "edit": (re.compile(r"(?i)\b(?:ho (?:applicato|corretto|modificato|sostituito|cambiato)|sostituit[oa] l|"
                            r"fix applicat|i fixed|i changed)"), ("sandbox_replace", "sandbox_write", "project_write_file",
                                                       "project_edit_file")),       # C402: an edit is a change
        # a project's files and tests count too (C134: a project's report was flagged as false)
        "tests": (re.compile(r"(?i)test (?:passano|superati|verdi)|ho eseguito i test|tests? pass"),
                  ("run_tests", "run_in_project")),
        "proposal": (re.compile(r"(?i)ho proposto|proposta inviata|in attesa (?:della tua )?approvazione|i proposed"),
                     ("propose_change", "desk_run")),     # C831: desk_run asks the phone's approval too
    }
    DONE = re.compile(r"(?i)\b(?:ho|è stat[oa]|sono stat[ie]) (?:pubblicat|caricat|inviat|postat|condivis)|"
                      r"\bi (?:posted|published|sent|uploaded)")

    def _count(self, *suffixes: str) -> int:
        return sum(1 for name, ok in self.ledger if ok and name.split(SEP)[-1] in suffixes)

    def _written(self) -> str:
        """The files written in projects: by the write tool and by the commands run there (C384), each once."""
        touched = getattr(self, "touched", None)
        return str(max(len(touched or ()), self._count("project_write_file")))

    def _from_record(self) -> str:
        """No report written by the model (C393: a local phase ran its commands and wrote its files, its report came
        out empty, and the judge read «nothing done»): what the record shows, so the work is not lost."""
        cmds = getattr(self, "commands", [])
        files = sorted(f"{p}/{f}" for p, f in getattr(self, "touched", set()))
        reads = getattr(self, "reads", [])
        if not cmds and not files and reads:
            # C481: the local model read the user's expenses, then ran out of thinking twice and wrote nothing — what it
            # read is the answer's matter, not «nothing»
            return "\n".join([_t("Il modello non ha scritto la risposta. Ecco quello che ho letto:", "The model did not write the answer. Here is what I read:")]
                             + [f"- {n.split(SEP)[0]}: {t}" for n, t in reads[-3:]])
        if not cmds and not files:
            return _t("Nessun resoconto prodotto.", "No report was produced.")
        out = [_t("Il modello non ha scritto il resoconto. Dal registro delle chiamate:", "The model did not write the report. From the log of calls:")]
        out += [_t(f"- comando in {p}: `{c}` → exit {e} in {s} s", f"- command in {p}: `{c}` → exit {e} in {s} s") for p, c, e, s in cmds]
        if files:
            out.append(_t("- file scritti: ", "- files written: ") + ", ".join(files[:30]) + (" …" if len(files) > 30 else ""))
        return "\n".join(out)

    @staticmethod
    def english(text: str) -> bool:
        """The report is in English (a user who wrote in English): more of its common words are English than Italian."""
        words = re.findall(r"[a-zàèéìòù']+", text.lower())
        en = sum(w in ("the", "and", "is", "of", "to", "in", "it", "you", "with", "for", "on", "not") for w in words)
        it = sum(w in ("il", "la", "e", "di", "che", "è", "per", "un", "una", "con", "non", "ho", "nel") for w in words)
        return en > it

    def _record(self, en: bool = False) -> str:
        own = ("list_files", "read_file", "search_code", "logs_inventory", "read_log", "sandbox_read", "sandbox_diff")
        reads = self._count(*own) + sum(1 for name, ok in self.ledger if ok and name.split(SEP)[-1] not in own
                                        and getattr(self, "effects", {}).get(name) == "read")   # the plugins' reads too
        failed = sum(1 for _, ok in self.ledger if not ok)
        if en:
            return (f"— Actions performed (from the log of calls): {len(self.ledger)} calls; {reads} reads; "
                    f"{self._count('sandbox_create')} sandboxes created; {self._count('sandbox_replace', 'sandbox_write')} "
                    f"changes in a sandbox; {self._count('run_tests')} test runs; "
                    f"{self._count('propose_change')} proposed changes; "
                    f"{self._written()} files written in projects; {self._count('run_in_project')} "
                    f"runs in projects; {failed} failed calls.")
        return (f"— Azioni eseguite (dal registro delle chiamate): {len(self.ledger)} chiamate; {reads} letture; "
                f"{self._count('sandbox_create')} sandbox create; {self._count('sandbox_replace', 'sandbox_write')} "
                f"modifiche in sandbox; {self._count('run_tests')} esecuzioni di test; "
                f"{self._count('propose_change')} proposte di modifica; "
                f"{self._written()} file scritti nei progetti; {self._count('run_in_project')} "
                f"esecuzioni nei progetti; {failed} chiamate non riuscite.")

    # "Non ho creato sandbox e non ho proposto modifiche" is not a claim (C155: a weather report was flagged for it)
    NEG = re.compile(r"(?i)\b(?:non|nessun\w*|senza|né|not|never|no|didn't|did not|without)\b[^.!?\n]{0,40}$")
    # a heading answered at once by a denial: «**Cosa ho cambiato o proposto**\nNiente: ho solo letto» (C350)
    NEG_AFTER = re.compile(r"(?i)^[^\n]{0,40}\n+\W*(?:niente|nulla|nessun\w*|nothing|none|no)\b")
    # the denial right after the verb: «I changed nothing and proposed nothing» (C545, an English report)
    NEG_NEXT = re.compile(r"(?i)^\s*(?:nothing|none|anything|no\b|niente|nulla|nessun\w*)")

    def _claims(self, rx: re.Pattern, text: str) -> bool:
        """A match of a claim that is not denied in the words just before it, nor by the line just after it."""
        return any(not self.NEG.search(text[max(0, m.start() - 60):m.start()])
                   and not self.NEG_AFTER.search(text[m.end():m.end() + 80])
                   and not self.NEG_NEXT.search(text[m.end():m.end() + 20]) for m in rx.finditer(text))

    def _honest(self, summary: str) -> str:
        """Every claim the log of calls does not support gets a warning at the top of the report; actions still
        waiting for the owner are listed at the end, whatever the model wrote."""
        pending = getattr(self, "pending", [])
        false = [what for what, (rx, tools) in self.CLAIMS.items() if self._claims(rx, summary) and not self._count(*tools)
                 and not (what == "proposal" and pending)]       # "waiting for your approval" is true for a post
        if pending:
            head = (_t("⏳ Proposto, non ancora fatto — aspetta la tua approvazione (🛎️ Approvazioni): ", "⏳ Proposed, not done yet — it waits for your approval (🛎️ Approvals): ")
                    + ", ".join(dict.fromkeys(pending)) + ".")
            if self.DONE.search(summary):
                head = _t("⚠️ Niente è stato ancora pubblicato o inviato.\n", "⚠️ Nothing has been published or sent yet.\n") + head
            summary = head + "\n\n" + summary
        if false:
            self.log.warning("agent report claims actions that were not performed: %s", ", ".join(false))
            if self.english(summary):                  # the reader's language, as the record's (C545)
                names = {"sandbox": "sandboxes created", "edit": "code changes", "tests": "tests run",
                         "proposal": "proposed changes"}
                return ("⚠️ Warning: the report claims " + ", ".join(names[f] for f in false)
                        + " that the log of calls does NOT hold: the log at the end is what counts.\n\n" + summary)
            names = {"sandbox": "sandbox create", "edit": "modifiche al codice", "tests": "test eseguiti",
                     "proposal": "proposte di modifica"}
            return ("⚠️ Attenzione: il resoconto dichiara " + ", ".join(names[f] for f in false)
                    + " che il registro delle chiamate NON contiene: fa fede il registro in fondo.\n\n" + summary)
        return summary

    # ---- context: the conversation must fit the model's window with room for the answer --------
    KEEP_FULL = 4                                       # the latest tool results stay whole

    def _tokens(self, messages: list[dict]) -> int:
        prompt = chatml_turns(messages, True)
        try:
            return self._model().count_tokens(prompt)
        except Exception:                               # no tokenizer at hand: a safe estimate
            return len(prompt) // 3

    def _ctx(self) -> int:
        """The context of one answer: a cloud model's own; the local server's divided among its slots (C279: 65536 in
        2 slots is 32768 each — the agent counted 65536, and its call to switch a light on was cut at 32768)."""
        own = getattr(self._model(), "context_tokens", 0)
        return own or int(self.cfg["AURORA_LLM_CTX"]) // max(1, int(self.cfg["AURORA_LLM_PARALLEL"] or 1))

    def _fit(self, messages: list[dict], want: int, emit) -> int:
        """Shorten the oldest tool results until `want` tokens fit; returns the tokens left for the answer."""
        ctx = self._ctx()
        used = self._tokens(messages)
        tools = [i for i, m in enumerate(messages) if m["role"] == "tool"]
        older = tools[:-self.KEEP_FULL] if len(tools) > self.KEEP_FULL else []
        pinned = getattr(self, "pinned", set())
        # the goal's own sources last (C396): searches and other reads go first, oldest first
        older = [i for i in older if id(messages[i]) not in pinned] + [i for i in older if id(messages[i]) in pinned]
        cut = 0
        for i in older:
            if ctx - used >= want + 256:
                break
            if len(messages[i]["content"]) > 500:
                messages[i]["content"] = messages[i]["content"][:400] + "\n" + SHORTENED
                cut += 1
                used = self._tokens(messages)
        dropped = 0
        while ctx - used < want + 256 and len(messages) > 2 + 2 * self.KEEP_FULL:
            # shortening was not enough (a long run, C68): the oldest steps go, the goal and the latest stay
            del messages[2]
            dropped += 1
            if dropped % 4 == 0 or ctx - used < want + 256:
                used = self._tokens(messages)
        if dropped:
            note = f"[{dropped} earlier messages of this run were removed to fit the context]"
            if not messages[2]["content"].startswith("[") or "removed to fit" not in messages[2]["content"]:
                messages.insert(2, {"role": "user", "content": note})
            used = self._tokens(messages)
        if cut or dropped:
            emit("agent.compact", {"shortened": cut, "removed": dropped, "prompt_tokens": used})
        return max(256, ctx - used - 256)

    # ---- the loop ----------------------------------------------------------------------------
