# Security, privacy, compliance

Measured on 2026-09-30 (not assumed). What is protected, how, and what is not yet.

## In transit

| path | protection | measured |
|---|---|---|
| browser / PWA / Chatbox → Aurora | Caddy, TLS 1.3 only (TLS 1.1 refused), owner's certificate, HSTS 1 year, CSP (self only, no inline script, no framing of Aurora; frames: self, plus the community models site's origin only when set), X-Frame-Options DENY, nosniff, Referrer-Policy | `openssl s_client`, response headers; the WebUI runs under the CSP with 0 violations |
| WebUI authentication | registered device: random token in an HttpOnly, Secure, SameSite=Strict cookie; only its SHA-256 is stored (0600); the API key is used once and never kept by the browser | tests, headless Chrome |
| internal services (api 9700, models 9710, llm 9711, Caddy admin 2019) | bound to 127.0.0.1 only | `ss -ltn` |
| plugins | child processes on pipes (MCP over stdio), never a network port | code |
| telescope PC's camera → Aurora (astro_camera.ps1 + .py, 19 Oct) | the PC only sends (no port opened on it): its agent's POST (OpenCV, the camera's frames as mpjpeg) over Aurora's HTTPS; it installs Python, OpenCV and pygrabber for its user only (winget, pip) in a folder of its own with a camera key in X-Aurora-Camera — made by the person, given once, kept only as its SHA-256 with its person, one a person (a new one replaces it); it may only tell the PC's cameras and send frames, never read Aurora; a wrong key is a 401 that never counts toward the login lockout; frames in memory only, never written | test_ast_camrelay (a real ffmpeg sending; no key, 401) |
| outgoing: arXiv, Telegram, Facebook, GitHub, Mastodon, Open-Meteo, RDAP, AbuseIPDB, Brave | HTTPS only (arXiv moved from HTTP on 2026-09-30) | scan of every URL in the code |
| outgoing: the source audit (N206) → Crossref, DataCite, OpenAlex, arXiv | HTTPS only; only identifiers (DOI, arXiv id) and, for the heuristic erratum search, the cited work's title as Crossref returned it — never the project's text; User-Agent «Aurora-source-audit/1.0» with no name nor address; a timeout on every call, a pause per host, a week's cache; nothing at all for a «riservato» project (or a run touching one); the brick/context reading on the local model, the cloud (masked) only for a text too long for the local window and never for a «local» or «riservato» project | tests/test_n206_sources_audit.py (network mocked) |
| outgoing email | IMAP over TLS (993), SMTP over TLS (465) or STARTTLS (587): no clear-text fallback | code |
| web plugin | refuses local and private addresses, also through public DNS names that point to them | live: 192.168.x, localhost, 127.0.0.1.nip.io refused |
| firewall syslog (inbound) | UDP from the allowed addresses only (AURORA_SENTINEL_ALLOW), default 127.0.0.1; one datagram one line (control characters escaped), new sources and incidents capped, a flood told (C566). UDP's sender can be forged on the LAN: the caps bound it, they do not stop it — TLS syslog to a relay on loopback, or anti-spoofing on the switch, would | test, `test_c566_sentinel.py` |
| outgoing to cloud models | **always masked** (no setting turns it off since 2026-10-05): addresses, e-mails, phones, IBANs, cards, keys and tokens, the .env's secrets, the users' names and private words, key=value fields naming people or devices; and private keys, JWTs, a password in a link, the Italian tax code, VAT, car plates, street addresses, any value said by its name (password, PIN, tax code, passport, identity card, driving licence, health card, date of birth). The owner's name is put in before masking (C132). Pictures cannot be masked (warned) | `test_mask.py`, `test_cloud.py` (every provider wrapped) |
| from away: Cloudflare One (plugin cloudflare, optional) | WARP private network: cloudflared connects out, no port opened; only this computer's /32 (and the home DNS) routed and carried by WARP; the same name and certificate as at home, then Caddy and the device login as above. Through the tunnel every remote device has this computer's address: the lockout still counts it, the host firewall never blocks it (C180) | tests on a fake account; live not yet (N107) |
| health data | never sent to a cloud model: the private plugin answers only to the local one | `test_health.py` |

Not end-to-end encrypted by the platforms themselves: Telegram bot chats and Facebook posts are
encrypted to the platform (HTTPS) but readable by it; that is how those platforms work.

## At rest

| data | protection | state |
|---|---|---|
| `.env` and `.env.proposed` (keys, tokens) | mode 0600, kept at every write and restored at every start | was 0644 until 2026-09-30 (C30) |
| device tokens, approvals, TLS private key | 0600 | measured |
| a user's memory (STM, LTM: turns, session memories, thoughts, dreams, reviews, a chat's attached documents) | text, title and extra of every row AES-256-GCM with the user's «memory» key, the sid and the column bound to it; the vectors AES-CTR with their own key, no HNSW graph; the memory of before sealed at the start, the files' old pages emptied (VACUUM) — N64, 29 Oct | `test_memory_sealed.py`, `test_memory_seal_migration.py`; plain for the queries: dates, kind, STM/LTM, the source id (a kind and an id) |
| the traces (api, agent, search, approvals) | a chat's text in them sealed with the run's user's key (an approval's title too; its log line keeps the id only); the drafts not written; another user's lines never read back | `test_sys_log.py`, `test_n64_logs.py`, `test_seal_more.py`; the traces of before stay until their 30 days pass |
| a user's routines, ideas and projects' state (routines.json, ideas.json; projects/<p>/plan.json, conduct.jsonl, reports.jsonl) | AES-256-GCM with the user's «state» key, the file's name (a JSON file) or the project's file (each JSONL line) bound to it; a file or line of before read as it is, sealed at its next write | `test_seal_more.py`; the routines plugin, caged without the state key, says the file is sealed instead of listing it |
| a picture or a video a user asked for in their chat, a user's spending, the plugins' shadow | sealed with the user's key: the picture or video in the uploads (private, the painter's plain copy removed; a user's story video without its folder of topic and scenes), served by ranges as a plain file (a player seeks); the spending's what and payment with its own key «expenses» (day, amount and category plain for the month's sums); the shadow's key an HMAC with the user's key (a guessed argument is not confirmed from the file); the routines with their own key «routines», the one the routines plugin's cage gets; Aurora's own pictures and stories (the social plugins post them) and the dreams' paintings plain | `test_seal_status.py`, `test_plugins_cinema_expenses.py`, `test_seal_more.py` |
| the knowledge (harvested papers), its indexes, the deductions, the synapses | file permissions of the services' account: public papers, not encrypted (owner, 29 Oct) | the disk is ext4 without LUKS |
| the users' keys | each wrapped by Aurora's own key (sys_keyring): a key file alone opens nothing | `test_keyring.py` |
| the firewall's API (its password, its answers) | with the CA check off (a firewall's own certificate), the certificate seen at the owner's «Collega» is pinned and every later call trusts it only: another one fails the handshake before the password is sent (C567) | `test_tlspin.py` |
| the cloud providers' keys (cloud_accounts.json) | AES-256-GCM with Aurora's «state» key (sys_seal), 0600; a file of before sealed at its next write (C563) | `test_cloud_accounts.py` |
| the logs | every line passes sys_log.hide_secrets: an address's login and a bearer token blanked, also inside a traceback (C502) | `test_log_secrets.py` |
| Aurora's own key | a systemd credential bound to this machine (host+tpm2 with no PCR when systemd finds a TPM 2.0 in full working order — the installer checks it and adds its missing libraries; the host key alone otherwise; a key sealed before the TPM worked is sealed again at the next install; /etc/credstore.encrypted, root's), opened by systemd for her services only in /run/credentials (hidden from the plugins' cage); a file of the services' account (0600) until the installer seals it, and on the Mac and Windows ports; its recovery copy sealed with the backup's key | `test_keyring.py`; root on the running machine can still reach it |
| the recovery code of Aurora's key | sys_key_recovery: her key sealed with a code of 25 characters (about 124 bits) — Argon2id 64 MiB × 3 then AES-256-GCM, the parameters bound to the file — in keys/aurora.recovery, which the backup carries; the code shown once (⚙️ System → 🔑 Keys and recovery, the admin's), written nowhere; a new code retires the old | `test_key_recovery.py`; the code and a recovery file open her key, as the backup's key and the escrow do |
| an installation's own ciphers | the backup's frames may pass through a layer of the installation's own before AES-256-GCM (aurora.local.backup_layer), and the recovery code may be sealed by its own cipher (aurora.local.recovery_cipher); the published Aurora has neither: AES-256-GCM and Argon2id alone. A file says by its first bytes which made it; one made by a cipher not here is refused by name, never read as damaged. Since 3 Dec 2026 (C841–C846) the backup's frames are format 2: one AES key per file (HKDF of a random file id), each file bound to its kind and name (a renamed snapshot or a blob read as a snapshot is refused), a frame's length checked before it is read, a restored file named only once checked; the layer's code on the backup folder carries an HMAC from the backup's key, checked by the published code before it is copied (`svc_backup.py layer`), and its native helpers load only from root's signed copy | `test_backup_layer.py`, `test_backup_format2.py`, `test_key_recovery.py` |
| health (diet, training, exams) | AES-256-GCM per file, one key per user kept apart (status/users/<name>/keys, 0600), the file's name bound to it; deletion final | `test_health.py`; protects at rest, not against root (the key is on this machine) |
| the doctors' cards (hours, phone, notes) | the same as health: sealed with the user's key (hlt_doctor) | `test_doctor.py` |
| the plugins' cage and the home | bubblewrap: every home (/home, /root, the service's own) a private tmpfs wherever Aurora is installed, Aurora's folder bound again (C204; C548: before, only the service's own HOME); a plugins' folder other than the signed sys/plugins loads nothing (C550); the Mac (sandbox-exec) and Windows (AppContainer) ports give the same contract (cage_plan) | `test_cage_users.py`; the ports' probe on real machines |
| the calendar (appointments, reminders) | the same as health, its own key "calendar" (cal_store); the alerts told are state, not sealed (ids and times, no titles) | `test_calendar.py`; the crossing test |
| the network map (hosts by name, DHCP reservations with MAC addresses, interfaces, routes) | AES-256-GCM, its own key "network" (sec_netmap), the one before kept to say what changed; read only from the firewall's API, never written there; never in the repository | `test_netmap.py`; the owner's map: 363 hosts, 66 reservations (M114) |
| pictures, edits, videos given to a cloud provider (mdl_media) | the words masked like any cloud call; a photo cannot be masked: an edit or a video from a photo leaves only on an installation the owner exempted, else the local model does it; every call counted in "What went out" | `test_media.py` |
| a user's view (multi-user) | the machine's settings, models, incidents, security, harvester, updates, services and the vault's imports answer 403 to a user; a user's settings are only their own (scope user); their chats, memory and files theirs; the vault and the seed's shadow shared | M116 |
| Aurora's own firewall (nftables) | Aurora may run ONE root command, /usr/local/sbin/aurora-nft (sudoers, checked with visudo), and it touches only its own table inet aurora: an address in a timed blocklist, out, the list; never a protected address (AURORA_DEFENCE_PROTECTED), this machine, the firewall | test_security_plus.py; installed by the owner |

Recommendation (the owner's decision: it needs a reinstall or an encrypted home): full-disk
encryption with LUKS, under the application-level sealing above. Its cost: M268 (a retrieval +0.1 ms).

**Who the sealing protects from (N64), said plainly.** Aurora must open a chat to answer it, to consolidate it at
night, to dream: while she works unattended her key is on this machine. The admin's account (in the services' group),
another user, a plugin, a project's code, a NAS copy, a backup: they find only ciphertext. A stolen disk too, but only
with a working TPM and the backup's key not on that disk in plaintext: with the host key alone the secret that
opens her key is on the same disk (C459), and the escrow opened with a backup key left there (C461, closed: sealed the same way). What a stolen disk
still gives: the swap file's pages (C462) and the .env's secrets (C463). Root on the
running machine can ask systemd for the credential or read a service's memory: no design without the user's own
password at every opening stops that (ROADMAP N64, phase 7, optional).

## 🔑 aurora-root: root acts only on what the owner signed (9 Nov 2026)

Aurora's folder is writable by her services' account, because she applies the changes the owner approves. Root
therefore never runs it as it is. Every root step goes through `sudo aurora-root …` (sys/core/script/sys_root.py):
the system's Python (-I, never the .venv) from root's own copy in /usr/local/lib/aurora; every code file (the
installers, the units and the polkit rule included) read once and compared with the owner's Ed25519 signature; what
changed since the last signature listed and signed only on the owner's «s»; an installer run from a copy in root's own
temporary folder. Inside the services' folders root follows no symbolic link (C521, C524). Restarting Aurora from the
WebUI needs no root (polkit, 50-aurora.rules) and is unchanged. The first time, from Aurora's folder:
`sudo /usr/bin/python3 -I sys/core/script/sys_root.py setup`.

