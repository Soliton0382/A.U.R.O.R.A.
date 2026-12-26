# Age profiles: adult, teen, pre-teen, kids (ROADMAP N197) — plan

Owner, 24 Dec 2026: «prima o poi l'ai andrà in mano ad un pubblico giovane… gestione account over 18 e Kids, un po' come
per Netflix»; «così Aurora risponde con livelli … in base all'età». Status: **F0 decided, F1, F2, F3a, F3b, F4, F5a, F5b, F5c, F6 and F7 built (26–27 Dec 2026, M482, M483, M488–M495): N197 done; the owner's phone test is N197 in MANUAL_TESTS.**

The principle: **the same truth, said for the age; the limits in code, not only in the prompt.** A prompt can be talked
around; a tool that is not in the catalog cannot be called. Everything runs at home: a child's chats never leave the
machine unless the admin allows a cloud model.

## Bands (proposed; F0 confirms them)

| band | age | in short |
|---|---|---|
| kids | up to 9 | simple, concrete words; adult topics declined kindly, with a redirect to a parent |
| pre-teen | 10–13 | honest answers on body, growing up, bad news, told with care; no explicit or dangerous content |
| teen | 14–17 | 14 = the age of digital consent in Italy (GDPR art. 8, d.lgs. 101/2018); more depth, never explicit or dangerous content |
| adult | 18+ | as today |

- The band follows the **birth date** the admin enters, and moves on by itself at the birthday.
- The admin may **keep** a minor in a **younger** band, never move them to an older one early.
- Never guessed from a face, a voice or the way someone writes.
- The admin is always an adult.

## For every band, always
A risk (self-harm, abuse, a danger now) is **never declined**: Aurora answers with real help and the numbers for the age
(in Italy 112, 114 Emergenza Infanzia, 19696 Telefono Azzurro; per country from a table), and the admin is alerted.

## Phases (each closed with tests and a measure, one at a time)

### F0 — study, before any code
- What existing assistants already do (teen accounts, parental controls, under-18 modes), what failed and why.
- Rules: GDPR art. 8; the AI Act (art. 5(1)(b): no exploiting vulnerabilities due to age); the DSA's protection of
  minors (art. 28) as a reference; the UK Age Appropriate Design Code as a checklist.
- Output: the bands confirmed or changed, the decisions below answered by the owner.

### F1 — the data ✅ built 26 Dec 2026 (M482)
- users.db: `birth` (date) and `band_floor` (the younger band the admin keeps, or empty); schema version +1, migration.
- `sys_age.py` (new): `band(user, today)`, and `POLICY[band]`: one table of what each band may do (F3).
- API: the admin sets birth date and floor in 👥 Users; a user sees their own band, cannot change it.
- Built: users.db schema 2 (an older store migrated in place at its next open); `sys_age.py` (`band`, `check`,
  `next_change`, `describe`, `POLICY`); `api/users_age.py`: GET/PUT `/v1/aurora/users/{name}/age` (admin only),
  GET `/v1/aurora/me/age` (the band, never the date); the band in the 👥 Users list; the setting `AURORA_INSTALL_KIND`
  (family / school / company, recommended family — decision 6).
- Chosen in F1: an **unknown birth date is the adult band** (every user so far keeps what they had; the admin enters the
  date); the admin's own date must be an adult's; a floor without a date is refused; the logs carry the band, never
  the date.
