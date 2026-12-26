# Multi-user — design and building site

Request of the owner (2026-10-02): single-user or multi-user chosen at install, changeable later. Single-user is
the admin alone; going back from multi to single leaves only the admin. Switching moves the databases cleanly,
**no scattered traces**. TOTP MFA on by default (Google Authenticator: the app tested; Microsoft Authenticator did not work for the owner), a ceiling of users from the
performance check, the admin keeps the important settings and creates users, users set their basic things.

## The principle: one layout, two modes

The two modes do not have two data layouts to convert back and forth. There is **one** layout where every
personal datum lives under its user; single-user is the same layout with the admin alone.

| Switch | What happens |
|---|---|
| install (single or multi) | the admin is created; in multi the login page asks for name, password and code |
| single → multi | nothing moves: the login opens to the users the admin creates |
| multi → single | every user except the admin is **purged** (their folder, their rows, their devices, their trace lines, their push subscriptions); the purge is listed before it is done, and checked after (nothing with their id left) |
| upgrade from today's Aurora | **once**: today's personal data moves under the admin (migration `users_layout_1`, dry-run first, after a backup) |

Why not two layouts: a conversion multi → single would have to merge or drop data that someone wrote, and every
conversion is a chance of leftovers. With one layout the switch is "add a user" or "purge a user", and the purge
is the same operation that removes a single user in multi mode: one code path, tested once.

## Data map (measured on this installation, 2026-10-02)

| Data | Today | Whose | In the new layout |
|---|---|---|---|
| knowledge vault + index (2.7 GB + 1.2 GB) | `vault/knowledge`, `vault/index/knowledge` | shared (harvested, installed) | unchanged; a user's own documents carry `owner` and `shared_with`, filtered at search time |
| memory: conversations, reflections (4.3 MB) | `vault/memory`, `vault/index/memory` | personal | `vault/memory/users/<name>/`, `vault/index/memory/users/<name>/` |
| everything under `usr/` (uploads, documents, projects, notes, images, expenses, bugreports, media, test_area…) | `usr/` | personal | **`usr/<name>/` with the same tree** (owner, 2026-10-03): a path changes only by the user's name; today's tree goes under `usr/<admin>/` (the admin is named as the system user of the services); `usr/documents/papers` stays where it is until the owner moves it |
| routines, approvals, push subscriptions | `status/*.json` | personal | one file per user under `status/users/<name>/` |
| devices | `status/devices.json` | personal | same file, every device with its `user` |
| trace of runs (questions, answers) | `logs/trace/*.jsonl` | personal | every event with `user`; the purge rewrites the files without the user's lines |
| settings, plugins, models, forge, incidents, backup, harvest | `.env`, `status/` | admin | unchanged |
| users | — | admin | `status/users.db` (`sys_users`, schema versioned) |

Backups: an encrypted backup already made keeps the purged user until it expires by retention. Said in the
purge listing, not hidden.

## Roles

| | admin | user |
|---|---|---|
| chat, own memory, own files, own projects, own routines | ✅ | ✅ |
| basic preferences (language, voice, theme, notifications) | ✅ | ✅ (own) |
| settings, models, plugins install, forge, backup, security, incidents, users | ✅ | ❌ |
| plugins with `external` or `code_change` effects (Facebook, …) | ✅ | ❌ unless the admin grants it |
| read another user's conversations | ❌ (only inside an assistance the user opened: 🛟 below) | ❌ |

A user with a birth date under 18 is a minor (N197, docs/AGE_PROFILES.md): the same role «user», with the band's limits on actions, answers, hours and the cloud, parental control on by default in a family's Aurora, the admin's page 👪 Family; what a minor's profile cannot do: SECURITY.md «A minor's profile».

## 🪪 The people of this Aurora (30 Oct 2026, sys_people)