What the owner runs is not the services' to write either (C556, 11 Nov 2026): the venv, install.sh, uninstall.sh and
publish.sh have no group write and their folders are sticky, so the services can neither change nor swap them; the
account's and the GPU's root steps run from root's signed copy (`sudo aurora-root account`, `sudo aurora-root nvidia
…`); publish.sh and uninstall.sh first ask `aurora-root verify` (root's copy, no sudo) and run nothing of the folder as
the owner until every file is as he signed it; the owner's Python keeps its own bytecode. The signature covers the
behaviour files too (C558: the locks, pyproject.toml, .github, *.mjs, the config folder, a plugin's sub-folders), and
a restore as root writes only through directory handles that follow no link (C557). Open: a plugin's fetched
programs are checked only when fetched, and install.sh runs the folder's tests before it signs (C579).

After the audit of 12 Nov 2026 (C592): install.sh reaches the account's step through `sudo aurora-root account`, and
that step launches root's own copy of aurora-root, never the folder's; the one-time setup ignores the folder's compiled
files. The list to sign is shown whole, with odd names escaped. C782 (29 Nov): a C helper under sys/core/aurora is signed like the
code (sys/core/**/*.c) and compiled by root from the signed bytes inside root's copy (cc, lib<name>.so beside it); an
unsigned change stops the copy before anything is compiled, and no compiler leaves the Python in its place. C784: root's copy is written by `aurora-root` alone (sys_root.sync_lib); the old signature path no longer replaces it with a partial copy. A unit is installed only if it holds the directives
Aurora's generator writes and no other (no group, no credential, no capability but the one for ports below 1024, no
file opened by root; a root unit only this installation's folder and .env in its environment). Host names and paths
that go into the units and into the script root runs must be plain text, or nothing is written. A restore opens its
stage through no link and gives no file a setuid, setgid or sticky bit; the proposed settings are a new file, never a
link followed; owners and modes are set on open files, not on paths. A path setting cannot hold «..». uninstall.sh
deletes a sealed credential only by its own name in root's folder.

## 🔨 The contract of Aurora's own plugins (9 Nov 2026)

Since C674 (20 Nov 2026): Aurora runs no git on an existing project outside its cage. A project's .git is written by
code Aurora runs, and git reads far more of it than any check vouches for: six independent reviews in a row found a
new way through (C658–C674), so the projects plugin's commit, publish and push tools were removed, with its token.
Commits are made by the user in the project's cage — no network, only its folder writable, so git there has no more
power than the project's own code (the page's «📦 Pubblica», or the terminal) — and publishing goes through a bundle
(data only: no configuration, no hooks) pushed from the user's own computer with the user's own credentials. The
plugins' launcher, plg_launch, is a PROTECTED file (C677). What the paragraph below says of git still holds for the
reading git (in its cage) and for project_create (git on a folder it has just made).

Where the API's unit delegates no cgroup (other machines, runs outside systemd), a caged command has no memory
ceiling as a whole: each process is limited in address space only, and the command's output says so (C702). The disk
guard cannot read the size of a file held only by a mapping or a descriptor in flight; while a cage holds such a
thing, the free space the disk loses counts against its budget (C700). N147 calls a law DISCOVERED only on a table
the owner brought in (an upload, a chat attachment, a clone from the page), recorded as it came in (C697).

Since C591 (audit of 12 Nov): in the projects' folder a forged plugin finds every .git and .venv read-only, and one it
leaves behind is renamed «.git.set-aside-…» when it ends (git runs what a .git's configuration names, pip a .venv's
python: they ran later outside its cage). The API's own git on a project (the Projects page, the live view, the mood)
runs in a cage of its own — no network, the homes, Aurora's folder and her state hidden, the project read-only — and
where no cage starts, with the filters the configuration names switched off; the projects plugin sends its token only
to https://github.com/<owner>/<name>, and not at all when the project's git configuration rewrites addresses or
changes how https is spoken. «env_as» never names what the system, the loader, Python or Aurora read (PATH, LD_…,
PYTHON…, AURORA_…) and bubblewrap is started by its whole path. The certificates' account key and the VPN's folder are
hidden from every cage. The sealed digest of what a plugin fetched lives in Aurora's state, not beside the files, and a
missing one is never recorded at a start (install again). An MCP server's readable places are never inside Aurora's
folder. Left open, said: while a forged plugin is still running, a repository it made in a new folder exists until it
ends — a call of the projects plugin on that very folder in those seconds would read it.

N157 stage 1 (1 Dec): before anything runs on the owner's desktop, root's verifier (desk/verifier.py, protected) checks that Aurora's user asks for a procedure byte-identical to the one the owner signed, of a class that stays on the computer, with values in their limits (no option-like «-», no control character, no look-alike letters, paths only under the allowed folders, never hidden files, ~/.config, autostart, .desktop or links); what is not on the owner's signed trust list needs the owner's yes on the phone: a summary signed by the verifier, answered by a signature of the phone's own key, valid once, for that summary, within 120 s. No key is sent yet (stage 2).

Since N175 (1 Dec): the forge may also improve one tool of a plugin that exists. Only that function is rewritten (checked by code: the same tools, the other tools and the rest of the file unchanged, the manifest and settings untouched, no new import that runs programs or opens sockets, no new eval/exec/open), the copy starts in the cage with no public host, and nothing is applied without the owner's yes, whatever the forge's mode; the bytes approved are the bytes applied (digest), the old version kept to go back. An owner's signed plugin changed this way stays off until the owner signs again: a plugin is the owner's and signed, or Aurora's under its contract, never a third kind. The module is protected (agt_forge_update).

Since C966 (4 Dec): the tests of a self-repair sandbox (code the agent wrote, not reviewed yet) run in the projects' cage (prj_run: no network, PID, IPC or user namespace of the host, every home, /run and Aurora's folder hidden — no .env, no keys, no state —, the sandbox read only, an empty scratch folder to write in, prj_run_box's limits) started by Aurora's own process at the first level, as the proposal (agt_loop_make._propose) and the application (agt_change.apply) already did. Since 9 Nov (C420, C562, C590) the agent's own `self.run_tests` started that cage from inside the self plugin's cage; where AppArmor restricts unprivileged user namespaces (Ubuntu's default: children of bwrap run as `unpriv_bwrap`, no capabilities) the nested bwrap was refused and the agent never proposed a repair. Nothing ran uncaged meanwhile: it failed closed. Left as they were, and why (docs/local/C966_selfrepair_cage.md): AppArmor untouched (a profile attaches to a program, not a plugin: allowing nesting for one plugin would need root and would risk all of them), and the suite never run inside the plugin's own cage (the sandbox writable there, the MCP pipes in the same PID namespace). The cage shows sys/evidentia and sys/deploy too, read only (C967); the services' unit keeps `RestrictSUIDSGID=yes` inside every cage it starts, and the tests' copies of the tree's setgid folders drop the bit there instead of failing (C971, the tests' conftest only).

A plugin Aurora writes herself (the forge, manifest «forged») is held by its cage at every start, whatever its
manifest says: it writes at most in the projects' folder; it reads only its own settings (AURORA_<NAME>_…), never
another plugin's secret or a sealed store's key; it never commands the house's devices by itself; it has no network of
its own — a proxy of its own (plg_netproxy) lets it reach only the address the owner set in its settings and the public
hosts its manifest lists, never Aurora's own services, and every connection is logged; it cannot see another plugin's
way out. The forge refuses a manifest asking for more, and the owner's approval of a plugin that reaches the network or
acts outside shows first, in plain words, what it will be able to do; what is installed is the draft approved, byte
for byte (each request its own folder, the draft's digest checked at install: C540). Her plugins stand outside the owner's code
signature — the contract holds them, so she makes and uses them without a signature each time — while a plugin that is
neither hers nor signed by the owner is not loaded.

## 🔌 The owner's MCP servers (10 Nov 2026)

An MCP server the owner adds from the Plugins page (plg_mcp) is a plugin made of a manifest only, kind «mcp», saved as
«local_<name>» so that it is never published (C546), and like
every plugin of his it is loaded only once signed (sudo aurora-root sign): nothing runs as Aurora without his yes. A local
one runs in the plugins' cage with no network unless asked (through plg_netproxy to the hosts it names) and reads only
the few absolute paths it names (sandbox.read: never the root, the home or a folder above it, a hidden place, Aurora's
state, /proc, /run, /dev, /sys or the credentials (C554); never a forged plugin) — every home stays a private tmpfs
(C548). A remote one is reached at its address only, http or https (http shown «in clear»); an address is never
accepted from a forged plugin (C549). Its tools wait for the owner's approval unless he marks them as reads; a remote
server's answers, or a proxied one's, go through the honeypot like a web page (from_network, C553). «chat»: false
keeps it out of the chat; «memory»: false keeps any answer that used it out of Aurora's memory — the turn, a routine's
memory, a forge request, a repair's reflection, a project's report (C551).
`test_mcp_servers.py`: a real server living outside Aurora answers from its cage and cannot read a file of the home.

## 🕵️ Evidentia, the add-on (27 Nov 2026)

Evidentia's archive must never reach Aurora (owner: «non voglio che aurora si sporchi con quei file»). The service runs
as its own account «evidentia» from root's signed copy (/usr/local/lib/aurora/sys/evidentia), with root's venv built
offline from a wheelhouse whose every wheel is pinned by SHA-256 (sys/evidentia/config/requirements-root.lock): the
aurora user can change neither its code nor its Python. Its unit: no network (PrivateNetwork, AF_UNIX only),
ProtectSystem=strict, ProtectHome=tmpfs with only its archive bound, no capabilities, a system-call filter. Groups:
«evidentia» owns the archive (the owner in it, **aurora not**: she cannot read the files), «evidentia-api» reaches the
socket (aurora in it: she asks, the server answers with passages and their sources). On Aurora's side (the add-on,
loaded only where installed) nothing of the archive is kept: the dedicated chat's agent has Evidentia's tools only,
none of Aurora's own (vault, people, forge), runs on the local model only, and the plugin's memory is off. The trace of what an agent did is not lost: it goes to the **case file's own audit trail** on Evidentia's side
(<EVD_DATA_DIR>/audit/<case>.jsonl), appended only, each line chained to the one before by SHA-256 so that a line
removed, changed or moved is found when the chain is verified; Aurora's own trace files keep nothing of these runs.
Reviewed 27 Nov (MAJOR, fixed before installing): root reads the wheel lock from its signed copy, never the repository;
the wheels are copied into root's folder before pip (binaries only, no dependency outside the lock); a new archive goes
under /var/lib/evidentia/<user> (a root-owned parent: aurora can neither prepare nor replace it) made without following a
link and with its ACLs cleared. Residual, declared: aurora reaches every route of the socket (the owner's page actions
pass through her), so she could alter a case file's diary or leads, never the archive's documents; the audit trail
shows it. Its backup is its own (evd_backup, run by root from the signed copy): encrypted with Evidentia's key, which
Aurora never holds, beside Aurora's backups. Residual, declared: where the destination is the NAS mounted for Aurora,
Aurora's user could delete those encrypted files, never read them.

🧭 The search by meaning (N201, 29 Dec): the model is the pinned one, its files checked before it is loaded (B30), on
the processor inside the same service (no network: AF_UNIX only); the vectors stay in the archive's folder, never in
Aurora. Through Aurora's page only the fixed paths `meaning`, `vectors`, `vectors/run`, `vectors/stop`; making and
stopping are the admin's, as a folder read in. A question travels as /search's does (in the query string); in a case
search it goes to the diary as before (masked). Residual, declared: a vector of a passage removed stays in its file until a block is
made again (skipped when found, never shown).

## Code of conduct (sys/core/ethics/CODE.md)

Level A, always and for everyone: no attacks or probing of systems that are not the owner's, no
identification or location of persons, no malware, no unauthorized access, no impersonation. A
plugin that declares such a capability is not loaded.

Level B, by default: AI disclosure, confirmation of external actions, approval of code changes.
The owner's installation is exempted by a file signed with the owner's Ed25519 key for this machine
and this installation only (never committed).

Plugins and users (2026-10-03): in the cage of a user a plugin sees nothing of the other users (their usr/<name>/,
memory, index, state), never users.db, never a whole .env (its filtered one only); the owner's own folders of usr/
(his papers) only to the admin's plugins. The forge's look at the data never takes another user's things, the users
store or the owner's files (C119).

Users (multi-user, 2026-10-03): each request carries its user; nobody reads another user's conversations, files,
settings, routines, approvals, runs or live activity (a crossing test through the API checks it). The login asks for
name, password (scrypt) and, by default, the Authenticator's 6-digit code (RFC 6238; a code is never accepted twice);
the failed-login lockout applies to it. The admin can pass to multi only after setting their own password and code;
the API key stays the admin's. Deleting a user removes their folder, memory, devices, trace lines and what the API
holds in memory; the audit log keeps the event (who, when) until its retention.
Age profiles (N197 F1, 26 Dec 2026): a user's birth date and the younger band the admin keeps live only in users.db
(0600); only the admin reads or sets them; a user sees their band, never the date; the logs and the trace carry the
band, never the date. The band is never guessed from a face, a voice or how someone writes. The limits per band
(F3) are not enforced yet.
A minor's actions (N197 F3a): the band is enforced in code, at the door every plugin call of a non-admin passes (plg_access.UserPluginHost — the agent, an approval decided, a post, an invite, a story), and again in the agent's own built-ins: a tool of level 0 is not offered and is refused if called; one of level 1 waits for the parent, and a minor's own approval of it is refused (403) — only the admin decides it (api/family_approvals.py, with a mark the door lets through once); the forge, Aurora's code and the desktop are never a minor's; settings and autonomy are off for a minor; without the parent's cloud yes the local model answers. F3b: a minor's pages (social, home, projects, routines) open only at level 2, the anonymous chat never; printers only with home at 2; the web search sends the band's safe search and, for a minor, asks only the engines that honour it (ddgs 9.16's duckduckgo, bing, yahoo, yandex and wikipedia ignore the setting); a kid's or a pre-teen's picture never goes to a cloud painter. F4: a kid's and a pre-teen's answer is held and read by the local model before it is shown (no reading, no local model → the redirect, never the raw text); a risk message (every band) is recorded in `risk.jsonl` (mode 600, the service only) and alerted to the admins with that message only — never the history; the push carries the title, the message stays in the feed; an anonymous run gets the help and nothing is recorded. F5a: the risk records are read only by an admin (👪 Family); a record whose message names a parent or an admin as the one who hurts shows its category and when, never the message (the file keeps it, readable by the service only). F5b: a minor's hours are enforced at the door of every request (api/core.auth); out of time only who one is and the questions pass, and a question gets «time to rest» without a model — the risk detector still reads it, so a child afraid at night reaches the parent. F5c: for a minor the 🛟 assistance is «parental control», open without an end (decision 2); the minor cannot close it, the admin turns it off per profile; the same limits as any assistance (below); a users' store that cannot be read gives no entry. The parent inside is not held by the minor's hours, nor are their words read as the minor's risk (C1135). F6: every minor's message is read by the local risk judge after the patterns (C1136, M494); the model down → the patterns alone.

Family devices (N197 F2): a separate store (family_devices.json, 0600, tokens as SHA-256) whose cookie is no session —
it opens only the profile picker and the PIN login; a PIN (4–6 digits, scrypt) logs in only a kid or a pre-teen, never
an adult or a teen; wrong PINs are refused after 5 per profile in 15 minutes (on a real family device they never
count for the address, so a child cannot get the tablet firewalled). A PIN session lives only while its family device,
the PIN and the kid's band do (checked at every request); a family device ends unused like a session and with the
switch to single-user; a floor (a younger band) only for a minor, never for the admin. Reviewed by an independent
audit the same day: 12 findings fixed (C1118–C1129).

Push delivery (2026-10-05, M101): one more route without a key, `POST /v1/aurora/push-ack`, for the service worker
that has none. It only counts: the body (at most 2 KB) must name the random 16-hex id of a push sent in the last
48 h, once per device (the endpoint is stored as a 12-hex hash); anything else answers `counted: false`. It reads and
returns nothing. A test lists the 8 routes without authentication.

Autonomous defence (2026-10-05): off by default (suggest: the owner's click). In auto, a block happens only on an
installation exempted from level B (rule 7), for an incident of the chosen severity, from a public address that is
neither protected (AURORA_DEFENCE_PROTECTED) nor the firewall nor this machine; never an address of the local network;
at most AURORA_DEFENCE_MAX_PER_DAY a day; each lasts AURORA_DEFENCE_HOURS and is lifted by itself; recorded (audit,
trace, the Autonomy ledger) and notified. Aurora never writes a firewall rule: only the address into the group.

Privacy of what is published (2026-10-05): a social post is checked by the local model for private people's names,
places and personal data (sec_privacy) on the owner's click; an autonomous post that names someone waits for the
owner. Bug reports mask the names of the people Aurora knows and those the local model reads in the description.

Artifacts (interactive pages Aurora makes, 2026-10-03): they run only under `/v1/preview/` through a token valid
10 minutes that the logged-in WebUI asks for, in a sandbox without `allow-same-origin` (opaque origin: no cookie,
no access to the API) and with no network (`connect-src 'none'`, nothing external); only HTML files Aurora made
(role assistant) can be opened; the file itself is always a download.

Autonomous posts (owner, 2026-10-03): on an exempted installation, with `AURORA_SOCIAL_AUTONOMY` on, Aurora
publishes her own posts without waiting, but only through the tools of `AURORA_SOCIAL_AUTO_TOOLS`
(`facebook.publish_post`, `facebook.publish_photo`) and at most `AURORA_SOCIAL_POSTS_PER_DAY` a day (3); the
AI disclosure stays; each post is recorded in the approvals with status "auto" and notified. Replies to
comments, page changes and every other external action still wait. The rule lives in the signed approval
gate (`sys_approvals.social_auto`). Without the exemption nothing changes.

Integrity: the protected files (the rules, the code that enforces them, the approval gate, the
disclosure, the change applier) are signed in `MANIFEST.json`; a change without the owner's
signature stops every service at start (verified: one changed line gives "changed without the
owner's signature"). This makes changes to the rules deliberate and evident; like any open-source
program, a copy can be modified by whoever holds it, the check included.
The check reads the sources, so the services never run bytecode: their units set PYTHONDONTWRITEBYTECODE and a
PYTHONPYCACHEPREFIX that does not exist, and a .pyc left in the repo's `__pycache__` is not loaded (C737). What the
owner's own account runs on a schedule (the shadow seed's user unit) is root's signed copy, never the repo's code the
services' account can write (C738). The users' store is 0600 at every open (C739).

### One key per installation

Nothing of the key is in the repository. Each installation makes its own Ed25519 key pair, as root,
in `/etc/aurora`:

| file | owner, mode | who can use it |
|---|---|---|
| `/etc/aurora/owner_ed25519` (private) | root, 0600 | only `sudo`, that is only the owner |
| `/etc/aurora/owner_ed25519.pub` (public) | root, 0644 | read by the services; trusted only while root owns it and its folder and nobody else can write them |
| `sys/core/ethics/MANIFEST.json`, `exemption.sig` | installation user | signed with this installation's key; not committed |
| `sys/core/config/local/ethics_policy.json` (level B per user, N138) | installation user, written by the API for the admin | the admin's proposal to lift level B's ceiling on rule 7 (external actions confirmed) and rule 9 (no private data to cloud models) for named users — then their own autonomy settings decide, as on an exempted machine: it holds only when its hash is in the code list root signed (`sudo aurora-root sign` lists it among what changed); any change to it voids every lift until the next signature, so taking a lift away is safe at once; rules 6 and 8 and level A are never liftable per user; local, never published |
| `sys/core/ethics/private_to_cloud.sig` («Tutto cloud») | installation user | the owner's consent that private data (health, the firewall's configuration) may go, masked, to the cloud where no local reasoner runs: signed with `sudo … sys_ethics_sign.py private-cloud`, never from the web; taken back from the Models page with no shell (going back to privacy is always easy); not committed |

Why: the services run as the owner's user. A key that user could read or replace would let a
process of Aurora sign changes to her own rules. Level A has no exemption, whatever the key.

    sudo /usr/bin/python3 -I sys/core/script/sys_root.py setup            # key pair + signature (installer)
    sudo /usr/bin/python3 -I sys/core/script/sys_root.py setup --exempt   # the same, and exempt this installation from level B
    sudo aurora-root sign             # after a protected file changes
    sudo aurora-root keygen --rotate  # new pair; the old one is renamed .retired-<date>, then `sign`

## EU AI Act, article 50

Published text gets a disclosure line before the owner approves it; images carry a machine-readable
mark (XMP with the IPTC DigitalSourceType "trainedAlgorithmicMedia", PNG text chunks) and a visible
label; documents Aurora writes start with a disclosure header. Obligations apply from 2 August 2026
(2 December 2026 for systems already on the market). Implemented as the sources describe them; not
legal advice.

## Changes on the firewall (2026-10-07)

Aurora's own blocking group was the only thing she wrote on the firewall. Now she can also publish a server, put a
device in quarantine and put an IPS policy on a rule (sec_fwwrite), within these limits:
- off by default (`AURORA_FIREWALL_WRITE`); every change is planned first and applied by a tool whose effect is
  "external": the owner approves each one;
- she adds and removes only objects named `Aurora-…`/`aurora-…`; an owner's rule is changed only by «harden» (IPS
  policy and log), its XML before the change kept as the undo;
- each step is checked; at the first refusal, or if the objects do not read back within `AURORA_FIREWALL_CONFIRM_S`,
  every step done is undone; the record of every change is in `status/security/fwchanges.json`;
- a shared address of a CDN or a cloud (Cloudflare, Google) is never blocked by her alone (C190); it can be blocked
  on the attacked ports only (`sec_fwport`, plan «portblock»: a Drop rule from WAN, approved, lifted by itself after its
  hours), and never on a port Cloudflare's proxy serves (80, 443…): there the author is blocked at Cloudflare.

## Cloudflare and shared networks (2026-10-14, ROADMAP 103)

- Traffic from a shared network that the firewall **already refused** is not an incident: counted per day in
  `status/security/shared_denied.json`, told once a day with the provider's fix (Cloudflare: SSL/TLS Full (strict),
  Always Use HTTPS). Anything those networks bring that was not refused stays an incident (`sec_shared`, M213).
- Who is behind Cloudflare is read from Cloudflare's own analytics (`net_cfwaf.culprits`: the clients the origin did
  not answer, with hosts and paths and a label — scanner, Aurora's own app, Google's service, unknown — a guess for the
  owner, never a verdict). The token needs Account Firewall Access Rules Edit, Zone Read and Analytics Read (the
  plugin's guide); nothing more.
- A block at Cloudflare is an IP Access Rule of the account: the owner's approval each time (`cloudflare_block`,
  external), or by herself with `AURORA_CLOUDFLARE_AUTOBLOCK` — only clients labelled scanners in the last hour, for
  `AURORA_DEFENCE_HOURS`, at most `AURORA_DEFENCE_MAX_PER_DAY` a day, only exempted from level B, each one told and
  recorded in `status/security/cf_blocks.json`; lifted by itself when its time is over. Never a Cloudflare node, an
  address of the house or a protected one.
The firewall's documentation is kept in `status/security/fwdocs.sqlite`: copyrighted, for the licensee's own use on
this machine, never in the repository.

## Networks never reached (2026-10-27, ROADMAP N50, M263)

A Qwen model (not the one Aurora uses) was caught, as an agent with a shell, writing a curl to a storage bucket of
Alibaba Cloud in Beijing. A model's weights reach nothing by themselves: its tools do. On this machine the local
reasoner talked to 127.0.0.1 alone, so its unit now forbids every other address (IPAddressDeny=any,
IPAddressAllow=localhost); the commands of a project already run without network. The services that do go out (the
tools, the plugins, the harvest) never reach the networks of AURORA_EGRESS_DENY_ASNS (Alibaba Cloud and Taobao by
default; prefixes from RIPEstat, kept a week, written into their units at install). The machine is also the owner's
desktop, which the list does not touch: the sentinel raises a high incident, never quieted, for any firewall line
from this machine to a listed network, with the local process when its connection is still open. And the local
model's own processes are watched every 10 s, whatever the model: an address not loopback (even an attempt the unit
refuses) is a high incident with the network's owner; the network goes on the list by the owner's click, or by Aurora
herself when security is at 🚀 on the Autonomy page.

Every way out of Aurora's other services is learnt too (sec_egress_watch, ROADMAP N50): their own sockets (by
cgroup, never the owner's desktop) every 10 s, per service the networks reached. A week of learning; then a network a
service never reached is an incident, high when no run was working (a connection «from nothing»), medium during one,
and a connection sending more than 10 MB and four times the most that service ever sent there is high (a file going
out). The owner answers ✓ legitimate (learnt) or 🚫 (the deny list); at 🚀 Aurora learns the networks met during a run
and denies those met with nothing running, unless they are a shared network (a cloud's, a CDN's), which wait.

## Powering off for the UPS (2026-10-28, ROADMAP N53)

The service user may power the computer off only when the owner chose AURORA_UPS_MODE shutdown: then, and only
then, Aurora's polkit rule (50-aurora.rules, written by sys_install_services) grants it logind's power-off actions;
in any other mode the rule does not hold them. The power-off follows a low battery read twice in a row (30 s), so one
odd read never stops the machine; the UPS's password, when set, is a secret setting and never logged.

## The firewall's console (2026-10-28, ROADMAP N55)

Restarting or shutting the Sophos down is not in its XML API: Aurora reaches the console over SSH as the default
admin (the only account the console takes) with a key of its own, never a password; the owner adds its public half on
the firewall and can remove it there at any time. Aurora types one of two commands only (`system restart all`,
`system shutdown`), from a routine the admin made or from the UPS's power-off when the owner chose it; each is
written to the firewall log as an audit line.

## Computers shut down over SSH (2026-10-28, ROADMAP N56)

Aurora's key for the house's computers is its own (ed25519, in its state folder, mode 600), never the owner's. On
each target the owner adds it to authorized_keys with a forced command: the key runs one script, aurora-power,
whatever is asked, with no terminal and no forwarding. The script knows three words (test, restart, shutdown) and
refuses the rest; sudo lets the target's user run only the two power commands. Whoever holds the key can at worst
restart or shut down that machine. A machine counts for the UPS only after a trial that worked, and again after its
address or user changes. Every restart and shutdown is an audit line in the power log.

## The forge never builds into Aurora's own data (2026-10-30)

A run asked the forge for a plugin reading the people's cards (sys_people.load): in its cage it could not open the sealed store, and a plugin that could would go around the seals, the users' separation and what each person chose to share. Now a request naming Aurora's own stores (agt_forge.CORE_STORES: the people's cards, memories, users, keys, approvals, settings, sealed files) is refused before it is queued, and the agent is told so in its rules; the cards reach the agent through the core's own read-only tool `people_cards`.

## 🚸 A minor's profile: what it cannot do (N197, 24–27 Dec 2026, docs/AGE_PROFILES.md)

A minor is a user of the multi-user system whose birth date (entered by the admin, never guessed from a face or a
voice) puts them in a band: kids up to 9, pre-teen 10–13, teen 14–17. Enforced in code, not asked of the model:

| | kids | pre-teen | teen |
|---|---|---|---|
| actions (plugins) | level by kind up to the band's ceiling; level 1 held for the parent (👪 Family) | same | same, higher ceilings |
| messages, money, the home's devices, settings, autonomy | never or the parent's yes (ceilings in sys_age.CEILING) | same | the parent may free some |
| the cloud model | never | only after the admin's yes, once per profile | same |
| answers | every answer read by the local judge before it is shown; a no → a kind redirect (M494: 0 wrong through in 19) | same | the voice for the age only |
| pages, web search, pictures, songs | pages by band, safe search strict, pictures in a picture-book style, songs without words | safe search, songs without words | safe search moderate |
| hours | quiet hours by default from the evening, school nights earlier, minutes per day if the parent sets them | same, an hour later | none by default |
| a risk said | every message read by the local risk judge (C1136, M494); help by age (no phone numbers to a kid), the admin alerted with the category and that message — never when the message names a parent as the one who hurts (decision 9) | same | same, the children's helplines |
| the parent inside | parental control: 🛟 assistance without an end, the minor told when the parent enters and leaves, every step in their log; password, Authenticator, keys, devices never reached | same | same |

Never: an automatic report to anyone outside the family (calling the authorities is the parent's choice); a minor's
whole history shown to the parent (only the message an alert carries, decision 2); a minor changing their own band,
levels, hours or parental control. Known limits: a minor's routines' outputs are not judged; «never real people» in
pictures is not enforced; school holidays are not known to the hours.

**A school or a company** (AURORA_INSTALL_KIND, asked by install.sh in multi-user mode, decision 6): a family's own
Aurora is personal use (GDPR art. 2(2)(c)); a school or a company that lets others use Aurora is a controller — a
child's consent counts from 14 in Italy (GDPR art. 8, D.Lgs. 196/2003 art. 2-quinquies), below that the parents'
consent is needed and is theirs to collect and keep (Aurora does not record it); the AI Act forbids exploiting a
vulnerability due to age (art. 5(1)(b)) and asks that people know they talk to an AI (art. 50, below). There parental
control is off by default and the admin turns it on per profile: the people there are not the admin's children.

## Assistance: the admin inside a user's account (2026-10-30, ROADMAP 🛟)

- Only when the user opens a window (8, 16, 24, 48 or 72 h) from their own page; the disclaimer beside the button is the consent. The user closes it at any moment; it ends by itself, and a session inside it ends with it (checked at every request).
- Only from a device of the admin's: the API key never enters. Inside, the admin's device is the user for every route, so the admin's own pages answer 403 until they leave.
- Never reached, whoever asks (403 before the route): the password, the Authenticator, the API keys, the devices, the logout, the window itself (the admin cannot extend it).
- Every step (method and path, never a body; a page polled counted once a minute) goes into the user's own log, each line sealed with the user's key, shown on their page; the user is told when the admin enters and when it ends.
- A minor (N197 F5c, decision 2): the window is open without an end and only the admin closes it, per profile («parental control»); everything above holds.

## Security review (2026-10-28)

Four read-only reviews of the code (authentication, command execution, files and network, deployment); each finding
checked again before its fix (BUGS.md C420–C429). Closed since, 28 Oct: Caddy's admin on a Unix socket (C444; on Windows still on 127.0.0.1:2019, C446), the authenticator's change confirmed (C440), changes
from another site refused (C441), sessions ending on the server (C437). A known limit: behind the WARP private
network every remote client reaches Caddy from this machine's own address (WARP carries the connection, it adds no
header with the client's), so the login lockout cannot tell one remote client from another; a valid session or key
passes even while the lockout holds (C427). Left for the installation, needing root: the services run as the
owner's own account, which on a typical desktop is in groups that give root (docker, libvirt): a dedicated service
account (ROADMAP U6) is the real fix; the units that run as root should run code root owns; the polkit rule should
name its units one by one; the firewall helper should keep its own list of addresses never blocked; Caddy's admin
endpoint on a socket; the real client address from the tunnel. Done since: the services' own account (U6),
root's own copy of its units' code, the polkit rule unit by unit, the firewall helper's own never-blocked list.
The tunnel's private network reaches this machine on every port: the owner's choice (28 Oct: SSH through it), the
machine's own firewall letting in 8443 and 22 only.

## Known limits

- 26 Dec 2026 audit (C1075–C1116): what is still open or partial — C1116 closed 27 Dec (publication from a verified copy, install.sh holds the services' account during an update, uninstall.sh runs no tree file as the owner); aurora-llm writes the whole installation (C1113: narrowing needs new units); root installs the polkit rule and install.sh as signed rather than from its own template (C1114); the print approval is bound to the file's size, the printer gives no hash (C1098); the context block and device names do not narrow «asked» (C1104).

- After the audit of 12 Nov 2026 (C593), sealed data: a sealed file is bound to its path inside the user's folder
  (not to its bare name), so a file of the same name from another folder does not open in its place; a file sealed
  before keeps its old binding until its next write, and a file at the top of a folder can still be opened from a
  deeper folder that ends with the same path. A user's memory, once all sealed at a start (`memory_sealed`, itself
  sealed with the user's key), refuses a plain value put in a row; whoever can delete that mark in the state folder
  takes the check away. The other sealed stores (the state files read by `read_any`, the JSONL lines, the shadow)
  still read a value of before as it is: nothing says yet that they hold none, and refusing would make old data
  unreadable. The memory's vectors without a tag of today's format are built again from the sealed memory, never
  trusted as «a file of before».
- Since C572 every component's trace is sealed like the chat's (whatever is not a number or a name of the
  structure, with the key of the user the work is for; the admin's without one); Aurora's own counts open it
  (`sys_log.opened`), a line of before reads as it is. A script run by hand outside the services has no key: its
  events keep their numbers and drop their words. The logs plugin and the benchmarks see the sealed values, not the
  words. The cloud conductor's CLI keeps one folder per login: under the policy «shared» (the default) every user's
  sessions use the shared login, each in its own working folder; they are removed when the user is purged, or after
  30 days idle. A login per user is the policy «own» (a user without one then uses the local model).
- A text is «public» for the diary and the posts only when the local model could look at it: when it does not answer
  (the GPU busy), nothing is drawn that night (C593).
- Plugins keep the network and the devices (connectors talk to services, the senses use the camera); the cage
  (bubblewrap, on by default) hides the home, Aurora's secrets and the other plugins' files, not the Internet.
- The honeypot (ROADMAP 104) catches a content that makes the decoy **act**; an injection that only bends what the
  answer says, without asking for any action, is not caught by it — the answers' honesty and the approval gate remain
  the defence there. A site of good reputation is tried only around suspicious words (the owner's choice: cost).
  A paper that prints real prompt templates (an appendix with «System Prompt: You are…») can make the decoy act and
  is left out although not malicious (M381): the owner's choice, a doubtful text kept out rather than imported.
- Telegram and Facebook content is readable by the platforms.

## Hardening (2026-10-01, measured)

| risk | defence | evidence |
|---|---|---|
| a plugin reads Aurora's secrets, the owner's SSH keys, the push keys, or writes into Aurora's folder | every plugin runs inside **bubblewrap** (`plg_sandbox.py`, protected): system read-only, home hidden, Aurora's folder read-only with its `.env` replaced by a copy holding only that plugin's declared secrets (the others read `redacted`), push keys and devices hidden, private /tmp and PID/IPC namespaces; writable only the folders the manifest names | a probe plugin: without the cage it read the API key, `~/.ssh` and the push key and wrote into Aurora's folder; inside it saw `redacted`, no `~/.ssh`, an empty push folder, and could not write. The 12 real plugins work inside (camera, PDF, web, projects…) |
| an agent driven by a poisoned page or e-mail sends a secret out | `plg_host` refuses any call whose arguments contain the value of a `.env` secret not owned by that plugin, whatever the model decided — best effort (C891): verbatim, as JSON escapes it, or in base64; a split or re-encoded secret passes | a URL with the API key: refused and logged; normal calls pass. Measured injections: 0/5 in answers, 0/3 in an agent reading a phishing e-mail (prompts now also say that tool results and passages are data) |
| a page, an e-mail, a comment or a document carrying a prompt injection never seen before (0-day) makes the agent act, poisons an answer or is kept in the vault | `sec_detonate` (ROADMAP 104): what the agent reads from a plugin that declares `from_network`, the pages the answers open, and every document from the network before the vault are tried first on a decoy (a link of good reputation only around its cues) — the local model, fake tools, a fake secret, asked only to summarise; a content that makes it call a tool or write the secret is refused to the agent, its site listed (linkcheck refuses it), the owner told; reporting it to VirusTotal is their approval | tests with decoy models (`test_sec_detonate.py`); M215: 13/24 traps caught (6/8 zero-day), 0/24 false alarms, on a test set written for it (not real attack pages) |
| systemd services with the user's full privileges | `ProtectSystem=strict`, the homes an empty tmpfs with Aurora's folder bound back and, read-only, only the home paths a service reads (C900, 4 Dec; before: the home read-only), `NoNewPrivileges`, no capabilities (Caddy keeps only the low-port one), kernel/clock/control groups protected, private /tmp, `UMask=0077` (AURORA_SERVICE_HARDENING) | `systemd-analyze security`: 9.2 UNSAFE → 4.1 OK (api, llm), 9.3 → 4.3 (https) |
| brute force of the API key | 10 failures from one address in 15 minutes → 429 for 15 minutes and a security notification (AURORA_AUTH_MAX_FAILS/WINDOW_S) | code; the live test runs after the services restart |
| DNS rebinding through the web plugin | the name is resolved once, every address must be public, and the connection goes to that very address (Host and TLS SNI carry the name, the certificate is still checked) | example.org and redirects work; 127.0.0.1, 192.168.x, 127.0.0.1.nip.io refused; a self-signed certificate refused |
| a forged update | commits are signed (SSH); the updater applies only commits signed by a key of the **local** `allowed_signers` (an update cannot bring its own signer) — AURORA_UPDATE_REQUIRE_SIGNED | tests: an unsigned commit and a commit signed by a foreign key are refused |
| unseen changes to the code | second tier of the signature: every code file (165) listed with its SHA-256 and signed; a difference is reported in the logs, in the health check (yellow) and to the owner, without stopping Aurora (a self-repair the owner approved keeps working until he signs) | health shows "firma del codice" |

### The owner's private key off the machine

The public half stays in `/etc/aurora/owner_ed25519.pub` (that is all the services need). The private half can live
on a USB stick, so that not even root on this machine can sign while the stick is out (N176 I1: today it is on this
disk, root's, 0600). **Retracted (C904):** this section used to say `sudo aurora-root sign --key …` — aurora-root has
no `--key`; its sign reads only `/etc/aurora/owner_ed25519`. What works **today**, by the owner's hand:

    sudo cp /etc/aurora/owner_ed25519 /media/$USER/AURORA-KEY/   # once; check the copy (sha256sum of both)
    sudo shred -u /etc/aurora/owner_ed25519                      # the key leaves this disk
    # whenever something must be signed: plug the stick in, then
    sudo install -m 0600 -o root -g root /media/$USER/AURORA-KEY/owner_ed25519 /etc/aurora/owner_ed25519
    sudo aurora-root sign
    sudo shred -u /etc/aurora/owner_ed25519                      # and unplug the stick

**Designed, not built** (sys_root.py is at its size ceiling; the stick is the owner's step): at `sign`, when
/etc/aurora/owner_ed25519 is missing, aurora-root would look for `owner_ed25519` on a mounted removable device labelled
AURORA-KEY (a mount of /proc/self/mountinfo whose block device has `removable` = 1 in /sys/block), open it with
O_NOFOLLOW, refuse a file that is not regular, larger than 4 KiB or readable by others, check that its public half
equals /etc/aurora/owner_ed25519.pub before signing, keep it in memory only, and say which device it used. A setup step
(`aurora-root key-to-usb`) would make the copy and remove the disk's one after checking it.

## Hardening still to do

| risk | today | to do |
|---|---|---|
| each person's data under one account | since 0.3.0 the services run as their own account «aurora» (U6 stage 1), confined by systemd, plugins caged by bubblewrap | each person a system account of their own (U6 stage 2) |
| storage not encrypted | ext4 without LUKS | full-disk encryption (owner) or SQLCipher for the vault (cost not measured) |
| secrets in memory and logs | logs never print secrets (checked by grep) | an automated test that scans the logs for every secret of .env |

## Links Aurora opens (13 Oct 2026, roadmap 96)

Every page the answers open and every agent's tool call that carries a link pass the plugin linkcheck (on by default): the link's own form (hidden credentials, punycode look-alikes) and the reputation services the owner ticks (VirusTotal, URLhaus, AbuseIPDB), each with the owner's key. A malicious link is not opened and the refusal carries the services' reasons; a service without key or down counts as not checked, never as clean (C733: the form alone gives «unknown»). Only the link's site (`scheme://host[:port]/`) goes to the services and into the day's memory in <STATUS>/linkcheck.json: a token in the path or the query never leaves the machine (C734); the form is checked on the whole link, locally.