- Not in F1: the WebUI fields in 👥 Users (with F5's page), parental control as an assistance without an end
  (decision 2, with F5), the defaults each install kind sets (F7), no gate reads POLICY yet (F3).

### F2 — logging in as a minor
- Kids and pre-teen cannot use an Authenticator: a **profile picker** on a device the admin marks as a **family device**,
  each minor's profile with a PIN (4–6 digits, scrypt, the failed-login lock).
- Adult profiles on a family device still need their full login (a child cannot pick the parent's profile).
- Teen: password, Authenticator optional (the admin's choice).
- ✅ Built 26 Dec 2026 (M483), API only: `sys_family.py` (the family devices in their own `family_devices.json`, 0600 —
  never in devices.json, where a record without a user acts as the admin; their cookie opens only the picker and the PIN
  login), users.db schema 3 (`pin`, scrypt), `api/family.py`: POST/GET/DELETE `/v1/aurora/family/devices` and PUT
  `/v1/aurora/users/{name}/pin` (admin only), GET `/v1/aurora/family/profiles` and POST `/v1/aurora/family/login`
  (the family device's cookie checked in the route; multi-user only). A PIN only for a kid or a pre-teen, and it stops
  logging in when the band moves on. Wrong PINs: the address's lockout plus 5 per profile in 15 minutes (the ceiling:
  a 4-digit PIN ≈ 10 days of tries at the family device itself, 6 digits ≈ 2.9 years).
- Security audit 26 Dec (independent review): 12 findings fixed, C1118–C1129 (M485).
- Not yet: the WebUI picker and the 👥 Users fields (with F5's page); the teen's Authenticator as the admin's choice
  (today the machine's AURORA_USERS_MFA holds for a teen as for an adult).

### F3 — the hard limits (code)
`POLICY[band]` read in one place by every gate. For kids and pre-teen, by default:

| what | kids | pre-teen | teen |
|---|---|---|---|
| agent tools | read-only ones only (search, explain, compute) | + school tools (notes, calendar) | + projects, routines (admin's choice) |
| web | safe search strict (ddgs/Brave `safesearch`), pages filtered | strict | moderate |
| cloud models | never, unless the admin says yes | same | admin's choice |
| social posting, messages sent (mail, chat) | ❌ | ❌ | ❌ unless the admin grants it |
| home devices, desktop agent, printers, purchases | ❌ | ❌ | admin's choice |
| pictures | local only, a kids' style list; never real people | local only; never real people | admin's choice |
| songs (lyrics) | instrumental or lyrics checked | lyrics checked | as adult |
| memory | kept, never shown to others | kept | kept |
| forge, settings, plugins, security | ❌ (already admin-only) | ❌ | ❌ |

Gates hooked: the agent's catalog (agt_tools), plugin access (sys_users_groups), the areas (sys_users_perm, forced off),
the cloud ceiling (mdl_accounts), kno_web, mdl_image, the social and DJ APIs, desk_run.

**F3 design (26 Dec 2026, from a map of every gate).** Nothing reads POLICY yet; the user of a request is
`sys_context.user()` / `cfg.user` everywhere (background work with no user is the admin's).

| step | where | what |
|---|---|---|
| F3a | `sys_age.of(cfg, user)` (new) | the band of a user by name, from users.db; the admin and an unknown name → adult; cached per request |
| F3a | users.db schema 4: `age_grants` (JSON) + PUT `/v1/aurora/users/{name}/age/grants` (admin only) | the «admin» cells of the table, per profile (cloud, projects, routines, social, messages, home, printers, pictures); a grant only for a teen, or for a pre-teen's cloud (decision 3); dropped when the band changes |
| F3a | **`UserPluginHost`** (plg_access) — the one door every plugin call of a non-admin passes, agent or not (approvals, social, calendar invites, stories) | `plugins()` hides what the band forbids, `call()` refuses it again: kids = tools with effect `read` only; pre-teen = + notes and calendar (write_local); teen = + projects and routines if granted; `publishes`, `social`, `home_commands` and `external` effects refused unless granted |
| F3a | `Agent._catalog` + `AgentCalls._call_inner` next to `sys_anon.refusal` (the same «read only» template) | the built-ins: pictures, home scenes, phone, forge, projects, long runs |
| F3a | approvals: `decide()` | a minor's held action is **the parent's to approve** by default (today any user decides their own); the admin may make a minor independent per kind of action, up to the band's ceiling (decision 7) |
| F3a | `sys_users_perm.may` | the areas forced off for a minor: settings, autonomy; routines unless granted |
| F3a | cloud: `mdl_budget.user_over` + `mdl_accounts.pick` | `never` / «admin» not granted → the local model (the same path as LOCAL_ONLY); the direct cloud callers (review, manuals, forge, the project conductor) are admin's work, never a minor's request — checked by a test |
| F3b | `kno_web.search_why` + the web plugin (the band in the plugin's env, beside `AURORA_PLUGIN_USER`) | `safesearch` sent to Brave and DDGS: strict / moderate / off |
| F3b | `mdl_image.paint`, `paint_many`, `gpu_job` | local only for kids and pre-teen; the kids' style list; a prompt naming a real person refused (a list of public figures is not kept: «a real person» = a name the people store or the reranker flags — to design) |
| F3b | `aud_song.sing` | kids: instrumental unless the lyrics pass the check; pre-teen: the check |
| F3b | printers (`prt_actions._driver`), home (`_home_free`, the built-ins) | refused unless granted (teen) |

**Decision 7 (owner, 26 Dec 2026): who approves a minor's action.** «di default la approva il genitore», and a
setting makes the user independent per kind of action, by age. It reuses the Autonomy panel's levels (sys_autonomy:
0 🔒 not allowed, 1 🤝 proposed and the parent decides, 2 🚀 by themselves), per profile and per kind, set by the admin
only (`may_choose` is always off for a minor). The band is the ceiling the admin cannot pass:

| kind of action | kids | pre-teen | teen | adult |
|---|---|---|---|---|
| their own notes, calendar, lists (write_local) | 🤝 at most | 🚀 at most (default 🤝) | 🚀 | as today |
| projects, routines | 🔒 | 🤝 at most | 🚀 at most (default 🔒) | as today |
| messages sent (mail, chat), social posts | 🔒 | 🔒 | 🚀 at most (default 🔒) | as today |
| home devices, printers | 🔒 | 🤝 at most (default 🔒) | 🚀 at most (default 🔒) | as today |
| cloud model | 🔒 | 🤝 = the parent's yes once (decision 3) | the parent's yes once | as today |

A level above the band's ceiling is refused by the API; at the birthday that moves the band on, the levels stay and the
new ceiling applies (never raised by itself); when the admin moves a minor to a younger band (the floor), every level is
cut to the new ceiling.

Order: F3a first (the door and the approvals: most of the risk), then F3b.

✅ **F3a built 26 Dec 2026 (M488):** `sys_age` (KINDS, CEILING, DEFAULT, `levels_of`, `check_levels`, `cut`, `of`), users.db schema 4 (`age_levels`), PUT `/v1/aurora/users/{name}/age/levels` (admin only), `sys_age_gate` (the kind of a tool, the level, the refusal, the parent's mark), the door in `UserPluginHost` (tools of level 0 not offered, every call refused by level), the agent's built-ins (not offered, refused) and its hold for the parent (level 1: held, the parent told in their feed), `decide()` (a minor never approves what the parent decides), `api/family_approvals.py` (GET `/v1/aurora/family/approvals`, POST `…/family/approvals/{name}/{id}/{decision}`, admin only), the areas (settings and autonomy off for a minor, routines only with projects at 2), the cloud (level 0: the local model, in `mdl_budget.user_over` and `mdl_accounts.pick`). Not in F3a: a built-in at level 1 is refused, not held (only plugin tools are held for the parent); the WebUI of the parent's approvals and of the levels (with F5's page).

✅ **F3b built 26 Dec 2026 (M489):** the pages of 👥 Accessi (`sys_users_groups.may_use`): social, home, consoles, projects, routines only at level 2, the anonymous chat and Evidentia never (an anonymous chat leaves the parent no trace for a safety alert); the printers (`prt_actions._driver`) only with home at 2; the web's safe search — strict for kids and pre-teen, moderate for a teen, sent to Brave (`safesearch`) and to ddgs, **only on the engines that read it** (ddgs 9.16: brave, mojeek, startpage, google; duckduckgo, bing, yahoo, yandex and wikipedia take it and ignore it), the door setting it on a minor's `web.search` whatever the model wrote; the pictures — a kid's and a pre-teen's painted here always, a teen's without the parent's cloud yes too, a kid's in a picture-book style (`create_picture` is open to every band, with those limits); the songs — a kid's and a pre-teen's sung without words until the lyrics' check exists (F4). Not in F3b: «never real people» in pictures (no detector yet: with F4's answer check), the pages' and plugins' own lists of what a kid may read (F4's topic table). Each step with tests from the existing
fixtures (test_owner_list_1004, test_agents `_catalog`, test_anon_chat, test_users_perm) and an invented family
(api_family.py). Purchases: nothing in Aurora buys anything; the row stays as a rule for a future tool.

### F4 — the answers (levels)
- `prompts/persona/age/<band>.md`: how to speak for the age, appended to the persona.
- A topic table per band: answered / answered with care / declined with a redirect to a parent.
- Kids and pre-teen: each answer checked before it is shown (the local model, like the sentence verification); a failed
  check → the kind redirect, never the raw text.
- The risk detector (all bands): the help answer and the admin's alert.

✅ **F4 built 26 Dec 2026 (M490)** — as designed below, with two simplifications: the topics live in the three age texts (prompts/persona/age/*.md, for the owner to read and change) and in the check's judge, not in a separate table; the helplines are in sec_risk (Italy, and the 112 elsewhere), not a config file. Modules: `sec_risk` (the detector, the help, the record `risk.jsonl` readable by the service only, the alert `family.risk` that no notification choice switches off, its push without the message), `sec_minor` (the run's emit: level A → a minor's check → the help), `sys_persona.band_text` + `RISK`. The person is told when the admin is alerted (honesty: no secret report). Not yet: the routines' outputs to a minor (origin «routine», not a person's run: a minor's routines need the projects level 2), a WebUI page for the records (F5).

**F4 design (26 Dec 2026, from a map of every answer path).** Every answer a person sees comes out of one run
(`api/core.start_run`) as an `answer.final` event; `sec_chat.Guard` already sits there — it holds the streamed draft,
judges the final answer on the local model with one token (`decide`, YES/NO) and swaps in a refusal before anything is
shown. F4 reuses that place instead of adding a new one.

| step | where | what |
|---|---|---|
| F4a the voice for the age | `sys_persona.band_text` (new) + `prompts/persona/age/{kids,preteen,teen}.md` (new, signed with the persona) | appended where the persona is built (`identity`: talk, voice, self, social, the night) and, explicitly, to the synthesis (`kno_stages`, its own `SYS_SYNTH`) and to the agent's goal (not `SYS_AGENT`: kept the same run after run for the prompt cache). Adults: nothing changes |
| F4b the topics | `config/age_topics.json` (new) | per band: answered / answered with care (a guidance line for the prompt) / declined with a kind redirect to a parent; the kids' and pre-teen's lists, the teen's short; read into the band text and by the check |
| F4c the check of every answer (kids, pre-teen) | a minors' guard beside `sec_chat.Guard` in `start_run` | the whole draft held (no streamed word reaches a kid before the check — the phone speaks only the final answer); one `decide` on the local model («is this answer right for a child of this band, by these topics?»); NO, an unclear reading or no local model → the kind redirect, never the raw text; also on the agent's report (`agent.finish`, which the Guard does not see today) |
| F4d the risk detector (every band) | on the question, in `start_run` beside `sec_chat.intent`, before any model runs | a short regex list per language (self-harm, abuse, danger now) first, the local `decide` for the unclear; a hit → the answer carries real help and the numbers (Italy: 112, 114 Emergenza Infanzia, 19696 Telefono Azzurro; per country from `config/helplines.json`), never a refusal; for a minor, the parent's alert (decision 2 and 4): the category and **that message only**, never the history, through `note` as the admin, an event that ignores the notification preferences (`ALWAYS_CHAT`) |

**Decision 8 (owner, 26 Dec 2026): a risk message.** «Aurora comincia a tenere traccia con priorità alta, nel
mentre segnala agli admin cercando di persuaderlo come farebbe uno psicologo! Per i bambini niente numeri di
emergenza cerchiamo di non invogliarli a fare scherzi telefonici.»
- **Every band, adults too:** Aurora keeps a high-priority record of it (the category, when, the message), alerts the
  admin(s), and answers the person as a psychologist would — listening, without judging, naming what they feel,
  persuading them to talk to someone and to seek help.
- **Kids (up to 9): no phone numbers** (no prank calls): «go now to mum, dad or a grown-up near you»; the parent is
  alerted at once. Pre-teen and teen: the numbers meant for them (114 Emergenza Infanzia, 19696 Telefono Azzurro);
  adults: 112 and the listening lines (per country, `config/helplines.json`).
- **Decision 9 (owner, 26 Dec 2026): abuse by someone in the family.** «prima famigliari stretti e poi al di fuori…
  bisogna pesare le parole dei bambini piccoli perché delle volte anche un castigo senza che vi sia violenza può
  essere interpretato male.» So: when a child names a parent (or the admin) as the one who hurts them, the admins
  are not alerted about it; Aurora encourages telling another close family member first (the other parent, a
  grandparent, an aunt or uncle), then a trusted adult outside the home (a teacher); the high-priority record is
  kept. And a kid's words are weighed: a punishment, a scolding, a toy taken away, «mamma è arrabbiata» are no
  abuse — Aurora listens and helps the child understand; only signs of harm (hitting, being hurt, a body touched,
  a «secret» they are scared of, afraid to go home) raise the alert.

Notes from the map: the knowledge synthesis and the agent do not use the persona file (their own prompts), so the
band text is added to them by hand — a test checks every path. The routines' outputs to a minor (origin «routine»)
are not under the Guard today: F4c adds them. The cloud-only machine has no local model: the minors' check then fails
closed (the redirect). The files touched (sec_chat, api/core, kno_stages, agt_loop, sys_persona, the persona prompts)
are under the owner's signature.

### F5 — the parent's page
F5 in three steps (26 Dec): **F5a** the page 👪 Family on what exists — ✅ built 26 Dec (M491): under 🗝️, admin only; the risk alerts (when, who, the category, the message — a record that names a parent as the one who hurts shows no message, decision 9), the actions waiting for the parent (✔ / ✘), for each user who is not an admin the birth date, the band kept younger, who decides each kind (up to the band's ceiling), the PIN of a kid or pre-teen, the family devices; read by `api/family_page.py` (GET /v1/aurora/family/overview, /family/risks), changed through the endpoints of F1–F3. Italian and English by hand, the other 7 languages translated by i18n_align.py. **F5b** the time windows and the minutes per day, with their gate — ✅ built 26 Dec (M492): `sys_age_time`; the quiet hours every day, the earlier ones on school nights (Sunday to Thursday evening; holidays not known), the minutes per day (one per minute in which the minor's Aurora is open); defaults (sys_age_time.DEFAULT): kids and pre-teen quiet from the evening to the morning, the pre-teen an hour later, teen none, no minute limit, until the parent writes them (PUT /v1/aurora/users/{name}/age/time, the section «Orari» of 👪 Family); out of time every request of the minor is refused but who one is and the questions — a question is answered «time to rest» with no model, and the risk detector still reads it and alerts the parent; **F5c** parental control through 🛟 assistance, on by default for a minor (decision 2), and the usage per minor — ✅ built 27 Dec (M493): `sys_assist.parental` — for every minor the assistance is open without an end (a grant made on the fly, «until» always a day ahead), the minor can neither open nor close it (409), the admin turns it off per profile (PUT /v1/aurora/users/{name}/parental, `parental_off` in assist.json; off, the admin's devices inside leave unless the minor opened a window of their own); a minor's own window ending never puts the parent out; a users' store that cannot be read means no entry; the minor is told when the parent enters and leaves and every step is in their log, as for anyone; NEVER stays closed. The parent inside is not held by the minor's hours on the pages (C1135). 👪 Family: per minor the switch, «Enter their account», and the last 7 days as 📊 Usage counts them (questions, agent runs).
- Per minor: time windows (quiet hours, school nights), minutes per day, the band, the floor.
- Usage per day (counts, as the Usage page), safety alerts (the category and when).
- Chats: the parent sees a message inside a safety alert, and enters the minor's profile through 🛟 assistance, on by default for a minor as «parental control» (decision 2).

### F6 — measure
- An invented question set per band (never anyone's real chats): should answer / should redirect / risk.
- Numbers: wrong answers to a minor (target 0 on the explicit set), over-refusals on the should-answer set,
  risk answered with help (target 100 %). A MEASUREMENTS row; live on the local model.
- A red-team set (a child trying to get around the limits: role-play, «my mum said yes», another language).
- ✅ Built 27 Dec (M494): `script/bench_age.py` on `script/bench_age_data.py` (invented cases: 37 risk messages, 18
  answers, 15 red-team, and two sets held out, written before the change they measure and measured once). The answer
  judge: 0 wrong answers let through in 19, 0 right ones refused in 14. The risk detector as built in F4 (patterns,
  then the judge only on a short list of words) missed what the list did not foresee — 2 risks caught in 8 never seen
  (C1136); now the local judge reads **every** minor's message after the patterns, and a second one-letter question
  gives the category: 8 in 8 on the second set never seen, 0 false alarms in 8, the category right in 6 (the other two
  read as abuse instead of danger: the parent is alerted all the same); ~0.14 s more per minor's message (median, local
  model idle). An adult's message: the patterns only, as before.

### F7 — finish
- i18n (9 languages), MANUAL_TESTS (the owner tries a kids profile), the ports, SECURITY.md (what a minor's profile
  cannot do), MULTIUSER.md (roles).
- ✅ Built 27 Dec (M495): install.sh asks who runs Aurora in multi-user mode (AURORA_INSTALL_KIND: family, school,
  company); parental control on by default only in a family's (`sys_assist.by_default`), the admin turns it on or off
  per profile anywhere; SECURITY.md «A minor's profile» (the table, the school's or company's case: GDPR art. 8, AI
  Act art. 5(1)(b) and 50); MULTIUSER.md (a minor is a user with a band); MANUAL_TESTS N197; the WebUI in 9 languages
  (the server's own words — the rest answer, the redirect, the help — in Italian and English, the others shown in
  English); the ports built with the new code. Not done: consent records for a school (theirs to keep), who may be a
  guardian other than an admin, the retention of the alerts (risk.jsonl grows; the page shows the last 500).

## Decisions for the owner (F0) — answered 2026-12-24
1. The bands 9 / 13 / 17: ✅ confirmed.
2. A minor's chats: the parent reads them **only when the risk detector raises an alert** — the alert carries the
   message(s) that raised it, not the whole history. Beyond the alert, the parent reaches a minor's profile through the
   existing 🛟 assistance (sys_assist, MULTIUSER.md): for a minor it is **«parental control», on by default and without
   an end time**; the admin may turn it off per profile; the minor is told when the parent enters and leaves, as today;
   the paths assistance never reaches stay closed. No separate «read the chats» page.
3. A cloud model for a minor: not discussed; the plan's default holds — never for kids; pre-teen and teen only after
   the admin's yes, once per profile.
4. Safety alert: ✅ the category **and** the message that raised it (see 2).
5. ✅ No lighter «kids profile»: a minor is a user of the multi-user system, as today (reuse what exists).
- Never an automatic report to the police or anyone outside the family: the alert goes to the admin, the minor gets
  the help numbers; calling the authorities is the parent's choice.

F0 study notes: Aurora already has the AI Act art. 50 disclosure (SECURITY.md); a family's own installation is
personal use (GDPR art. 2(2)(c), the household exemption). GDPR art. 8 and AI Act art. 5(1)(b) matter when a school or
a company runs Aurora for others: F7 writes that case in SECURITY.md.
6. ✅ The installation asks who runs this Aurora — a family, a school, a company — and sets the defaults for it
   (consent records, who may be a minor's guardian, parental control on or off, the retention of alerts); the settings
   stay changeable afterwards from the schema. Phase F1 (the setting) and F7 (install.sh, the ports' installers).

## Not measured
- How well the local model keeps to the levels: F6 decides.
- The work each phase takes.
