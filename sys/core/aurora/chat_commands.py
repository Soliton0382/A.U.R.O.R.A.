# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The chat's «/» commands (the owner, 26 Nov: «se nella chat metto / non vengono elencati gli strumenti… utile nel
caso si voglia una cosa specifica; la cosa migliore è il routing automatico»; then «aggiungere anche tutto il resto
che potrebbe essere utile nel menu /»): a way to ask for one tool by name, the automatic routing staying the default.

Each command names what does the work: «agent» (the tools' agent, told which tool or plugin to use), «arxiv» (the
arXiv agent: papers searched and imported), «lean» (kno_prove_chat's own: never handled here). A command tied to a
plugin is listed only while that plugin is available (connected, configured, no error). The WebUI's composer lists
them when a message starts with «/» (GET /v1/aurora/chat/commands); core_route.answer_or_acquire acts on them."""
from __future__ import annotations

import re

#           cmd            aliases                kind     plugin         hint for the agent (English)
_C = [
    ("/calcola", ("calc", "compute"), "agent", None, "the compute tool",
     "Calcola invece di ricordare: un programma Python nella gabbia (numpy, scipy, sympy)",
     "Compute instead of remembering: a Python program in the cage (numpy, scipy, sympy)",
     "/calcola frequenza di risonanza di un LC con 10 mH e 1 µF"),
    ("/fem", (), "agent", None, "the compute tool with fem=true (FEniCSx: first a case whose exact solution is known, "
     "then the problem)",
     "Elementi finiti con FEniCSx (Poisson, magnetostatica, correnti parassite, calore)",
     "Finite elements with FEniCSx (Poisson, magnetostatics, eddy currents, heat)",
     "/fem temperatura in una piastra quadrata con un lato a 100 °C e gli altri a 0"),
    ("/lean", (), "lean", None, "", "Dimostrazione formale con Lean 4 + Mathlib, verificata da Aurora",
     "A formal proof with Lean 4 + Mathlib, checked by Aurora", "/lean la somma di due numeri pari è pari"),
    ("/arxiv", ("paper",), "arxiv", None, "", "Cerca articoli su arXiv e li porta nel vault, con le fonti",
     "Search arXiv and bring the papers into the vault, with sources", "/arxiv magnon squeezing YIG"),
    ("/cerca", ("web",), "agent", "web", "the web plugin's search, then read the best pages",
     "Cerca sul web e leggi le pagine migliori", "Search the web and read the best pages",
     "/cerca orari del museo della scienza di Milano"),
    ("/leggi", ("url",), "agent", "web", "the web plugin's fetch_url on the address given",
     "Leggi una pagina web e riassumila", "Read a web page and sum it up", "/leggi https://esempio.it/articolo"),
    ("/immagine", ("foto", "img"), "agent", None, "the create_picture tool",
     "Disegna un'immagine nuova", "Paint a new picture", "/immagine un gatto astronauta, acquerello"),
    ("/pagina", ("grafico", "chart"), "agent", None, "an artifact (an interactive page shown in the chat)",
     "Una pagina interattiva in chat: un grafico, una simulazione, un calcolatore",
     "An interactive page in the chat: a chart, a simulation, a calculator", "/pagina grafico di sin(x)/x da -20 a 20"),
    ("/pdf", ("documento",), "agent", "documents", "the documents plugin's create_pdf",
     "Scrive un documento PDF (marcato come generato da IA)", "Write a PDF document (marked as AI-generated)",
     "/pdf riassunto di quello che ci siamo detti oggi"),
    ("/documento", ("odt", "word"), "agent", "documents", "the documents plugin's create_odt (an editable .odt)",
     "Scrive un documento modificabile (.odt, per Writer e Word)", "Write an editable document (.odt, for Writer and Word)",
     "/documento verbale della riunione di oggi con i punti decisi"),
    ("/traduci", (), "agent", None, "no tool: translate the text faithfully, keeping its layout (lists, headings)",
     "Traduce un testo mantenendone la forma", "Translate a text keeping its layout", "/traduci in inglese: Buongiorno a tutti"),
    ("/confronta", ("diff",), "agent", None, "the compute tool with Python's difflib on the two texts given, then explain "
     "what changed", "Confronta due testi: cosa è cambiato", "Compare two texts: what changed",
     "/confronta «versione A …» con «versione B …»"),
    ("/nota", ("note",), "agent", "notes", "the notes plugin (search, read or write a note)",
     "Le tue note: cerca, leggi, scrivi", "Your notes: search, read, write", "/nota scrivi: comprare il latte"),
    ("/promemoria", ("ricorda", "appuntamento"), "agent", "calendar", "the calendar plugin (an event or a reminder)",
     "Un appuntamento o un promemoria nel calendario", "An event or a reminder in the calendar",
     "/promemoria dentista giovedì alle 15"),
    ("/meteo", (), "agent", "weather", "the weather plugin", "Il meteo: adesso e i prossimi giorni",
     "The weather: now and the next days", "/meteo domani"),
    ("/notizie", ("news",), "agent", "news", "the news plugin", "Le notizie di oggi su un argomento",
     "Today's news on a topic", "/notizie fisica quantistica"),
    ("/email", ("posta",), "agent", "email", "the email plugin (list or read; sending waits for the owner's approval)",
     "La tua posta: le non lette, un messaggio", "Your mail: unread, one message", "/email non lette di oggi"),
    ("/casa", ("ha",), "agent", "homeassistant", "the homeassistant plugin", "La casa: dispositivi, stati, comandi",
     "The house: devices, states, commands", "/casa temperatura del soggiorno"),
    ("/spese", ("soldi",), "agent", "expenses", "the expenses plugin", "Entrate e uscite: registra o riassumi",
     "Income and expenses: record or sum up", "/spese quanto ho speso questo mese"),
    ("/progetto", (), "agent", "projects", "the projects plugin", "I tuoi progetti: elenca, leggi, crea",
     "Your projects: list, read, create", "/progetto elenca i file di vuoto-dinamico"),
    ("/circuito", (), "agent", "circuits", "the circuits plugin (schematic, simulation with ngspice)",
     "Un circuito: schema e simulazione", "A circuit: schematic and simulation", "/circuito filtro RC passa-basso a 1 kHz"),
    ("/cad", (), "agent", "cad", "the cad plugin", "Un pezzo in 3D: modello e disegni", "A 3-D part: model and drawings",
     "/cad staffa a L 40×40×3 mm con due fori da 5"),
    ("/cielo", ("sky",), "agent", "sky", "the sky plugin", "Il cielo di stanotte per le riprese",
     "Tonight's sky for imaging", "/cielo M31 stanotte"),
    ("/ip", (), "agent", "netintel", "the netintel plugin", "Informazioni difensive su un indirizzo IP",
     "Defensive information on an IP address", "/ip 203.0.113.7"),
    ("/link", (), "agent", "linkcheck", "the linkcheck plugin", "La reputazione di un link prima di aprirlo",
     "A link's reputation before opening it", "/link https://esempio.it"),
    ("/desktop", ("desk",), "agent", None, "the desktop_skills tool (read only: what she knows, step by step)",
     "Cosa sai fare sul desktop: le procedure imparate, passo per passo",
     "What she can do on a desktop: the procedures learned, step by step", "/desktop come salvi un file con Kate?"),
    ("/telefono", ("tel",), "agent", None, "the phone (the Aurora app on the owner's phone)",
     "Sul telefono: sveglia, timer, apri, naviga, chiama", "On the phone: alarm, timer, open, navigate, call",
     "/telefono sveglia alle 7"),
    # owner, 30 Dec: «il menù delle capacità ("/") deve essere aggiornato… stampante, astro, av, security, etc»
    ("/stampa", ("stampante", "3d"), "agent", None, "the printer tools (printer_status, printer_library, "
     "printer_prepare, printer_print — started only after the owner's approval card —, printer_command, printer_design)",
     "La stampante 3D: a che punto è, prepara e manda in stampa, progetta un pezzo",
     "The 3-D printer: how far it is, prepare and send a print, design a part", "/stampa a che punto è la stampa?"),
    ("/astro", ("telescopio",), "agent", "astro", "the astro plugin (equipment, darks, nights, collimation, objects)",
     "La tua attrezzatura astro: telescopio, camere, guida, dark, notti, collimazione",
     "Your astro equipment: telescope, cameras, guiding, darks, nights, collimation", "/astro che dark ho a -10 °C?"),
    ("/sicurezza", ("security", "firewall"), "agent", "security", "the security plugin (incidents, firewall traffic, "
     "audit, posture, threat hunt; any firewall change only planned, applied after the owner's approval)",
     "La sicurezza di casa: incidenti, firewall, audit, caccia alle minacce",
     "Home security: incidents, firewall, audit, threat hunting", "/sicurezza incidenti delle ultime 12 ore"),
    ("/antivirus", ("av", "virus"), "agent", None, "the antivirus tools (antivirus_status, antivirus_refresh)",
     "L'antivirus: stato, rilevamenti, file controllati da Aurora",
     "The antivirus: state, detections, files Aurora checked", "/antivirus ci sono rilevamenti aperti?"),
    ("/stato", ("status", "salute-aurora"), "agent", None, "the aurora_health tool (Aurora's own health: services, "
     "disk, GPUs, problems)", "Lo stato di salute di Aurora: servizi, disco, GPU, problemi",
     "Aurora's own health: services, disk, GPUs, problems", "/stato c'è qualcosa che non va?"),
    ("/evidentia", ("indagine",), "agent", "evidentia", "the evidentia plugin (passages, pages, identifiers, leads)",
     "Evidentia: cerca nei documenti, leggi pagine, segui le piste",
     "Evidentia: search the documents, read pages, follow leads", "/evidentia passaggi che citano un bonifico"),
    ("/salute", ("health", "dieta"), "agent", "health", "the health plugin (plans, programmes, medical tests)",
     "La tua salute: dieta, allenamento, esami", "Your health: diet, training, medical tests",
     "/salute cosa mangio stasera?"),
    ("/backup", (), "agent", "backup_files", "the backup_files plugin (destination, files, check) and backup's status",
     "Il backup: stato, cosa contiene, controllo", "The backup: state, contents, check", "/backup l'ultimo è andato bene?"),
    ("/routine", ("routines",), "agent", "routines", "the routines and runs plugins (list, summary, past runs)",
     "Le routine di Aurora e le loro esecuzioni", "Aurora's routines and their runs", "/routine quali sono disattivate?"),
    ("/musica", ("dj",), "agent", "dj", "the dj plugin (styles, tracks, a remix or a mix)",
     "Il DJ: remix e mix dei tuoi brani", "The DJ: remixes and mixes of your tracks", "/musica remix techno del mio ultimo brano"),
    ("/diario", ("diary",), "agent", "diary", "the diary plugin (her last dream, her day)",
     "Il diario di Aurora: il suo ultimo sogno, la sua giornata", "Aurora's diary: her last dream, her day",
     "/diario cosa hai sognato?"),
]
# What an English reader sees (C955): the command's English name (an alias, so it works too) and an English example
_EN = {
    "/calcola": ("/calc", "/calc the resonant frequency of an LC with 10 mH and 1 µF"),
    "/fem": ("/fem", "/fem temperature in a square plate with one side at 100 °C and the others at 0"),
    "/lean": ("/lean", "/lean the sum of two even numbers is even"),
    "/arxiv": ("/arxiv", "/arxiv magnon squeezing YIG"),
    "/cerca": ("/web", "/web opening hours of the science museum in Milan"),
    "/leggi": ("/url", "/url https://example.org/article"),
    "/immagine": ("/img", "/img an astronaut cat, watercolour"),
    "/pagina": ("/chart", "/chart a plot of sin(x)/x from -20 to 20"),
    "/pdf": ("/pdf", "/pdf a summary of what we said today"),
    "/documento": ("/odt", "/odt minutes of today's meeting with the points decided"),
    "/traduci": ("/translate", "/translate into Italian: Good morning everyone"),
    "/confronta": ("/diff", "/diff «version A …» with «version B …»"),
    "/nota": ("/note", "/note write: buy milk"),
    "/promemoria": ("/remind", "/remind dentist on Thursday at 3 pm"),
    "/meteo": ("/weather", "/weather tomorrow"),
    "/notizie": ("/news", "/news quantum physics"),
    "/email": ("/email", "/email unread from today"),
    "/casa": ("/home", "/home living room temperature"),
    "/spese": ("/expenses", "/expenses how much did I spend this month"),
    "/progetto": ("/project", "/project list the files of my-project"),
    "/circuito": ("/circuit", "/circuit an RC low-pass filter at 1 kHz"),
    "/cad": ("/cad", "/cad an L bracket 40×40×3 mm with two 5 mm holes"),
    "/cielo": ("/sky", "/sky M31 tonight"),
    "/ip": ("/ip", "/ip 203.0.113.7"),
    "/link": ("/link", "/link https://example.org"),
    "/desktop": ("/desktop", "/desktop how do you save a file with Kate?"),
    "/telefono": ("/phone", "/phone alarm at 7"),
    "/stampa": ("/print", "/print how far is the print?"),
    "/astro": ("/astro", "/astro which darks do I have at -10 °C?"),
    "/sicurezza": ("/security", "/security incidents of the last 12 hours"),
    "/antivirus": ("/antivirus", "/antivirus any open detections?"),
    "/stato": ("/status", "/status is anything wrong?"),
    "/evidentia": ("/evidentia", "/evidentia passages that mention a transfer"),
    "/salute": ("/health", "/health what do I eat tonight?"),
    "/backup": ("/backup", "/backup did the last one go well?"),
    "/routine": ("/routines", "/routines which ones are off?"),
    "/musica": ("/music", "/music a techno remix of my last track"),
    "/diario": ("/diary", "/diary what did you dream?"),
}
COMMANDS = [{"cmd": c, "aliases": tuple(dict.fromkeys((*a, *([_EN[c][0][1:]] if c in _EN and _EN[c][0] != c else [])))),
             "kind": k, "plugin": p, "hint": h, "it": it, "en": en, "example": ex,
             "cmd_en": _EN.get(c, (c, ex))[0], "example_en": _EN.get(c, (c, ex))[1]}
            for c, a, k, p, h, it, en, ex in _C]
_BY = {n: c for c in COMMANDS for n in (c["cmd"][1:], *c["aliases"])}
WORD = re.compile(r"^\s*/([a-zà-ù]+)\b[\s:,.\-–]*", re.I)


def listing(lang: str = "it", available: set[str] | None = None) -> list[dict]:
    """The commands to show: those whose plugin is available (all built-in ones always)."""
    en = str(lang).startswith("en")
    return [{"cmd": c["cmd_en"] if en else c["cmd"], "text": c["en" if en else "it"],
             "example": c["example_en"] if en else c["example"]} for c in COMMANDS
            if not c["plugin"] or available is None or c["plugin"] in available]


def forced(question: str, available: set[str] | None = None) -> tuple[dict, str] | None:
    """(the command, the rest of the message) for a command this module handles; None for no command, for /lean
    (kno_prove_chat's), and for a command whose plugin is not available (the normal routing answers then)."""
    m = WORD.match(question or "")
    c = _BY.get(m.group(1).lower()) if m else None
    if c is None or c["kind"] == "lean" or (c["plugin"] and available is not None and c["plugin"] not in available):
        return None
    return c, question[m.end():].strip()


def goal(c: dict, rest: str) -> str:
    """The agent's goal: the owner asked for this tool by name."""
    return (f"The owner asked for {c['cmd']} by name: do it with {c['hint']}, then answer in the owner's language from "
            f"what the tool returned (a computation: say it was computed). The request: {rest}")
