# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Which model does each step: the owner chooses, per role, a provider and a model (the 🧠 Models page).

 providers  local (llama.cpp), claude_code (the owner's subscription, CLI), anthropic, and the OpenAI-compatible APIs:
            openai, google (Gemini), xai (Grok), mistral, openrouter. Keys are secrets in the .env; model names are read
            from each provider's own list (/models), never typed from memory.
 roles      the steps of Aurora (ROLES): routing, translation, gate, extraction, synthesis, verification, self, agent,
            autonomic cycle, forge writer, forge judge, vision. Stored in <AURORA_STATUS_DIR>/models/roles.json; without
            it, the old AURORA_REASONER_PROVIDER / AURORA_CLOUD_ROLES decide.
 masking    every cloud call goes through sec_mask.Pseudonymizer, always (no setting turns it off): what leaves is
            masked, the answer comes back unmasked; pictures cannot be masked and are counted apart.
 ethics     rule 9 (level B): without the owner's exemption no role goes to the cloud; a cloud error falls back to the
            local model, so a step never dies because a provider is down.
"""
from __future__ import annotations

import contextvars
import json
import os
import time
from pathlib import Path
from typing import Iterator

from . import sys_config, sys_ethics, sys_log
from .mdl_llm import Completion
from .sec_mask import Pseudonymizer

PROVIDERS = {
    "local": {"label": "Locale (llama.cpp)", "kind": "local"},
    "claude_code": {"label": "Claude Code (abbonamento)", "kind": "claude_code"},
    "anthropic": {"label": "Anthropic API", "kind": "anthropic", "key": "AURORA_ANTHROPIC_API_KEY",
                  "base": "https://api.anthropic.com/v1"},
    "openai": {"label": "OpenAI", "kind": "openai", "key": "AURORA_OPENAI_API_KEY", "base": "https://api.openai.com/v1"},
    "google": {"label": "Google Gemini", "kind": "openai", "key": "AURORA_GOOGLE_API_KEY",
               "base": "https://generativelanguage.googleapis.com/v1beta/openai"},
    "xai": {"label": "xAI Grok", "kind": "openai", "key": "AURORA_XAI_API_KEY", "base": "https://api.x.ai/v1"},
    "mistral": {"label": "Mistral", "kind": "openai", "key": "AURORA_MISTRAL_API_KEY", "base": "https://api.mistral.ai/v1"},
    "openrouter": {"label": "OpenRouter", "kind": "openai", "key": "AURORA_OPENROUTER_API_KEY",
                   "base": "https://openrouter.ai/api/v1"},
    # any other OpenAI-compatible service: its address is a setting, its key may be empty (a server that asks none)
    "custom": {"label": "Altro servizio (compatibile OpenAI)", "kind": "openai", "key": "AURORA_CUSTOM_API_KEY",
               "base_key": "AURORA_CUSTOM_BASE_URL", "key_optional": True},
}


def _services(cfg: sys_config.Config | None = None) -> None:
    """The services of one's own in PROVIDERS as they are now (mdl_services: one stat a call)."""
    from . import mdl_services
    mdl_services.refresh(cfg)


def base_url(provider: str, cfg: sys_config.Config) -> str:
    """A provider's address: fixed, or the owner's setting (custom), or a service of one's own (mdl_services)."""
    _services(cfg)
    spec = PROVIDERS[provider]
    return str(spec.get("base") or cfg.values.get(spec.get("base_key", "")) or "").rstrip("/")


def configured(provider: str, cfg: sys_config.Config) -> bool:
    """Whether a provider can be asked: its key (and, for custom, its address) set."""
    _services(cfg)
    spec = PROVIDERS[provider]
    if spec["kind"] == "local":
        return True
    from . import mdl_accounts
    try:                                                 # the user's account, as the admin's policy gives it (106)
        account = mdl_accounts.pick(cfg, provider)
    except Exception:                                    # noqa: BLE001 — no accounts readable: the setup of before
        account = mdl_accounts.LEGACY
    if account is None:
        return False
    if spec["kind"] == "claude_code":
        return True
    if spec.get("base_key") and not base_url(provider, cfg):
        return False
    if account is not mdl_accounts.LEGACY:
        return bool(spec.get("key_optional") or account.get("key"))
    return bool(spec.get("key_optional") or cfg.values.get(spec.get("key", "")))
ROLES = {   # role: (Italian label, English label, what it sees)
    "route": ("Smistamento delle domande", "Routing the questions", "your message, the last turns"),
    "translate": ("Traduzione", "Translation", "your question"),
    "gate": ("Cancello (le fonti rispondono?)", "Gate (do the sources answer?)", "question and passages of the vault"),
    "extract": ("Estrazione dalle fonti", "Extraction from the sources", "question and passages of the vault"),
    "synthesis": ("Sintesi della risposta", "Writing the answer", "extractions, recent conversation"),
    "verify": ("Verifica delle frasi", "Verifying the sentences", "sentences and passages"),
    "self": ("Risposte su di sé", "Answers about herself", "her state, memories, conversation"),
    "agent": ("Agente (strumenti)", "Agent (tools)", "the goal, tool results (logs, files, mail...)"),
    "rem": ("Ciclo autonomo (sogni, pensieri)", "Autonomic cycle (dreams, thoughts)", "memories, logs"),
    "forge_write": ("Forgia: scrittura plugin", "Forge: writing plugins", "samples of the data the plugin reads"),
    "forge_judge": ("Forgia: giudice", "Forge: judge", "samples and the plugin's output"),
    "review": ("Giudice della revisione delle vecchie risposte", "Judge of the review of past answers",
               "your past question, its old and new answer"),
    "vision": ("Visione (immagini)", "Vision (pictures)", "your photos and video frames — NOT maskable"),
    "service": ("Chiamate di servizio (titoli, classificazione, ricerca di fonti, bozze)",
                "Service calls (titles, classification, finding sources, drafts)",
                "titles and pieces of documents, your question, the drafts"),
}


def _dir(cfg: sys_config.Config) -> Path:
    d = cfg.path("AURORA_STATUS_DIR") / "models"
    d.mkdir(parents=True, exist_ok=True)
    return d


# C280: the roles of one request (a benchmark's target), never written to roles.json — the owner's chat keeps hers
RUN_ROLES: contextvars.ContextVar[dict | None] = contextvars.ContextVar("aurora_run_roles", default=None)
# a message that insults her is answered by the local model only, whatever the Models page assigns (owner, 29 Oct:
# «già il primo insulto arriva sul Cloud… sempre modello locale e poi Cloud»): set for that run (api.core_route)
LOCAL_ONLY: contextvars.ContextVar[bool] = contextvars.ContextVar("aurora_local_only", default=False)


def check_roles(roles: dict) -> dict[str, dict]:
    """A request's roles, validated: known roles and providers only."""
    out = {}
    for role, a in (roles or {}).items():
        if role not in ROLES or not isinstance(a, dict) or a.get("provider") not in PROVIDERS:
            raise ValueError(f"unknown role or provider: {role} {a.get('provider') if isinstance(a, dict) else a}")
        out[role] = {"provider": a["provider"], "model": str(a.get("model", ""))[:200]}
    return out


def assignments(cfg: sys_config.Config) -> dict[str, dict]:
    """{role: {"provider", "model"}} — the owner's choice, else the old two settings; within a request that brought
    its own roles (RUN_ROLES), those."""
    _services(cfg)
    cur = _stored(cfg)
    return {**cur, **(RUN_ROLES.get() or {})}


def _stored(cfg: sys_config.Config, own: bool = True) -> dict[str, dict]:
    try:
        saved = json.loads((_dir(cfg) / "roles.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = None
    if saved is None:
        old, cloud = cfg["AURORA_REASONER_PROVIDER"], {r.strip() for r in str(cfg["AURORA_CLOUD_ROLES"]).split(",")}
        saved = {r: {"provider": old if old != "local" and r in cloud else "local", "model": ""} for r in ROLES}
    out = {r: {"provider": (saved.get(r) or {}).get("provider", "local"), "model": (saved.get(r) or {}).get("model", "")}
           for r in ROLES}
    if own:                                             # a user's own steps over the admin's (106: mdl_user_roles)
        from . import mdl_user_roles
        out.update(mdl_user_roles.mine(cfg))
    return out


def set_assignments(cfg: sys_config.Config, changes: dict[str, dict]) -> dict[str, dict]:
    cur = _stored(cfg, own=False)                       # never a request's own roles (C280), nor a user's (106)
    for role, a in changes.items():
        if role not in ROLES or a.get("provider") not in PROVIDERS:
            raise ValueError(f"unknown role or provider: {role} {a.get('provider')}")
        key = PROVIDERS[a["provider"]].get("key")
        if not configured(a["provider"], cfg) and a["provider"] != cur[role]["provider"]:
            raise ValueError(f"{a['provider']} has no key or address yet ({key}): add it in the cloud plugin's card first")
        cur[role] = {"provider": a["provider"], "model": str(a.get("model", ""))[:200]}
    f = _dir(cfg) / "roles.json"
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(cur, indent=1), encoding="utf-8")
    os.replace(tmp, f)
    return cur


# ---- OpenAI-compatible providers ---------------------------------------------------------------------------

def _thought(d: dict, max_tokens: int) -> bool:
    """The thinking took at least half the budget (usage: total - prompt - visible, the Gemini way; or the
    reasoning_tokens OpenAI reports)."""
    u = d.get("usage") or {}
    spent = (u.get("completion_tokens_details") or {}).get("reasoning_tokens")
    if spent is None and u.get("total_tokens") is not None:
        spent = int(u["total_tokens"]) - int(u.get("prompt_tokens") or 0) - int(u.get("completion_tokens") or 0)
    return bool(spent) and spent >= max_tokens / 2


# ---- masking around every cloud call ------------------------------------------------------------------------


# C746 (owner, 27 Nov: «chiuso con attesa»): a text the local model could not look at never leaves — the look tried
# again for up to MASK_WAIT_S (the GPU busy, the model restarting), then MaskUnseen: Fallback hands the step to the
# local model, any other caller says why it waits. Only the dynamic look counts: off (AURORA_CLOUD_MASK_DYNAMIC false),
# the fixed rules alone, as the owner set it.
MASK_WAIT_S, MASK_STEP_S = 60.0, 10.0


class MaskUnseen(RuntimeError):
    """The local model could not look at this text for personal data: it is not sent to a cloud model."""


class MaskedLLM:
    """A cloud model seen through the Pseudonymizer: what leaves is masked, what comes back unmasked."""

    def __init__(self, inner, role: str, cfg: sys_config.Config):
        self.inner, self.role, self.cfg = inner, role, cfg
        self.name, self.model = inner.name, getattr(inner, "model", "")
        self.context_tokens = getattr(inner, "context_tokens", 32_000)
        self.last_speed = None

    def _p(self) -> Pseudonymizer:
        return Pseudonymizer(self.cfg)

    def _looked(self, make):
        """make(p) masks this call's texts with a fresh Pseudonymizer p; the pair once the local model looked at all
        of it, else MaskUnseen after MASK_WAIT_S (C746)."""
        t0 = time.monotonic()
        while True:
            p = self._p()
            out = make(p)
            if not getattr(p, "unseen", False):
                return p, out
            waited = time.monotonic() - t0
            if waited >= MASK_WAIT_S:
                sys_log.get_logger("security").warning("C746: the local model could not look at a text for %s "
                                                       "(%.0f s): not sent to the cloud", self.role, waited)
                sys_log.trace("llm_client", "cloud.unseen", {"role": self.role, "provider": self.name, "seconds": round(waited)})
                raise MaskUnseen("the local model could not check this text for personal data: it does not go to "
                                 "the cloud (C746)")
            time.sleep(min(MASK_STEP_S, max(0.0, MASK_WAIT_S - waited)))

    def _named(self, system: str) -> str:
        """The names put into the prompt BEFORE masking (C132): filled after it, by the provider's client, the owner's
        name left unmasked."""
        return sys_config.personal(system, self.cfg)

    def _note(self, p: Pseudonymizer, images: int = 0) -> None:
        sys_log.trace("llm_client", "cloud.mask", {"role": self.role, "provider": self.name, "model": self.model,
                                                   "masked": dict(p.counts), "images": images})

    @staticmethod
    def _keep(p: Pseudonymizer, system: str) -> str:
        """The masked system prompt, told to keep the placeholders as they are when there are any (C86)."""
        from .sec_mask import KEEP
        return system + KEEP if p.counts else system

    def complete(self, system: str, user: str, max_tokens: int, think: bool = False) -> Completion:
        p, (ms, mu) = self._looked(lambda p: (p.mask(self._named(system)), p.mask(user)))
        with _cloud_call(self.name, len(ms) + len(mu)) as cc:
            c = self.inner.complete(self._keep(p, ms), mu, max_tokens, think)
            cc.got = len(c.answer or "") + len(c.thought or "")
        self._note(p)
        return Completion(p.unmask(c.answer), p.unmask(c.thought), c.tokens, c.seconds, c.truncated)

    def complete_turns(self, messages: list[dict], max_tokens: int, think: bool = False) -> Completion:
        p, masked = self._looked(lambda p: [{**m, "content": p.mask(self._named(m["content"]) if m.get("role") == "system"
                                                                    else m["content"])} for m in messages])
        if p.counts:                                     # keep the placeholders (C86): told in the system message
            i = next((n for n, m in enumerate(masked) if m.get("role") == "system" and isinstance(m["content"], str)), None)
            if i is None:
                masked.insert(0, {"role": "system", "content": self._keep(p, "").strip()})
            else:
                masked[i] = {**masked[i], "content": self._keep(p, masked[i]["content"])}
        with _cloud_call(self.name, sum(len(str(m.get("content", ""))) for m in masked)) as cc:
            c = self.inner.complete_turns(masked, max_tokens, think)
            cc.got = len(c.answer or "") + len(c.thought or "")
        self._note(p)
        return Completion(p.unmask(c.answer), p.unmask(c.thought), c.tokens, c.seconds, c.truncated)

    def stream(self, system: str, user: str, max_tokens: int, think: bool = False) -> Iterator[tuple[str, str]]:
        p, (ms, mu) = self._looked(lambda p: (p.mask(self._named(system)), p.mask(user)))
        with _cloud_call(self.name, len(ms) + len(mu)) as cc:
            for piece in p.unmask_stream(self.inner.stream(self._keep(p, ms), mu, max_tokens, think)):
                cc.got += len(piece[1] if isinstance(piece, tuple) else piece)
                yield piece
        self.last_speed = getattr(self.inner, "last_speed", None)
        self._note(p)

    def see(self, jpeg: bytes, instruction: str, max_tokens: int = 700) -> str:
        p, mi = self._looked(lambda p: p.mask(instruction))
        with _cloud_call(self.name, len(jpeg) + len(instruction)) as cc:
            out = self.inner.see(jpeg, mi, max_tokens)    # the picture itself cannot be masked
            cc.got = len(out or "")
        self._note(p, images=1)
        return p.unmask(out)

    def see_many(self, frames: list[tuple[str, bytes]], instruction: str, max_tokens: int = 1600) -> str:
        p, mi = self._looked(lambda p: p.mask(instruction))
        with _cloud_call(self.name, sum(len(f[1]) for f in frames) + len(instruction)) as cc:
            out = self.inner.see_many(frames, mi, max_tokens)
            cc.got = len(out or "")
        self._note(p, images=len(frames))
        return p.unmask(out)

    def count_tokens(self, text: str) -> int:
        return self.inner.count_tokens(text)


def is_local(model, local) -> bool:
    """Whether a step's model is the local one (model_for wraps it in a meter: identity is not the test)."""
    return model is local or getattr(model, "_inner", None) is local


def model_for(role: str, local, cfg: sys_config.Config | None = None):
    """The model that does `role` now: the owner's assignment, masked and with a local fallback when it is cloud."""
    cfg = cfg or sys_config.get()
    a = assignments(cfg).get(role, {"provider": "local", "model": ""})
    provider = a["provider"]
    from .mdl_budget import Metered
    metered = Metered(local, role)                       # every local call traced with its step (what it would cost)
    if provider == "local" or LOCAL_ONLY.get():
        return metered
    if not sys_ethics.lifted("private_cloud", cfg):      # rule 9: no private data to cloud models, unless lifted (N138)
        return metered
    inner = cloud_client(provider, a["model"], cfg)
    if inner is None:
        return metered
    model = MaskedLLM(inner, role, cfg)                 # always: no setting turns the masking off (owner, 2026-10-05)
    return Fallback(model, metered, role, cfg, provider)


def cloud_client(provider: str, model: str, cfg: sys_config.Config):
    """A cloud provider's client, not masked yet (model_for and CloudBase wrap it); None when an OpenAI-compatible
    provider has no model chosen, or when the admin's policy leaves this user without an account for it (106)."""
    from . import mdl_accounts, mdl_cloud
    try:
        if mdl_accounts.pick(cfg, provider) is None:
            return None
    except Exception:                                    # noqa: BLE001 — no accounts readable: the setup of before
        pass
    kind = PROVIDERS[provider]["kind"]
    if kind == "claude_code":
        return mdl_cloud.ClaudeCodeLLM(cfg, model or None)
    if kind == "anthropic":
        return mdl_cloud.AnthropicLLM(cfg, model or None)
    if kind == "openai" and model:
        return OpenAICompatLLM(provider, model, cfg)
    return None


# ---- a machine without a local reasoner --------------------------------------------------------------------------

def cloud_only(cfg: sys_config.Config) -> bool:
    """No local reasoner on this machine (AURORA_LLM_BACKEND=cloud: the installer found no suitable GPU)."""
    return str(cfg["AURORA_LLM_BACKEND"]) == "cloud"


def private_model(llm, cfg: sys_config.Config | None = None):
    """The model for data that never reaches a cloud model (health, the firewall's configuration: owner, 2026-10-05):
    the local one, or None on a machine without a local reasoner, where the «local» model is the cloud's (C213). The
    caller says what it does without it; it never falls back to the cloud."""
    cfg = cfg or sys_config.get()
    if not (cloud_only(cfg) or isinstance(getattr(llm, "_inner", llm), CloudBase)):
        return llm                                    # a local model: private data stays here, in every mode
    from . import sys_cloud_consent                   # «Tutto cloud»: the owner's signed consent, from a shell
    return llm if sys_ethics.exempt(cfg) and sys_cloud_consent.signed(cfg) else None


def forge_cloud(cfg: sys_config.Config):
    """The model the forge asks when the local one failed and the owner allowed the cloud for that plugin: the forge's
    own assignment if it is a cloud one, else the cloud default, else Claude Code. Not masked here: the forge masks its
    samples itself (agt_forge.Masker)."""
    a = assignments(cfg).get("forge_write", {})
    for provider, model in ((a.get("provider", "local"), a.get("model", "")),
                            (str(cfg["AURORA_CLOUD_PROVIDER"]), str(cfg["AURORA_CLOUD_MODEL"] or ""))):
        if provider in PROVIDERS and PROVIDERS[provider]["kind"] != "local" and configured(provider, cfg):
            client = cloud_client(provider, model, cfg)
            if client is not None:
                return client
    from . import mdl_cloud
    return mdl_cloud.ClaudeCodeLLM(cfg)


def label(provider: str, cfg: sys_config.Config) -> str:
    """A provider's name on the Models page: "local" says what it is on a machine without a local reasoner."""
    if provider == "local" and cloud_only(cfg):
        from .sys_lang import say
        what = f"{cfg['AURORA_CLOUD_PROVIDER']} {cfg['AURORA_CLOUD_MODEL'] or ''}".rstrip()
        return say(f"Predefinito: {what} (nessun modello locale)", f"Default: {what} (no local model)", cfg)
    if provider == "custom":                             # the one label that is words, not a name (C955)
        from .sys_lang import say
        return say(PROVIDERS[provider]["label"], "Other service (OpenAI-compatible)", cfg)
    return PROVIDERS[provider]["label"]


def base(cfg: sys_config.Config | None = None):
    """The model of the steps assigned "local": llama.cpp (aurora-llm), or on a cloud-only machine the default cloud
    model (CloudBase)."""
    cfg = cfg or sys_config.get()
    if cloud_only(cfg):
        return CloudBase(cfg)
    from .mdl_llm import LLM
    return LLM(cfg)


class CloudBase:
    """What "local" means where there is no local reasoner: AURORA_CLOUD_PROVIDER / AURORA_CLOUD_MODEL, masked as every
    cloud call. Nothing is asked of the provider when it is made (a page that only reads works without it); a call
    without the owner's exemption (rule 9), without a key or past today's ceiling fails saying why: there is no local
    model to fall back to."""

    def __init__(self, cfg: sys_config.Config):
        self.cfg = cfg
        self.provider, self.model = str(cfg["AURORA_CLOUD_PROVIDER"]), str(cfg["AURORA_CLOUD_MODEL"] or "")
        self.name = self.provider
        self.context_tokens = 128_000 if PROVIDERS.get(self.provider, {}).get("kind") == "openai" else 200_000
        self.last_speed = None

    def problem(self) -> str:
        """Why a call cannot go now ("" when it can), without asking the provider."""
        spec = PROVIDERS.get(self.provider)
        if spec is None or spec["kind"] == "local":
            return f"AURORA_CLOUD_PROVIDER {self.provider!r} is not a cloud provider"
        if not sys_ethics.exempt(self.cfg):
            return ("no local reasoner and no exemption from level B (rule 9): "
                    "sudo /usr/bin/python3 -I sys/core/script/sys_root.py setup --exempt")
        if spec.get("base_key") and not base_url(self.provider, self.cfg):
            return f"{spec['base_key']} is empty"
        if spec.get("key") and not spec.get("key_optional") and not self.cfg.values.get(spec["key"]):
            return f"{spec['key']} is empty"
        if spec["kind"] == "openai" and not self.model:
            return "AURORA_CLOUD_MODEL is empty"
        return ""

    def _m(self) -> MaskedLLM:
        from . import mdl_budget
        why = self.problem()
        if why:
            raise RuntimeError(why)
        if mdl_budget.over(self.cfg, self.provider):
            raise RuntimeError(f"{self.provider}: today's ceiling is reached (AURORA_CLOUD_DAILY_TOKENS) and this "
                               "machine has no local model")
        return MaskedLLM(cloud_client(self.provider, self.model, self.cfg), "base", self.cfg)

    def health(self) -> bool:
        return not self.problem()

    def complete(self, system: str, user: str, max_tokens: int, think: bool = False) -> Completion:
        return self._m().complete(system, user, max_tokens, think)

    def complete_turns(self, messages: list[dict], max_tokens: int, think: bool = False) -> Completion:
        return self._m().complete_turns(messages, max_tokens, think)

    def stream(self, system: str, user: str, max_tokens: int, think: bool = False) -> Iterator[tuple[str, str]]:
        m = self._m()
        yield from m.stream(system, user, max_tokens, think)
        self.last_speed = m.last_speed

    def see(self, jpeg: bytes, instruction: str, max_tokens: int = 700) -> str:
        return self._m().see(jpeg, instruction, max_tokens)

    def see_many(self, frames: list[tuple[str, bytes]], instruction: str, max_tokens: int = 1600) -> str:
        return self._m().see_many(frames, instruction, max_tokens)

    def count_tokens(self, text: str) -> int:
        return len(text) // 3                          # an estimate, no call: the conservative ratio of OpenAICompatLLM


# ---- statistics (the 🧠 Models page) ---------------------------------------------------------------------------


from .mdl_router_cloud import (  # noqa: E402,F401  (moved out: the size rule)
    _CLOUD, _cloud_call, _CLOUD_LOCK, cloud_live, Fallback, stats)


from .mdl_openai import (  # noqa: E402,F401  (moved out: the size rule)
    _GIVEN, _GIVEN_MAX, _key, as_text, list_models, NATIVE_NOTE, native_turns, OpenAICompatLLM, TOOLS_BLOCK, TOOLS_LIST)