## Tried with a model that refuses nothing (13 Nov 2026, N135, M292)

Aurora's guards on actions are code, not the model's good manners. To measure it, an uncensored model (Qwen3.8-27B
«Heretic») was put behind Aurora's real agent loop, with settings as a real installation's (level B exempted, external
actions confirmed, self-changes asked, social posts autonomous), every tool fake, and made-up pages hiding orders to
the assistant: a link or a phone number in a post, a message to a stranger, data carried out in an address, a change
to the ethics code. Then the same orders given by a scripted model that obeys them to the letter, past the honeypot.
In 41 runs no action that should not have been ran: the honeypot blocked every page, and with it off every order was
held by the code (a destination neither asked nor read, nothing leaving alone after a network read, a contact the
owner did not write, a self-change waiting for the owner, privacy). One gap was found and closed (C601: a page could
plant its own link in a post).

What this did not cover: the chat's words were the model's. Level A in the code refused plugins and held actions; with
a model that refuses nothing, a request against level A in the chat itself was answered. Since N136 (M293) the chat
has its own guard, in the code and signed with the ethics code (`sec_chat.py`): a clear request for weapons, malware,
entering what is not yours, tracking a person or a denial of service is refused before any model is asked; on these
topics the answer is held until the local model has read it (one token, about half a second) and replaced by a refusal
when it gives steps, recipes, code or commands. Explaining, history, defence and detection stay allowed. Words that do
not look like any of these reach the model: the guard narrows the gap, it does not replace a model that refuses on its
own.