- One card each (✨ Life → 🪪 Aurora's people): name, birthday, city, work, social pages, a biography. The person writes it and chooses per field what the others see; name, role and relations are seen by default, the rest is private until they say.
- The biography: lines the person writes, or Aurora's proposals from that person's own session memories (the local model; never health, feelings or others' matters), entering only with their yes; a no is never proposed again. A line may be a short paragraph (600 characters). A new user (not the admin) is invited once, at the start of a conversation, to tell her about themselves; once there are memories of their conversations, the cycle prepares their first proposals and tells them.
- A relation (spouse, partner, parent, sibling, relative, friend, colleague) is asked by one and confirmed by the other; either takes it away.
- The admin's card says what they are to her: her creator and programmer.
- A picture: a photo the person gives (cut square, 512 px, its metadata dropped, sealed) or an avatar Aurora makes from it or from their words, in a style from a closed list, with the local image models only — a face never leaves the computer; private until the person lets the others see it.
- What Aurora reads, for the person asking: their own card whole, the others' visible part, the relations confirmed, and the rule — another user's conversations are theirs: asked what someone said, she says plainly she cannot speak of it. The cards are a store apart (people.sealed), never filled by a conversation by itself, never holding one.

## 🛟 Assistance (30 Oct 2026, sys_assist)

The user opens a window of 8, 16, 24, 48 or 72 hours from 👥 Users → 🛟 Assistance (the notice beside the button is the
consent), closes it when they like, and it ends by itself. While it is open the admin's device enters with «Enter as…»:
every request is the user's, the same pages under a banner with the way out, the admin's own pages refused until they
leave. Never reached (403 before the route): the password, the Authenticator, the API keys, the devices, the logout,
the window itself, the first-run screens. Each step (method and path, never a body) goes into the user's log, sealed
with the user's key; the user is told when it begins and ends. The API key never enters. Tests: test_assist.

For a minor (N197 F5c, decision 2, docs/AGE_PROFILES.md) it is «parental control»: open without an end, the minor neither opens nor closes it, the admin turns it off per profile from 👪 Family. Tests: test_n197_f5c_parental.

## Login

- single-user: as today (API key once, then the device cookie).
- multi-user: name + password + 6-digit TOTP code → device cookie bound to the user. TOTP on by default
  (`AURORA_USERS_MFA=true`); a code is never accepted twice; the failed-login lock already in the API applies.
- The API key stays the admin's, for third-party clients. Personal keys for users: a later phase.

## Cloud accounts (ROADMAP 106, 15 Oct 2026)

- An account is a provider's key or a Claude subscription signed in from the ☁️ Cloud accounts page (Aurora runs
  `claude auth login` in the account's own CLAUDE_CONFIG_DIR, shows the link, takes the pasted code: no terminal).
- «Shared» accounts are the installation's (the admin adds them); each user may add their own.
- The admin's policy: **one for all** (the default, as before), **each their own** (without one: the local model),
  **their own, else the shared one**. The admin's own work always uses the shared accounts.
- Without a shared account, the installation's setup of before (the .env's keys, the service user's claude login)
  is the shared one.
- Stored in `<STATUS>/cloud_accounts.json` (0600) and `<STATUS>/cloud_accounts/<id>/` (0700): only Aurora's service
  reads them — and the machine's administrator, who can read anything; keys are never shown whole on the page.
- Services of one's own (any OpenAI-compatible address: Ollama, Kimi…) are added by the admin with a name; a user
  can add their own key for one. The built-in providers are never removed.
- The sign-in from the page needs a terminal of its own (pty): Linux and macOS; on Windows, `claude auth login` once.
- Each user's models (9 Nov): with the policy «own» or «own, else shared», a user chooses step by step the local model
  or a provider their account reaches (☁️ Cloud accounts → 🧠 My models; mdl_user_roles), kept in their state folder;
  the forge stays the admin's. Each user's daily cloud ceiling (Users page): reached, the local model answers and both
  the user and the admin are told (💶).
- The interface's language is each person's (9 Nov): kept on the server with their style and theme, found on every
  device; their notifications come in it.

## Ceiling of users

Measured (M99, M102, 5 Oct 2026), not guessed: on the reference machine (one server with a GPU, the local model
with 2 parallel slots, +482 MiB), 1, 2, 4 and 8 full knowledge questions at the same moment were all answered; the
average wait went from 41 to 142 s, the last answer came after 232 s with 8 at once. Registered users can be many
more: only the questions asked at the same instant queue. Local or hybrid, the hardware decides (more slots need
more GPU memory); all cloud, the provider's limits do (not measured). The setting AURORA_USERS_MAX itself was never
added (ROADMAP, U4).

## Plan (each phase closed with tests and a measure; one phase at a time)

### U0 — Decisions of the owner ✅ (2026-10-03)
Dreams, reflections and what a user adds to the library are **private by default**, and their owner can **share**
each item with the registered users (one, several, all). Personal files private. Sharing is a grant on the item
(who may read it), never a copy: revoking it or purging the owner leaves nothing behind.

### U1 — Users store ✅ done (2026-10-02)
`sys_users.py`: SQLite `users.db` (600, schema versioned), one admin, scrypt passwords, TOTP RFC 6238 (±30 s,
a code never twice). Tests: `test_users.py` (RFC vectors, replay, one admin never removed). Not wired yet.

### U2 — Mode, migration, purge (the clean switch) — core ✅ (2026-10-03)
Done: `sys_users_layout` (`usr/<name>/` with today's tree, the sys areas under `users/<name>/`; users are known by
their name, which never changes; migration plan, migrate, rollback, purge with its check:
files, trace lines, devices, the user record) and `script/sys_users_migrate.py` (plan by default; `--yes` only with
the services stopped and a backup of the last 24 h). Tests on a fake installation: rollback gives back the same
bytes, a second migration moves nothing, a purge leaves 0 traces, the admin cannot be purged, bad ids never reach
the file system. Real plan on this machine (read only), with the owner's tree: 100 files, 38.6 MB. **`usr/documents/papers` (25 GB, the
owner's documents and patents) is never touched**: not moved, not purged; the owner moves it into his folder himself
(C112). Still in U2, with U3: the mode setting and the switch from Settings. **The migration runs
only at the end of U3**, when the code reads the per-user layout.
| Task | Where |
|---|---|
| settings `AURORA_USER_MODE` (single/multi), `AURORA_USERS_MFA` (true), `AURORA_USERS_MAX` (from U4) | settings_schema.json |
| `sys_users_layout.py`: where every personal datum of a user lives (one function per area: memory, index, uploads, documents, projects, notes, pictures, routines, approvals, push, devices, trace) | new module |
| migration `users_layout_1`: today's data → under the admin; `--dry-run` lists every move with sizes; a backup is required and checked first; a check after (counts before = counts after, the index finds the same sids) | `script/sys_users_migrate.py` |
| the reverse of the migration, for a rollback only (multi was never used): back to today's layout | same script, `--rollback` |
| purge of a user: lists files, rows, trace lines, devices, subscriptions; removes them; checks 0 left with the user's id | `sys_users_layout.purge` |
| switch `single ↔ multi` from Settings (admin only): multi → single = purge of every non-admin, after the listing and a confirmation | API + `sys_users_mode` |
Tests: migration on a copied test vault (never the real one: law 5), dry-run changes nothing, purge leaves 0
traces, rollback gives back byte-identical files. Measure: time and size of the migration on a copy of this vault.

### U3 — Data scoped by user (the long phase) — started 2026-10-03
How it is built without ever breaking Aurora: every module asks `sys_users_layout.place(cfg, area, user)` where its
data is; until the migration the answer is today's folder (nothing changes), after it the user's folder. Each module
is converted and tested on its own; the migration is the last switch, run by the owner.

| Step | State |
|---|---|
| `place()` and the migration flag (`status/users_layout.json`) | ✅ tests |
| every request knows its user (`request.state.user`: the device's, or the admin's for the API key; none while there are no users) | ✅ live, nothing changed for the owner |
| memory: vault, index, search, the answer pipeline per user; one shared knowledge index | ✅ tests: a user never finds another's conversations, the knowledge is everyone's and loaded once; live answer unchanged |
| no user given = the admin after the migration: every process (API, REM, harvester, routines) works with the admin's settings, memory and folders; plugins get their user's filtered .env (`<plugin>.<user>.env`), never the system's file; routines, approvals, repairs, push choices and announced plugins from the user's state | ✅ tests; ready for the migration (single-user, no hybrid) |
| several users at once: the user of each request (`sys_context`, set by the async `auth`; the API's `cfg` and `sys_config.get()` answer with that user's configuration; threads carry it); runs, activity and the live feed filtered by user; devices by user; routines and REM (consolidation, dreams, thoughts) for every user, Aurora's self-review, repairs and social report the admin's | ✅ the crossing test through the real API: guest never sees boss's activity, settings, routines, uploads, approvals, history, documents, runs, devices (16 checks, boss sees each); 7 routes without authentication, all public by design |
| login (U5): name, password, the Authenticator's code; the first login enrols it (QR); my account (password, Authenticator); the admin's Users page (create, reset password, reset code, delete with the list); multi only after the admin has a password and a code | ✅ tests; live: a temporary user created, answered, crossed both ways, deleted without traces (M80) |
| uploads, documents, pictures, projects, notes | |
| routines, approvals, push, react | |
| settings per user (owner, 2026-10-03): plugins are everyone's; the 49 personal settings (`"scope": "user"`: accounts, tokens, place, name) in `usr/<name>/.env` (600); the migration moves them from the system's .env into the admin's, the rollback back; the Settings page writes a user's own to their .env, the machine's only for the admin; a plugin runs with its user's settings and folders | ✅ tests (same plugin, each user's token); live: settings and cinema unchanged |
| the diary plugin reads the reflections by a fixed path: to its user's | |
| the crossing test on every API route | |
| the migration, by the owner (plan: 103 files, 38.8 MB; papers absent) | ✅ done 2026-10-03, verified (M77) |

| Area | Change |
|---|---|
| auth | `request.state.user` from the device (cookie) or the API key (= admin); every route gets its user |
| memory | `VaultReader`/`VaultWriter`/index of the `memory` section rooted at the user's folder; REM (consolidation, reflections, dreams) per user, private, shareable item by item |
| library | a user's documents private by default (`owner`), shareable with users (`shared_with`); the search filters by them |
| chat, runs, activity | runs and their trace carry `user`; lists filtered by it |
| files | uploads, documents, projects, notes, pictures under the user's folder; `doc_preview.resolve` checks the owner |
| routines, approvals, push | per user; external plugins and code changes: admin only (or granted) |
| settings | admin: all; user: a small whitelist (language, voice, theme, notifications) stored per user |
Tests: a matrix "user B asks every API route for user A's things" → 403/404 everywhere (the smoke suite of the
89 routes, ROADMAP "depth" 3, becomes this). Measure: 0 crossings; single-user mode behaves as today (pool30, tests).

### The mode and the installer ✅ (2026-10-03)
`AURORA_USER_MODE` (⚙️ Settings → Users) with its explanation; `sys_users_mode.switch`: to multi only on the per-user
layout and once the login exists (`MULTI_READY`, U5), to single only after the list of the users to delete and a
confirmation. The installer asks single or multi, says it is reversible, and starts a new installation directly on
the per-user layout (`sys_users_migrate.py migrate --fresh`: only when there is nothing to move).

### U4 — Ceiling of users
Load test: 1, 2, 4, 8 concurrent questions; time to the first word and to the answer, VRAM per llama.cpp slot.
Ceiling = concurrent users with first word ≤ a threshold chosen with the owner (calculated before set: law 2).
The installer shows it and writes `AURORA_USERS_MAX`. Measure: an M-number on this machine.

### U5 — The faces
Login page (name, password, 6-digit code); TOTP enrolment with a QR code (a vendored QR library, no CDN: CSP);
Users page for the admin (create, reset password, reset TOTP, remove with the purge listing); the installer asks
single or multi; manual tests N17+ (phone and PC, two users, switching modes both ways).

### U6 — Folders protected by the system (owner, 2026-10-03) — decided 5 Oct; stage 1 built 28 Oct: the services' own account (sys_service_account.py), tried on the Ubuntu VM; per-user system accounts not built
The owner wants only an admin (and Aurora) to browse the users' folders. Proposal: Aurora's services run as a
dedicated system account `aurora` (no login), owner of `usr/` and of every `usr/<name>/` (mode 0750, group
`aurora-admins`, whose members are the admins' system accounts): other accounts of the machine see nothing; people
use Aurora through the WebUI, so they need no system account. Creating a system account per Aurora user is needed
only if users must also reach their folder outside Aurora (a network share): to decide. Today the services run as
the owner's own account: the change of service account is an installer step with sudo, done once.

### Order and size (estimated, not measured)
U2 → U3 → U4 → U5; U3 is the largest (every module with personal data). Each phase is published on its own,
signed by the owner where it touches protected files (plg_host, sys_approvals).