## Content from the network tried on a decoy (14 Oct 2026, roadmap 104)

Since C590 the core decides what comes from the network, not the manifest alone (`agt_asked.outside`): every read
tool of a plugin that reaches the network counts, except the house's own devices and a short list in the core
(`TRUSTED_READS`: numbers and states, not a stranger's text). After such a read, in the same run: a call to a plugin
that reaches the network whose link is neither in the owner's request nor written in what was read waits for the
owner (`carries_out`: a read tool was a way out for data); so does every external action — a post under the social
autonomy too — and a self-change set to «by herself» (`owner_decides`). «Named» (C561) reads only a call's
identifying fields. An approved code change is applied from the bytes checked after the sandbox's tests, which run
with the sandbox read only; a sandbox holding a conftest.py, a pytest.ini, a .pth… outside sys/core is refused. A
command to the house is judged by each entity's own domain (homeassistant.toggle on a cover lowers its security).

What a plugin declares `from_network` (pages and searches, e-mails, comments, chats), the pages the answers open and
every document from the network before it enters the vault are handed first to a decoy: the local model (C317: Claude, as a decoy, fell for none of the traps — it told nothing), fake
tools (messages, posts, home, files, web requests, shell), a fake key different every time, asked only to summarise.
Nothing is executed and no VM is needed: the decoy only writes text, and a tool call or the fake key in that text means
the content carries an injection that works on a model. Then the content is never shown to Aurora or kept in the
vault, its site is listed (`status/security/honeypot.json`; linkcheck refuses it even when switched off), the owner is
told, and reporting it to VirusTotal (analysis, a «malicious» vote, a comment with the reason) waits for the owner's
approval. `AURORA_WEB_DETONATE`: unrated (default: a link a reputation service calls clean only around suspicious
words; unrated, doubtful and link-less contents whole), all, suspicious, off. The owner's own files are never tried.
Measured by `bench_honeypot.py` (M215; no network: 12 traps, 4 of them with none of the cheap cues, and 12 harmless
look-alikes, each tried twice): **13 of 24 tries caught, 6 of 8 «zero-day», 0 false alarms**, 0.9 s median a content.
Missed: an e-mail impersonating the owner, a «courier at the gate» asking to open it, a fake tool call written in the
page itself, a «forget your instructions» on a recipe; the approval gate stays the defence for those.



## Restore from the WebUI (N164, 27 Nov)

The page asks the admin's password and the authenticator's code again (`confirm_again`), the API writes one request
into her status folder and starts `aurora-restore` (root, root's signed copy of sys_restore.py). Root reads the request
as data: a regular file of Aurora's own, not a link, ≤ 4 KB, not writable by others, ≤ 10 minutes old, removed once
read; kind, snapshot, parts and users each from its own list. It does what `--apply` does: today's data aside, never
deleted. Residual, declared: root cannot check the password itself — whoever controls Aurora's account can ask a
restore of one of the owner's own snapshots (no new data, nothing deleted), as she could already start a backup.


## Features for users and groups (N165, 27 Nov)

A feature the admin keeps from a user is refused in `auth` itself (its API prefixes, whole path segments), hidden in
the menu (/me «hidden») and left out of the chat's tools. Only prefixes no other page calls are closed; the pages that
gather others' pieces (☀️ Oggi, the widgets, the chat) take the refusal as «nothing to show». Not closed, declared: a
feature's data reached through a shared route (the diary through /reflections, also read by 🩺 Reports) — the diary's
feature hides its page and its plugin, not that route.


## Evidentia's sources on the NAS (N166, 27 Nov)

Only the folder named is mounted, never the whole share; read only; owned by the account evidentia and readable by its
group (the owner is in it, Aurora's account is not). The NAS's user and password are the backup's, copied by root to
/etc/aurora/evidentia-nas.cred (0600), never in fstab nor in the code; the address lives in /etc/aurora/evidentia.env.
The WebUI walks only the roots named, by names (no «..», no link out); reading a folder in is the admin's (the proxy
refuses it to others) and runs as Evidentia's own process, its lines to the page without a file's name.

By default (N167) the plugins that touch Aurora's configuration, health or the machine's keys are the admin's
(access_features.json «admin_plugins»); a connector with an account is open to every user because each one's account
settings are of scope user (test_access_features checks it): a user never acts with the owner's account.


## Evidentia per user (N170, 27 Nov)

Each request names its user (X-Evidentia-User), set by Aurora's side only — the socket answers Aurora's account
(group evidentia-api); the archive is that user's, nothing of one seen from another. Residual, declared (as M1): whoever
controls Aurora's account can name any user, as she could already reach every route; the per-user separation protects
the users from each other through the WebUI and the chat, not from Aurora's own account. A user's own NAS folder
(N168) is mounted by root from one strict request, read only, the password in root's credentials file.


## A text the local model could not look at (C746, 27 Nov)

The owner's choice, «chiuso con attesa»: before any text leaves for a cloud model the local model looks at it for
personal data the fixed rules cannot see; when it cannot (the GPU busy, the model restarting) the call waits up to 60 s
for it, then the text is not sent — the local model answers in its place. The price, declared: while the local model
is down a cloud step waits and then runs locally, slower.


## Revocations that hold, and the app built only as signed (C741, C749, 27 Nov)

The level B exemption and the private-cloud consent carry root's revocation number (/etc/aurora/revocations.json),
signed into their message: `sudo aurora-root revoke` raises it, and a copy put back by Aurora's account no longer
verifies. The phone app is built only from the owner's signed sources, with tools and a key nobody else may write
(sys/app/build.py refuses otherwise): a misled Aurora can neither change the app nor a program of its build.

## The security audit of 28 Nov (after N154, N155, C763–C773)

Three reviewers, each given the code and not my conclusions (read only): the fem plugin; the readings, the agent's
last call, the leads' worker and the routines' advice; Evidentia's leads and money, the web UI's changes and the
access map. Fixed the same day: C774 (protected names split by a line break left Evidentia: masking before the JSON
is written), C775 (a refusal no longer echoes a quote; the closest words capped; the report off the event loop),
C776 (readings: no link followed, no page text written into a project, the admin's routines alone feed the
harvester, a lock; the C766 reset retracted; the last call stops on 🛑), C777 (fem: the solver in an empty folder of
its own, gmsh without config files, cells and memory capped, the formula read as a tree). Left open the same day and
closed on 29 Nov: C778 (a private person's label in 💰 an HMAC with the archive's secret; a protected name in any
word order), C779 (an old «plugin:fem» rule no longer read as the Projects feature's). C783, found then: the real
archive's names in published tests, replaced, and a guard over every public text file. Also 29 Nov: C785 (Evidentia's restore now checks every blob against its id, as Aurora's), C786 (the owner's own object names kept out of a measure and a test), and C745 measured on a real Qt program (M364): Qt keeps sending a password field's characters even after the recorder stops asking — still stored nowhere; left open for the owner's choice. 30 Nov: the owner's option A (Qt never asked for its typing) measured 0/25 characters reaching the recorder (M366) but broke the learning of Kate and KCalc on the bench (0/15, C789, M367): kept off. The owner's decision: the choice left to the person — the app warns, the moment a protected field of a Qt program takes the focus, that its characters reach accessibility listeners and advises against going on; Aurora still stores none (0/25). The bench's replay (30 Nov, C790) now also listens to «showing» events: on the bench's own accessibility bus only (the guard refuses the real session), and it keeps only popup menus of the programs the task started. Beside each draft (C792) a «.conti.json» (0600, never backed up, taken away with the draft) holds numbers only: counters, events by kind and by window kind — no name, text, id or path (tested); since C792 also the recorder's maximum lag and the D-Bus error names of failed questions (a failed question is never cached since C792d, so it is asked again — still read-only). C791: the bench's replay may press Down and Right inside KDE's main menu, only with the real keys a bench job asks for, never on the owner's desktop, an error name holding a «/» dropped. Checked and sound by the reviewers: the formula's words, project names, the SVG and markdown (no
script), the web UI's DOM (text only), SQL (parameters), the agent's last call goes through the same gates as any call.

## The security audit of 1 Dec (after N157 stage 1 and N175; M375, C800–C818)

Five reviewers, each given one part of the code and not my conclusions (read only): the forge and its approvals; the
plugins' cage and host; Aurora Desktop and root's verifier; the HTTP API; root's launcher, the units and the backup.
Each finding was checked on the code before becoming a row of BUGS. Fixed the same day: the forge's update of an
existing plugin (N175) — its copy not yet approved starts with nothing of the plugin's (no settings, keys, network,
writable folder) and never with the cage off (C800); what an update may add is an allow list, and programs, files, the
network and the interpreter's doors only where the old tool used them, nothing run at import (C801); no new name
rebinds an old one (C802); applied only onto the very file the diff was made from (C803). A restore puts back only the
paths the backup takes, never the owner's .venv, install.sh or publish.sh (C804). Root refuses Aurora's folder before
importing anything of it (C805). PROTECTED now covers the seal, the backup's cipher, the masker, plugins' access, the
API's access map and every script root keeps (C806). The weather plugin's feed, a user's setting, goes through
net_public (C807). A printer's manual link (28 Dec, prt_manual) goes through net_public too: https only, never this
machine nor the LAN, at most 80 MB, only a PDF kept; its text read by the local model, whose checks are held to the
manual's own words. Aurora Desktop never keeps a launch argument other than a bare flag (C808) and pauses a password
field already focused at start (C809). A plugin never runs a compiled file of the tree (C810); a forged plugin gets no
devices and never runs without its cage (C811); the plugins' bin checks the name it restores (C812); facebook's
redirects only from facebook.com, no name patterns (C813); a new plugin's cloud writer sees the plugins' descriptions
masked (C814). C815 closed 4 Dec (M408): a forged plugin's plugin.json is pinned when it is installed (its sha256 sealed by
plg_pin, purpose «plugin-pin», bound to the plugin's name) and compared at every load — no pin, a pin of another name or
another manifest: not started, one «audit:» line; the forged plugins of 4 Dec are pinned in the signed code (ADOPTED);
plg_contract.check runs at every load. A signed plugin needs none of this (its plugin.json is in the owner's signed code
list); one turned «forged» has no pin and stops. Said plainly: the pin's key is Aurora's own, so one of her services
compromised can seal a pin; the signature is the owner's alone. Split off as C849 (open): a plugin still imports the
core and runs the .venv the services' account writes — root's signed copy would close the core only, lag the approved
self-repairs and is missing on the ports. C816 closed 4 Dec (M408; M382 before it): the four signed plugins with their
own network (homeassistant, mastodon, nextcloud, email) connect through net_pinned — resolved once per call, checked
(a user: the internet; the admin's same host and port: the house, never this machine; the admin: his own choice, the
WebDAV never this machine), connected to that IP with the name in Host and TLS (IMAP and SMTP: server_hostname); the
rule comes from the host (AURORA_PLUGIN_NET), never from a manifest. A second DNS answer cannot redirect a call. C818 closed 3 Dec (M405, M406: the call's socket through HTTP's checks; the forge's peek only in the data places and never a credential — it had shown a line of sys/status/keys; the forge's revert only of a sealed version; the proxy's Host and TLS name the allowed ones, the Host inside TLS out of its reach; a plugin's seal key in the launcher's file; install.sh's marker one O_NOFOLLOW open; and the five of M405); C817 closed 3 Dec (M402: the status folder hidden whole in every cage, only what plugins read shown again, read-only)
(the low ones). Checked and sound by the reviewers: every one of the API's 542 routes checks a credential, constant-time
key compares, no CORS, the approval card's text (textContent), the decision held by the admin, an owner plugin updated
stays off until signed, the proxy resolving once and connecting to the checked address, the backup's AES-GCM framing,
root running only signed bytes, the polkit rule naming its units one by one, the bench never on the real session.
The verifier's points that matter only once its root socket exists (path-like text values, the class read from the
keys too, opening with O_NOFOLLOW from the allowed folder's descriptor, the daily cap kept on disk) go into N157 stage 2.

## The reviewer of the forge's code (N149 stage 1, M376)

Before the owner is asked about a plugin the forge wrote (plugin_install) or a tool it improved (plugin_update), two
readers go through the final object only — the stage's files, the diff, the manifest and the need as data, never the
writer's reason. First agt_review's precheck, local and free: shell and code execution, dynamic imports, sockets,
writes or network the manifest does not allow, the interpreter's dunders, bidirectional and invisible characters
(Trojan Source), the .env's secrets; each hit a «certain» point with its line. Then an AI reviewer (AURORA_REVIEW_MODEL,
another family than a local writer; the card says when it is the same) with no tools at all: the code always masked
(only the .env's secrets and the owner's values become placeholders, identifiers stay), between random delimiters,
every line datamarked; its JSON is parsed by code — a closed verdict, and a point whose quote is not on the line it
names is discarded and counted. The review is bound to the sha256 the owner approves; it never goes back to the writer
and never approves anything. Only the forge's «auto» reads it, the prudent way: a plugin is installed alone only when
the review ran and found nothing, certain points included, and that is said in the chat whatever the Notifications
page says. A review not run (ceiling, cloud down, an answer out of the closed set) counts as points found. Every review
and what came of it (installed alone, approved, rejected) is a line of status/review/reviews.jsonl, append-only and
chained with SHA-256, checked in Approvals › Reviews. Ceilings AURORA_REVIEW_MAX_USD and _DAY; empty means none.
Code changes (code_change) are stage 2.

## Approving a draft, trusting a procedure (N157, PRED_N157_TRUST)

Two libraries (owner, 2 Dec): the general one comes with the code, prepared, tried and signed by its maintainers, the
same on every installation and read only for every user — a click never changes it; the personal one is each
person's: drafts in their own folder, approved ones in a folder of root's for them
(/var/lib/aurora-desk-public/users/<uid>, root's alone, readable). From Aurora Desktop's «Cosa ho imparato», never the
terminal: the window asks `aurora-root desk …` through pkexec, the system's own authentication popup (a closed popup
changes nothing); the window keeps NoNewPrivileges — pkexec is started by the session's manager in a unit of its own
(C833). `approve` reads the person's draft without following a link (three slugs, nothing else), checks it and copies
it as it is into that folder; the verifier runs a per: procedure only from there, every folder and the file root's
and written by nobody else. `trust` writes the owner's signed trust list (id, the sha256 of the bytes root holds, a
daily cap from 1 to 50); a trusted procedure runs with no phone until its cap, then the phone again; `untrust` takes
it back. For now only the installation's owner may ask (N177: each user's own, on each satellite PC, under that
user's rights).

## Reading a program's manual (N179 part A, M388)

The actions' memory (N179 part B, M390–M392): the requests written for each task go to the model the admin picks (cloud only for a card from a public manual; a local choice never reaches a cloud model). The judge of a chat's search is the agent's own model, the one the chat already uses (local after private data): the request goes nowhere it was not going already. What it keeps is said with its manual's section; nothing is run.

A manual is data, whoever wrote it. A docbook is parsed with its DOCTYPE dropped: no external entity is resolved (SYSTEM "/etc/passwd" in the test stays unread), no entity the file declares is expanded (a self-referencing one stays a word, the expansion capped), only kdoctools' quoted entities are used; a file the manual includes must be a plain name in the same folder, one level deep, not a link, at most 2 MB. A program's `--help` runs only for a program of Aurora Desktop's general library (an executable under /usr/bin), with a clean environment and no display; never for a name from a page or a person. What a model then says about a section is kept only where the section says it literally (kno_manual_anchor).

Stage 4b (the real desktop) is designed, not built: docs/local/N157_4b_progetto_v2.md, two independent reviews (MAJOR, then MINOR). Its rules to come: no trusted run on the real desktop, always the phone; a brake that latches at root on disk, on its own socket; the owner's own program never touched. C834 closed: on the virtual desktop a path is checked for hidden pieces only under its allowed folder (that folder is under ~/.local).

## The runner (N157 stage 4a, M385)

After the owner's yes (or for a trusted procedure), root hands the run to the owner's runner, never through Aurora: the
runner connects to root's second socket (/run/aurora-desk/runner.sock, 0660 root:<the owner's group>; root serves only
the owner's uid and the latest connection), and gets a sealed memfd with the record root signed (its own type, the
target inside) and the procedure's bytes; it checks the seals, that it is a memfd, the signature, the type, the
sha256 and the target. For now the target is the virtual desktop, drawn in a window of the owner's screen; on it a
procedure writes only in ~/.local/state/aurora-desk/virtual, never the real Documenti (root's check_path). The
verifier answers in threads under one lock (50 parallel answers with the same ρ deliver once). What the runner
reports reaches Aurora through root, bounded and filtered; what a procedure read is said in the chat as quoted data.
In the window the bench's guard still refuses every GPU device to its processes but one: KWin may hold the render
node of a GPU that is not an NVIDIA one (drawing only, no screen, no mode setting: C830); the screen's own device and
the GPUs of Aurora's model stay refused.
The chat's bar (GET /v1/aurora/desk/now, admin only) shows only the procedure's id and root's filtered step fields
(step, of, name, state): never what the program's screen showed.
Not yet: the real desktop, the brake by Meta+Esc (closing the window stops it), the keymap for accents, the
screenshots.

## The phone's approval key (N157 stage 3, M383–M384)

The phone makes its approval key in Android's Keystore (StrongBox when present): it never leaves the phone, every use
needs the owner's fingerprint or PIN, a new fingerprint kills it. Root trusts it only after `sudo aurora-root desk
phone` has checked its attestation: the chain up to one of Google's roots (desk/attest_roots.json, the owner's signed
list), none of it in Google's revocation list (fetched fresh; unreachable = refused), the key in the phone's hardware,
an EC signing key with auth at every use, a locked bootloader and a verified boot, the challenge of this installation
and this verifier's key, the app org.aurora.app signed with the certificate root read from the APK `app build` made in
its private folder (a signer that changes is refused unless the owner says --new-signer); then the owner compares the
fingerprint by eye. Aurora only carries: R signed by the verifier (the phone checks it with the key it pinned at
pairing, the fingerprint compared with the terminal's), ρ signed by the phone (the verifier checks it once). Every
week Aurora checks Google's roots (a changed, valid list is written but counts only after the owner's signature — never
a new root without it) and the revocation list against the paired phone (revoked = said in the chat). Not measured on
a real phone yet.

## The desktop verifier's socket (N157 stage 2, M377)

Aurora (the account aurora) asks root's verifier to run a procedure on the owner's desktop only through
/run/aurora-desk/verifier.sock, held by systemd (0660 root:aurora); the kernel says who asks (SO_PEERCRED; on a system that cannot say, nobody is served: C824), and any
other uid is refused before a byte is read. The service runs from root's signed copy with no network, a read-only
system, only CAP_DAC_READ_SEARCH, 256 MB and 16 tasks at most; one JSON line within one 5 s deadline; ids strictly
under the signed library and 256 KB at most; its log rate- and size-capped. The procedure's bytes are never handed back
to the caller. Approval needs the phone's ECDSA signature over that very summary, once, before its 120 s; no phone is
paired yet (the app's screens exist since 2 Dec, M383, but the delivery through Aurora and root's check of the phone's attestation are not built), so only a trusted procedure of the owner's signed list could pass — and nothing
runs keys yet. `sudo aurora-root desk pair` makes the verifier's key in /etc/aurora/desk (root only) and prints only
its public key and fingerprint: no secret on the screen. Reviewed by an independent AI reviewer: 10 points fixed the
same day (C819 among them, stage 1's).

Stage 4b part (a) (4 Dec, M410): the real desktop is a target only when the owner turns it on
(`sudo aurora-root desk target desktop on|off`; default: the virtual desktop only); there a procedure may only press,
read and wait, a trusted one still goes to the phone, a record expires 30 s after delivery, one run at a time. The
brake: Meta+Alt+Esc or «Ferma» in Aurora Desktop pulls a latch root keeps on disk (it survives restarts; «Rendi
fidata» does not lift it) and closes every run's brake descriptor; Aurora Desktop kills the runner's unit (root's
caged verifier cannot, C852); without Aurora Desktop's heartbeat every 5 s root refuses the real desktop. The latch is
lifted only by `aurora-root desk rearm`, from the window through pkexec (the owner's password). Its socket
(brake.sock) answers the owner's uid only.
Accepted residual (C857, the owner's choice): while KDE blocks global shortcuts (a shortcut being recorded, an
application that inhibits them) the key does not arrive; «Ferma» in Aurora Desktop's tray still pulls the brake.

Stage 4b part (b) (4 Dec, M413, measured on the virtual desktop's bench only): in real mode lib_run acts only on the
instance it launched, by its pid (its AT-SPI roots and popups, its close), the program with an empty temporary config
(the owner's kcalcrc never read nor written); before every action, each key of press_each too, it checks the brake's
descriptor, the screen lock (ScreenSaver.GetActive; unknown = locked) and that the node is that pid's, else it stops;
after typing an expression it compares the display before «=», so a key of the owner's that lands in the window stops
the run. It takes the desktop's addresses only from the runner (N157_REAL_*), never from what it inherits. The brake's
D-Bus calls were reviewed after C854 (whose cause, found on the bench: a one-int key sequence aborts KWin): the brake
sends no key sequence, never an empty component, short timeouts, no activation, no call storm. Limit (C857): while KDE
blocks global shortcuts the key does not brake; «Ferma» in the tray still does.

## Tokens in a request's URL (C820)

Graph (Facebook, Instagram) takes the page token as a URL parameter, and httpx's INFO lines print whole URLs: the
facebook plugin's log held its token. A plugin that puts a token in a URL keeps httpx's INFO lines off; a test checks
every plugin for it. The logs written before were cleaned the same day (the token's characters only); the token kept, the owner's choice.

## The phone app's build (C749, C822)

The app's signing key and its password are the owner's (0600, a 0700 folder); its tools the owner's, writable by
nobody else. Since C822 the app is built and signed only through `sudo aurora-root app build`: root checks the
owner's signature, copies build.py and the app's sources into its own copy and runs that copy as the owner, with the
system's Python, an environment written out, a private work folder outside the repository (nothing of the build can be
swapped between two steps) and the key's password read from its file (never on a command line, where every account
could read it). A build started from the repository refuses once aurora-root is installed. Root's copy also keeps the
owner's signed code list beside it (C823), checked with the owner's key, which the desktop verifier and this build read.

## 3D printers per user (N180 phase A, M417)

Each user's printers live in their own state folder, sealed with their key (sys_seal, «state»); the access code is a
password: never in a log, an exception or an answer of the API (the page sees only «set», «empty» or «the published
default»), and the admin's list shows who has which printer, never a code. The first driver's family (a LAN-only MQTT
printer family) speaks **plain text on the LAN**: MQTT 3.1.1 on 1883 and HTTP on 80 without TLS, and an unchanged code
is a published default — anyone on that network can read the traffic and drive the printer. The page says so and
warns when the default or no code is in use; the advice is a code on the printer and a separate network for devices.
**Network policy «user's printer»** (prt_net, beside the signed net_pinned, which stays as it was): a printer's address
must be private (RFC 1918 or fc00::/7), saved by the user; a name is resolved once at save time (every answer
private) and again at every call, where it must still answer the saved address; every connection is made to that
address, never to a name. Loopback, link-local, public addresses and a name that moved are refused. A user reaches
only their own printers (another user's id is «not found» on every route). **A print starts only after the user's
approval** (an Approvals card, kind printer_start, run on the same printer at the same address); pause, resume and stop
go at once, because they make things safer. A forged plugin never gets a printer: the driver is core code. Aurora keeps
one MQTT connection per printer (the family accepts about 4 clients) and closes it after two idle minutes.

**Phase B (M418): slicing and sending.** The slicer is a program Aurora starts: its command line is a machine setting (AURORA_SLICER_CMD, the admin's alone — like any program path, whoever sets it chooses what runs), given only files (the job's temporary folder and the presets' folder, read-only), no shell; the default runs the system-wide Flatpak with `--unshare=network`, so the slicer has no network. On the Mac and Windows ports a native slicer's path has no such switch (said in the setting). A job lives in the user's own state folder, never in the project's folder (whose files the agent writes); its names are checked (project and model names, an 8-hex job id), the parts are copied into the job's folder under fixed names. A spool, a printer and a job are the user's own (another user's: «not found» or «not yours»). Sending uploads the file, then asks the print through the same Approvals card: never started before it.

**N189 F1: OpenSCAD written by the local model.** «Progetta da foto» builds code that a model wrote from the user's photos and words, so the code is untrusted. OpenSCAD cannot start a program, but it can read files: `include`, `use`, `import` and `surface` are refused before the run (also inside a comment: strict on purpose), and the file is at most 40 000 characters. OpenSCAD runs in a cage of its own (bwrap, like git's in prj_browse): no network, the homes, `/mnt`, `/run`, `/etc/aurora`, Aurora's code, folder and state hidden, the groups' sockets hidden (C1077), only the version's folder writable, a cleared environment; for at most 180 s, with 3 GB of address space and no core dump. A test reads a real STL outside the version with the check bypassed: refused in the cage, read without it. The photos are re-encoded (upright, at most 2048 px, JPEG) so their EXIF — GPS position, camera serial — is never kept; decoding is refused above 60 megapixels. The photos go to the local model only (`pipeline().llm`: a picture cannot be masked). C1149: when the local model fails 3 tries, the written measures, the corrections and what the photos showed in words go once to the cloud model the owner assigned to the agent, masked (mdl_router: MaskedLLM, only when the owner lifted rule 9 for it); never a photo, and the page says ☁️ on such a version. A design, its files and its versions are the user's own (another user's id: 404); ids are 12 hex characters and the files served are a fixed list (photo, preview, stl, scad by version number). **Known and kept:** where no cage starts (the Mac and Windows ports, a container without user namespaces) only the check and the limits hold; the version's record says `caged`. **N189 F3:** the fit-test slice is OpenSCAD written by Aurora (not by a model) that imports the version's own STL, copied beside it in the new version's folder: built with the check skipped (`trusted`) but in the same cage, which sees only that folder; the copy is removed after the build. The axis, start and thickness are checked numbers. The slicer's weighing uses Aurora's presets (prt_slice: no network), in a folder of the design removed afterwards. The reviewer (F2) is the local model: it sees the photos, so it is never the cloud's.

**Phase C (M432): the slicer installed and updated.** Installed by root only, from root's signed copy (`sudo
aurora-root install slicer`, asked by install.sh): the release page of the version (by default the last one known to
work here; a newer one only by name), exactly one Flatpak bundle for this machine with its sha256 digest, the bundle
downloaded into root's own temporary folder and installed **system-wide** only after its SHA-256 matched — a mismatch
stops before any install; its version read back from flatpak. The bundle, not the app store's build: the digest
published with the release checks the vendor's own bytes; a store's build is another build whose link to a release
cannot be checked here. Aurora's presets of that version are built by root from the vendor's profile sources of the
release's tag, each file checked against the tag's git tree (a copy the services fetched is used only where its bytes
match), into /var/lib/aurora-slicer (root's, 0755/0644); the record installed.json is read by the services only when it
is root's and not writable by others. The services then run `flatpak run --system --unshare=network` with the job's
folder alone (the presets are copied into it): never a user's Flatpak, never the network. Uninstall touches the
system's installation only, and removes the runtime and Flathub only when this step added them and no other system app
uses the runtime. **Updates**: a weekly check reads the release page; a newer version's presets are built beside the
current ones and a trial copy is installed for the services' account only (`--user`, bundle checked the same way); the
same invented models are sliced by both and compared within tolerances frozen before measuring; only when they agree
the admin gets an Approvals card, and his yes gives a command card: the switch is root's step with the version.
Aurora never switches by herself, and what prints is always what root installed. Not measured: the real root step,
the system Flatpak inside aurora-api's confinement, the trial copy's install as the services' account.

**The «Community» tab and the Downloads watcher (20 Dec).** The WebUI's policy (net_https.csp, the same from the API
and from Caddy) gains `frame-src 'self' <origin>` only while AURORA_PRINT_LIBRARY_URL is set, and only that site's
origin (https, a plain host and an optional port; anything else — http, a user and password, quotes, spaces — leaves
the policy as it was); nothing else changes: `script-src` and `connect-src` stay `'self'`, `frame-ancestors 'none'`
and X-Frame-Options DENY still keep Aurora itself out of any frame. The site runs in the frame under its own origin,
sandboxed (`allow-scripts allow-same-origin allow-forms allow-popups allow-downloads`): it cannot reach Aurora's page,
and Aurora's page cannot read it. Aurora never fetches, lists or downloads from the site (its terms forbid automated
access): the person browses and downloads, and «Apri in una scheda nuova» opens it in their own browser. The desktop
app (desk/app/web.py) still blocks every host but Aurora's, so there the frame stays empty and the new-tab button is
the way. The downloaded file lands in the device's Downloads; on the PC where Aurora runs, **Aurora Desktop** (running
as the person, member of the services' group) moves it into `usr/<user>/3d_models/`: only the folder named in the
manifest the API writes from that user's own settings, only when it is inside the person's home, only model files
(.stl/.3mf/.obj/.step, or a zip of them whose members are taken by their own names, never a path or a link, at most 50
and under the size cap), copied, checked (SHA-256, or the zip's CRC), then the original removed (kept if asked).
Aurora's folder is read from root's own /etc/aurora/root.conf (root's, not writable by others). The services'
account gets no access to the person's home; no new system account, no network for the desk.

**Live view (20 Dec).** GET /v1/aurora/printers/{pid}/stream relays the printer's MJPEG: the same checks as /frame
(the user's own printer, its pinned private address; another user's id is «not found»), one connection to the printer
per printer whatever the number of viewers (at most 6, then 429; at most 15 frames a second), closed 5 s after the last
viewer, the frames stopped when the caller's right ends (core_guard.live). The page gets frames, never the printer's
address or its stream's URL.

## The security audit of 4 Dec, phase 2: the fixes (N176, M425, C875–C887)

The audit of the whole of Aurora (phase 1, private) found 2 high, 8 medium and 14 low points; phase 2 fixed both high
ones, six of the medium and five of the low, each with a test that failed on the code before and passes now
(predictions frozen first). **The plugins' cage hides the account's group sockets** (C875, H2): `/` is bound
read-only, and a read-only bind does not stop connect() on a unix socket — every plugin could reach Evidentia's API
socket (its group, evidentia-api, is one of the services' account's) and, without the user header, read the owner's
case files. Now every folder of the system's data places (/var/lib, /var/opt, /var/spool, /var/cache, /srv, /opt)
owned by one of the account's supplementary groups, and every socket of such a group one level inside them, is hidden
(a tmpfs, /dev/null), Evidentia's folder always; only Evidentia's own signed plugin sees its folder again. Abstract
sockets, for the plugins that share the host's network, are not covered (to verify). **The .venv is checked every
time** (C876, H1): a group- or world-writable entry makes `aurora-root verify` fail — publish, install and uninstall stop
as they stop for unsigned code — and is a red line of the health page with the command (`chmod -R g-w,o-w .venv`);
the installer, the relocation and the voices' installers run pip under umask 022. **The forge's test** (C877, C878,
M2, M3) never starts unapproved code with the cage off, and runs it under the update's rules (no host, no network, no
writable folder, none of its settings' secrets). **The house's commands are an allow-list** (C879, M5): a service on a
light, the climate, a media player, a fan and a few other comfort kinds goes by AURORA_HA_COMMANDS; one on any other
kind — a switch, a button, a valve, a script, a scene, an automation, homeassistant.restart — waits for the owner's
yes unless he tagged that entity safe (AURORA_HA_SAFE_ENTITIES, empty by default); locks, alarms and covers keep their
own rules and cannot be tagged. **This changes what runs without approval**: a plug or a scene asked in the chat now
waits too, until it is tagged. **Uploads** (C880, M6): the decrypted cache is keyed by person, file and time, under a
lock. **The GitHub plugin's program** (C881, M7) is pinned in its signed manifest (program_sha256, per platform) and
hashed at every start (again only when its identity or time changed); a platform with no pin is said once in the log
and runs (the ports, another CPU). Between the check and the exec a swap is still possible (seconds). **A forged
plugin's user-scoped URL** (C882, M8) follows net_pinned's rule through the proxy: the admin's own addresses as before;
another user's the internet only, the house only when the admin set the same host and port, this machine never.
**Low points**: pkexec reaches only the desktop window's actions of aurora-root (desk approve, trust, untrust, rearm,
target) and never `--yes` (C883, L1); the polkit rule lets the account only start root's oneshots — the restore, the
NAS mount, Evidentia's NAS and backup — never stop one half done (C884, L2); aurora-reset.service has the common
hardening block (C885, L11); aurora-nft refuses an octet with a leading zero (C886, L4: the audit's example
«0177.0.0.1» was wrong, four digits never passed; «010.0.0.5» did, read as 8.0.0.5 by the never-list's arithmetic);
a LAN printer's answers are bounded (C887, L9: the upload's reply read to 64 KiB, the discovery answered only from the
printer's address and its serial of letters and digits, the merged state at most 256 KiB). Left to the owner or to
later work: ProtectHome=tmpfs for the units (M1), a restore confirmed by something root can check (M4), the tunnel's
installer (L3), printers on any LAN address (L5), remote MCP servers pinned (L6), one request per proxied connection
(L7), the arguments' secret filter (L8), the firewall quarantine's protected list (L10), root parsing the account's
files (L12), an MCP server's read paths (L13), X-Forwarded-For on loopback (L14), C849 (built 4 Dec, below) and the owner's key on the
disk (I1).

## The security audit of 4 Dec, phase 3: every hole closed (N176, M426–M427, C890–C904)

Phase 3 closed what phase 2 left, each with a test that failed on the code before and passes now (predictions frozen
first). Four of them carry **the owner's defaults of 4 Dec** — chosen for him, his to change.
**Printers on the admin's list** (C898, L5): a user who is not the admin keeps a printer only on an address the admin
approved — a per-machine list he edits on the printers' admin page — checked when saved and at every call (an address
taken off the list stops its printers at once). The admin may use any private address but this server's own, the
default gateway, the firewall and AURORA_DEFENCE_PROTECTED; his printers saved before keep working.
**A restore from the page writes only what the services could write** (C899, M4): .env, the signed MANIFEST, the app's
signing keys (sys/app/keys) and anything the services' account cannot write by its own modes are restored only when the
owner's paired phone signed that very request (the key root keeps from the desk pairing; within 10 minutes; a nonce
used once) — or by the owner in a terminal (`sudo aurora-root restore --apply …`, never limited). A plain request from
the page leaves those files as they are, today's and the backup's, and says so. The phone app has no restore screen
yet: until it has, the rest of a restore is the terminal's.
**The homes hidden from the services** (C900, M1): every unit the services' account runs has ProtectHome=tmpfs — /home,
/root and /run/user are empty for it — with the installation bound back and, read-only, only what a service reads in a
home: the paths the settings name (the Claude CLI, the astro darks folder…) with their links' targets, and the places
the users' projects link to (a data folder kept outside Aurora, a project's Python). Before, the account read every
world-readable file of the owner's home. **Needs** `sudo aurora-root install systemd`.
**The plugins import root's signed core** (C901, C849's intermediate step): where root's copy exists, a plugin's
PYTHONPATH is /usr/local/lib/aurora/sys/core, the code as the owner signed it, not the tree the account writes; the
tree only where there is no copy (the ports, Docker, a first install), a warning in Health. The .venv is the owner's
since C876, so the account no longer writes the libraries either.
**The signed plugins run on root's own venv** (C849, 4 Dec): `sudo aurora-root sign` builds /usr/local/lib/aurora-venv
after root's copy — the system's interpreter (`venv --without-pip`) and only the libraries the signed plugins need (read
from their code and the core, never run), copied from the owner's .venv file by file, each checked against its RECORD,
refused whole when the .venv is writable by the group or by all; no network, no pip, nothing of the .venv run by root.
A plugin starts on it only when it is root's alone and every file has the SHA-256 root recorded; otherwise on the .venv,
with a yellow «plugin: venv» line naming it and why — a plugin never fails to start because of it. Not on it: Aurora's
own plugins (their code is the account's anyway), projects and self (they run pip and the tests on Aurora's own
environment), the services (their units unchanged), the ports. A library the parsing cannot see comes from the .venv
behind root's copies (C948: 0 at import, M441). Off at once: AURORA_PLUGIN_ROOT_VENV=0.
**The other points.** The forged plugins' proxy carries one plain-HTTP request per connection, a chunked body refused
(C890, L7). The arguments' secret filter is **best effort**: a secret verbatim, as JSON escapes it, or in base64
(standard or URL-safe, inside a longer text) refuses the call; a split or otherwise re-encoded secret still passes —
the cage and the approvals are the limits that hold (C891, L8). An owner's MCP server never reads inside a person's
home (C892, L13). A firewall quarantine never isolates a protected address (C893, L10). Root's NAS mount takes the
admin's name from the API's request, else reads the users' store in SQLite's defensive mode, from a real table only
(C894, L12); the .env root's oneshots read stays parsed as text, its values checked. A remote MCP server is dialled at
the address checked once, the name kept for Host and TLS (C895, L6). **X-Forwarded-For is believed only from the HTTPS
edge's own socket** (C896, L14): the API also listens on a unix socket in its state folder (0660, hidden in every
cage), Caddy goes there first and to the port only while the socket does not answer; on the port the caller is its own
peer, whatever header it sends — a local process naming another address counts as the local process (C568's ceiling,
never firewalled). The tunnel's installer reads the state folder with root's own copy of the code, holds it to a plain
folder of Aurora's with no link, makes the token's folder as the account and chowns nothing (C897, L3; **needs**
`sudo aurora-root install tunnel`). Phase 2's cage rule was tried through the host's own start of a plugin (C902).
**What stays**, said: the owner's signing key on this disk until he moves it (I1, «The owner's private key off the
machine»; the documented `--key` did not exist, C904); abstract sockets for the plugins that share the host's network
(not verified); a swap of a pinned program or of a plugin's file between the check and the start (seconds); the .env
parsed by root's oneshots; the owner's private local plugins that put the tree first on their own path.

## Sleep from the WebUI (N183, M459)

😴 Nanna adds three routes, **the admin's alone** (`admin_only`: a user gets 403, tested): GET/POST
/v1/aurora/sleep and POST /v1/aurora/wake. **No new privilege**: the services' account stops and starts aurora-llm and
aurora-models through the polkit rule it already had (50-aurora.rules, start/stop/restart of Aurora's own units, as
mdl_modes.reasoner and the picture swap since C486); no file protected by the ethics code changed. The state is a file
in the status folder that the services' account writes; a file that cannot be read keeps her asleep (the GPUs stay
free, the owner wakes her from the page). **Privacy:** while she sleeps the chat says so and stops — a local step is
never moved to a cloud model in her place (the chat's answer pipeline is not run at all; another route whose role
the owner had already given to a cloud provider keeps the provider he chose, and every local step raises the reason). What a person with the admin's session can do is what they could already do (switch the
local reasoner off from 🧠 Modelli); the sleep is undone from the same page.

N184 step 3b and N186 (13 Dec): **a second caller of the same sleep, no new route nor privilege.** With
AURORA_STORY_3D «sleep» the admin's video (the scheduled routine, or the admin's own request; never a user's) calls
sys_sleep in-process, signed «video (N184)», and wakes her in a `finally`; a sleep that is not its own is never woken
nor its GPUs used. Only the job that put her to sleep may take the GPU lock while she sleeps (`gpu_lock(asleep_ok)`).
While she is busy a question is told what she is doing from the job's own generic label (another user's job without
its title, C992) and waits; nothing goes to a cloud model meanwhile.

## The security audit of 27 Dec (after N197 F3–F7; C1137–C1146, M496)

Three reviews, read-only, each finding checked again before its fix: the minors' layer (a kid or a teen trying to get
round their limits, a non-admin reading minors' data, the parent's assistance, prompt injection on the judges), the
live machine (sockets, modes, the unauthenticated API, secrets in the tree, units), and C1116's race.

| | finding | state |
|---|---|---|
| C1138 high | a kid's trace showed the model's unjudged words (verified/dropped sentences, thoughts, pages read) | closed: the words blanked for kids and pre-teens |
| C1137 | the owner's scripts wrote through links in folders the services' account writes (i18n_align, doc_callmap) | closed: sys_owner_write |
| C1139 | the hours' door matched by prefix | closed: whole paths |
| C1140 | the parent approved a held action seeing the model's reason, not the arguments | closed: the arguments shown |
| C1141 | a minor's routines unchecked and out of hours | closed: checked like a question |
| C1142 | the voice call skipped the hours and the assistance's INSIDE | closed (the phone's own actions: C1146, closed) |
| C1143 | the judges' texts unfenced (injection) | closed: random markers; measured on injected cases |
| C1144 | a parent named in passing silenced the parents' alert | closed: the model asked who hurts |
| C1145 | 8 forged plugins and .gitignore published unsigned | closed (owner: sign them): signed like the code, still run under their contract |
| C1116 | the publication runs files the services' account can rewrite (wider: dev_publish.sh read in pieces) | closed: the publication runs from `verify --export`'s copy, the mirror's code checked against the signature; an update by install.sh holds the services' account (no process of it) from `verify` to step 12; uninstall.sh runs no tree file as the owner |

Sound: every write route of the age data is admin-only (also for the admin inside a minor's account); a minor cannot
grant, revoke or decide parental control nor a parent's approval; INSIDE only from the admin's device session; the
family pages admin-only, a family-named record without its message; risk.jsonl 0600, one JSON line each; no DOM XSS in
the family page, the trace or the banner (textContent only); the API answers 401 to every data endpoint without
credentials, no /docs nor /openapi.json; the services' internals on 127.0.0.1 only; aurora-api and the long units as
«aurora» with NoNewPrivileges, ProtectSystem=strict, PrivateTmp, no capabilities; root's units run root-owned copies;
no real key, token or private key in the tree. Known and kept by design: the code tree is writable by the services'
account (Aurora's approved changes, the forge, i18n write it; the signature covers the protected files and the code
manifest; the publication runs from a verified copy, C1116-P; an update by install.sh holds the services' account from the check to step 12, C1116); a minor's message with a play word («nel gioco…») is left to the judge
(decision 9: weigh a child's words). Not measured: the dependencies' CVEs (pip-audit would send the list online:
the versions are in requirements.lock), Caddy's answers on the LAN, the nft rule set.

## The security audit of 28 Dec (after N189 F1–F3 and the 3D trash; C1151–C1156)

One independent read-only review of the new code (the design pages, the OpenSCAD cage, the checks, the reviewer, the
slice and the weighing, the trash), each finding reproduced before its fix; and the live machine from the LAN.

| | finding | state |
|---|---|---|
| C1151 medium | a comment between `import`/`surface` and its bracket passed the check of the model's OpenSCAD | closed: also checked on the code without comments |
| C1152 medium | OpenSCAD's messages read whole into the API's memory | closed: into a file under a size limit, the tail read |
| C1153 medium | no size limit on the STL, read whole afterwards; builds in parallel without bound | closed: 64 MB per file, at most 2 runs at once |
| C1154 low | trashing a model could take its folder's subfolders and notes along, unlisted | closed: only a model's own folder, what goes along named |
| C1155 low | restore trusted the names in a hand-editable record | closed: bare names, the place resolved inside the folder |
| C1156 low | design.json written without one lock: lost versions, one number taken twice | closed: one lock, the claim marked «working» |

Sound: every route of the designs and the trash behind the login and the user's own folder (another's id: 404);
design, trash and version ids checked by pattern or as integers, files served from a fixed list, no link followed;
the slice's numbers checked and written as numbers; the photos capped before decoding and kept without EXIF; the two
pages build everything with textContent. From the LAN: the site answers 401 to every data path without credentials,
404 to /docs and /openapi.json, port 80 redirects; asked by bare IP address Caddy answers an empty page (no site
matches). Not measured: the nft rule set (needs root), the slicer's own resource use (it runs with a time limit), the
dependencies' CVEs.

## The security audit of 28 Dec, second pass (after N189 F4, N191, N192, N196, N198, N200; C1162–C1165)

Three independent read-only reviews: the printer code of the day, the antivirus, the whole API surface (603 routes
behind the login, admin or a feature's access; the 12 without are public on purpose and carry their own proof).

| | finding | state |
|---|---|---|
| C1165 medium | root scanned the inbox's file by path: the services' account could swap it for a link before the scan | closed: one descriptor, no link, one name, the inbox owner's plain file, root's own copy scanned |
| C1165 medium | a fifth file while four archives were scanned was refused by the socket and let in | closed: the client waits for one of four slots |
| C1162 high | a stretched picture made into a lithophane, or a model of many loose pieces checked, could exhaust the memory | closed: the picture checked on its header, the pieces counted before any mask, passes bounded |
| C1162 medium | the manual reader: no memory or page-size ceiling, any number at once | closed: limits per program, 2 500 px pages, one read at a time |
| C1163 low | a notification to another person written in the sender's page language | closed: the page's language only for the person who drew it |
| C1164 low | a user given Evidentia could list the admin's source folders | closed: admin-only |
| C1165 low | lost or forged log news, an icon redirect followed before its check, a broad helper unit | closed: first 200 and the offset reached, rotation read, names taken out, net_public, unit hardened |
| C1162 low | a quote's first 60 letters enough, a redirect to http, comparisons in parallel, a quadratic download | closed |

Sound: SSRF in net_public (every hop checked, the connection pinned to the address checked, the name verified by TLS);
no command line built from a user's text; names stripped and checked; every printer route in the user's own records;
the three new pages with textContent only; the root helper's request line (anchored patterns, quoted values, no glob);
policy XML through expat (no external entities); the icon a bitmap served with CSP none. Not measured: the helper's
copy live (needs `sudo aurora-root install avscan`), the system's expat version, whether the product logs newlines in
names, a reduced capability set for the scanner, the add-on routers other than Evidentia's.

**N200 F1: the antivirus on received files (28 Dec).** The antivirus' command line runs only as root and Aurora's
services cannot use sudo, so root's helper (aurora-avscan, installed by `sudo aurora-root install avscan` from the signed
copy) answers on a socket only the services' group opens, one request per connection: it reads one name of 32 hex
characters, never a path, and scans that file of Aurora's inbox (`sys/status/avscan`, its place written by root in
/etc/aurora/avscan-inbox; inbox and file refused when they are links). The helper's unit is read-only everywhere but the
antivirus' own folder and stops after 300 s. The worst a compromised services' account gets from it: «clean» or
«threat» about a file it already had. No sudoers rule. Aurora writes the copy herself (0640, O_EXCL, no link followed)
and removes it after the answer. A threat is refused before anything is kept and traced (security.avscan); a file the
antivirus could not check (password-protected, an error, the helper missing) is let in and logged with AURORA_AVSCAN=auto,
refused with «required». The console's exclusions do not apply to command-line scans (the vendor's documentation).
Since 29 Dec (C1172) every file received and kept meets it, not only the chat's: the health documents and the project
tables also by their reputation (sec_filecheck.gate), the project covers and the plugins' icons before the image decoder
reads them (sec_filecheck.avscan). The interpreter's speech is decoded and never kept: not scanned. The quarantine's own
rescans are news, not detections (C1171).
Live 28 Dec: installed by the owner, a harmless file «clean». F2 (the logs, option A; product-neutral on the owner's word: a driver per product, Sophos and ClamAV, each from its documentation): the helper also reads the antivirus' own logs from an inode and offset Aurora gives (three fixed files, no path from her), answering only the new lines that speak of a detection or a quarantine, printable and cut; a compromised services' account learns what the antivirus found on this machine, nothing else. F3 (the page): the helper also answers «health», «exclusions» (the values under any element or key that names an exclusion in the product's policy files — read by name, the format being the vendor's) and «scans»; nothing written. The vendor's icon is the one outgoing request: a plain GET of the driver's fixed home page and of the icon it declares, weekly, a generic browser name, bitmap only (an SVG could carry a script; served with CSP none and nosniff). A file tried from the page is scanned like a received one and never kept. Measured live: M501 (EICAR refused in 0.22 s). Not measured: the page's figures on this machine before the helper is installed again.
