<p align="center"><img src="docs/img/banner.svg" alt="A.U.R.O.R.A." width="100%"></p>

<p align="center"><img src="https://img.shields.io/badge/license-Apache--2.0-2a78d6" alt="License"> <img src="https://img.shields.io/badge/python-3.14-1baf7a" alt="Python"> <img src="https://img.shields.io/badge/CUDA-13.4-008300" alt="CUDA"> <img src="https://img.shields.io/badge/Ubuntu-26.04-eb6834" alt="Ubuntu"> <img src="https://img.shields.io/badge/tests-4636%20passed-1baf7a" alt="Tests"> <img src="https://img.shields.io/badge/code-221k%20lines-6a4fd6" alt="Lines of code"> <a href="https://doi.org/10.5281/zenodo.23650856"><img src="https://zenodo.org/badge/DOI/10.5281/zenodo.23650856.svg" alt="DOI"></a></p>

<p align="center">🇮🇹 <b>Italiano</b> · 🇬🇧 <a href="README.en.md">English</a></p>

**Architettura Unificata Risonante per l'Orchestrazione del Ragionamento Autonomo** — un'intelligenza
artificiale locale che unisce il meglio di due mondi: la **solidità di un archivio verificato** (il vault,
che cresce da solo di notte) e la **vastità del web**, tenuti insieme da un sistema che sceglie la fonte
giusta per ogni domanda, la legge, risponde dicendo da dove viene ogni cosa e, quando nessuna fonte
risponde, dice ciò che ricorda **segnandolo come non verificato**. Non un motore di ricerca con l'IA sopra,
non un archivio accademico che tace: Aurora ricorda, sogna, ha un suo stato d'animo misurato, impara di
notte ciò che non sapeva e si ripara con l'approvazione del proprietario.

Tutto gira sulla macchina del proprietario: il ragionatore (llama.cpp), l'encoder e il re-ranker, il
vault, la memoria, la WebUI. Per ogni passaggio si può scegliere un modello cloud (Claude Code, API
Anthropic, OpenAI, Google Gemini, xAI Grok, Mistral, OpenRouter); il codice di condotta lo permette solo
con l'esenzione firmata dal proprietario, e ciò che parte è sempre mascherato (nessuna impostazione lo spegne).

## ✨ Cosa la rende diversa

| | Aurora | un assistente tipico (chat + modello + documenti) |
|---|---|---|
| 🔎 **Verità** | ogni risposta dice da dove viene: ✅ il vault [n], 🌐 il web con il link, ⚠️ «dalla mia memoria, non verificato»; una premessa falsa viene corretta, mai assecondata (6 su 6, M130) | cita le fonti, ma non distingue ciò che ha letto da ciò che ricorda |
| ⚡ **Giusta e veloce** | domande comuni: 70% giuste (prima 16%), mediana 4 s; ripetute: 0,04 s dalla cache (M130) | — |
| 🔎 **Risposte dal vault** | ogni frase di una risposta profonda è verificata sui passaggi del vault; ciò che non è supportato viene tolto (M32: 0 frasi non supportate su 14) | cita le fonti, ma le frasi scritte dal modello non vengono controllate una per una |
| 📏 **Misura** | ogni scelta ha una misura numerata (M1–M328), ogni errore un numero in BUGS.md, ogni limite è scritto | le prestazioni si dichiarano, raramente si misurano in pubblico |
| 🌙 **Vita propria** | consolida i ricordi, pensa quando si annoia, sogna e dipinge il sogno, fa un'autodiagnosi quotidiana dai propri log | si attiva solo quando le scrivi |
| 🛠️ **Si ripara** | corregge il proprio codice in una sandbox, con test, la tua approvazione, test dal vivo e rollback | il codice lo cambia solo lo sviluppatore |
| 🔏 **Regole firmate** | codice di condotta con la chiave della tua installazione: se qualcuno lo modifica senza firma, Aurora non parte | regole nel prompt, modificabili senza traccia |
| 🏠 **Tutto in casa** | modelli, vault, memoria e WebUI sulla tua macchina; il cloud è facoltativo e non riceve dati privati senza la tua firma | spesso i dati passano da un servizio esterno |
| 👁️ **Sensi** | vede dalla webcam e sente dal microfono, in locale | — |
| 🛡️ **Difesa a strati** | fino a tre firewall che si parlano, se li hai configurati: quello della macchina con le esche, quello perimetrale di casa (audit, caccia, blocchi a tempo) e Cloudflare davanti (vede chi c'è dietro i suoi nodi e lo blocca lì; provato dal vivo, M213); e un'esca anche per le prompt injection: ciò che arriva dalla rete viene provato su una finta Aurora prima che lei lo legga (M213, M215, ROADMAP 104) | un firewall, quando c'è; le pagine lette dall'IA arrivano dritte al modello |
| 📜 **Trasparenza** | dichiarazione IA (AI Act art. 50) su testi, immagini e PDF che pubblica | — |

## Cosa fa (ogni riga è testata; i numeri sono in docs/MEASUREMENTS.md)

| **Funzione** | **Come** |
|---|---|
| **Risponde scegliendo la fonte** | prima la **cache** delle risposte verificate (domanda simile: 0,04 s); poi il **tipo** di domanda decide: un **fatto** (chi, quando, quanto) si cerca sul **web** (DuckDuckGo e altri motori, senza chiave: esce solo una query sull'argomento, mascherata), una **spiegazione** si legge nel **vault**, un **caso** con più problemi va nel **percorso profondo** (diviso nei suoi problemi, norme cercate per numero, ogni frase verificata). Una lettura sola, con le fonti; nessuna fonte → la sua memoria segnata ⚠️. Su 50 domande reali (MKQA): 70% giuste, prima 16% (M130) |
| **Modalità di pensiero** | 🧠 in chat: ⚡ leggera, ⚖️ media, 🔬 profonda, 🤖 auto (predefinita: parte leggera e approfondisce solo quando serve); la traccia dice quale strada ha preso e perché |
| **Fonti** | ⚙️ → 📚: 🤖 automatiche (come sempre), ⚖️ legale (solo le norme del vault, con la nota «non è un parere legale»), oppure medicina, scienze, tecnologia, storia e società, economia, cultura generale, anche insieme; la risposta dice dove ha cercato. Dal vivo: ⚖️ legale, i giorni per restituire un acquisto online, l'art. 52 del d.lgs. 206/2005 trovato per numero in 50,1 s; 🩺 medicina in 30,3 s; 🤖 automatiche come prima (M323) |
| **Risponde dal vault** | il percorso completo per le spiegazioni e i casi: smistamento (un solo token: 0,32 s, M199) → traduzione → ricerca **ibrida** (vettori + parole della domanda, BM25, poi il re-ranker su tutti i domini: M200) → estrazione per dominio → sintesi → **ogni frase verificata sui passaggi** → fonti (M32: 0 frasi non supportate su 14 passano) |
| **Cancello legale** | le leggi italiane entrano in una risposta solo se la domanda le chiede. La domanda tradotta in inglese si confronta con il centro del dominio delle leggi e con quello del dominio più vicino: sopra la soglia (−0,01) le norme entrano, sotto restano fuori; vicino alla soglia (±0,05) e per le domande di seguito decide il modello locale con un solo token, leggendo gli ultimi turni. Un articolo o un atto citato («art. 2043 c.c.») è sempre una domanda legale. Nessun modello in più: usa i vettori che Aurora calcola già, 20 ms a domanda. Su domande inventate e congelate prima della misura: domande non legali con norme nella risposta da 8 a 1 su 87, domande legali lasciate passare 42 su 42 (M318, M320) |
| **Vault di solitoni** | shard SQLite, conoscenza e memoria separate, deduplica per hash del contenuto, ricerca vettoriale esatta sotto i 250k vettori per dominio, HNSW sopra (M30) |
| **Memoria** | turni a breve termine, memorie di sessione a lungo termine scritte di notte, richiamo per significato su tutta la memoria, senza limite di tempo, date etichettate dall'orologio |
| **Sinapsi** | collegamenti fra conoscenze di domini diversi (un modello fisico ↔ uno biologico, Kafka ↔ l'esistenzialismo): crescono di notte dove la somiglianza è forte (≥ 0,72, il 5% più alto), si rafforzano quando due passaggi vengono citati insieme, si indeboliscono se non usati; nella ricerca portano in gara i passaggi collegati, sceglie sempre il re-ranker |
| **Ciclo autonomo** | consolidamento, pensieri quando si annoia, un **sogno notturno dipinto con SDXL-Lightning** (marcato come IA), un'autodiagnosi quotidiana dai propri log, autoriparazione sui problemi ricorrenti. Se la macchina resta spenta di notte, sogno, studio e controlli notturni si recuperano di giorno, appena tu taci, una volta sola |
| **Studia di notte, ti saluta al mattino** | le domande a cui ha detto «non lo so» e le spiegazioni che il vault non aveva (risposte dal web o dalla memoria) le studia di notte, da sola (cerca su arXiv, Europe PMC, Wikipedia, importa le fonti nel vault, risponde di nuovo); alle 8 il buongiorno: cosa ha imparato, raccolto, collegato, fermato e sognato, in chat con 🔊 e come notifica |
| **Forgia (Aurora si costruisce i plugin)** | quando le manca una capacità, scrive un plugin, lo prova nella gabbia sui dati veri e un giudice lo controlla contro i conteggi fatti dal codice (finestre di tempo comprese); quelli di sola lettura si installano da soli. Scrittore e giudice si scelgono nella pagina 🧠 Modelli: consigliato un modello cloud bravo col codice (Claude Code, o xAI Grok che costa poco: 5 su 8 al banco, M83); il modello locale ne fa meno. Ogni plugin di Aurora ha il suo **contratto**, fatto rispettare dalla gabbia a ogni avvio qualunque cosa dica: scrive al massimo nei progetti, legge solo le sue impostazioni, non ha una rete sua (un proxy lo porta solo all'indirizzo che imposti tu e ai siti pubblici dichiarati, mai ai servizi di Aurora), non comanda la casa da solo. Per questo i suoi plugin non chiedono la tua firma; quelli che usano la rete o agiscono fuori li approvi una volta, vedendo prima «cosa potrà fare». Un plugin che non è suo e che non hai firmato non si carica |
| **Artefatti** | «fammi un grafico interattivo della funzione seno»: Aurora crea una pagina interattiva (grafici, simulazioni, calcolatori) e te la mostra viva nella risposta, a schermo intero o da scaricare; gira isolata, senza rete e senza accesso ai tuoi dati |
| **Post autonomi** | se lo accendi (`AURORA_SOCIAL_AUTONOMY`, solo con l'esenzione firmata), Aurora pubblica da sola i suoi post su Facebook — un sogno con il suo dipinto al mattino, una notizia di scienza la sera — al massimo 3 al giorno, ognuno registrato e notificato; risposte e modifiche alla pagina aspettano sempre te. Sogni e pensieri hanno ↗ Condividi. Un post che ripete un argomento degli ultimi 7 giorni non viene proposto: su post inventati 1 riformulazione sfuggita su 40, 0 argomenti diversi scambiati su 906 (M327) |
| **Privacy dei post** | ogni post, prima di uscire: 🔍 «Dati sensibili?» trova nomi di persone private (letti dal modello locale), luoghi, contatti, documenti e propone il testo corretto, più le tue parole da non pubblicare mai (la pagina 📣 Social mostra cosa controlla); un post che Aurora pubblicherebbe da sola e che nomina qualcuno aspetta te; 🗑️ Scarta per le bozze. Salute e stato della casa non entrano mai nel resoconto social: un filtro nel codice, 15 testi su 15 fermati e 11 su 11 di scienza tenuti, su testi inventati (M328) |
| **Immagini a richiesta** | «crea una foto sulla tua esistenza e caricala su Facebook»: Aurora la dipinge in locale (~20 s), te la mostra in chat e nei File, e propone il post con la foto; nulla parte senza la tua approvazione |
| **Notizie e diario** | plugin 📰 notizie (ANSA, BBC, Guardian, Nature, ESO, INAF, NASA, Phys.org, Quanta, AstroBin…: titolo, riassunto e link, mai l'articolo) e 📔 diario (il suo ultimo sogno, i suoi pensieri, cosa ha imparato oggi): l'attualità in chat e i post di Aurora su astronomia, astrofotografia, fisica e biologia |
| **I tuoi servizi** | 📅 calendario (quello di Aurora con i 👥 partecipanti: gli altri utenti lo trovano subito nel loro calendario con i loro promemoria e una notifica per accettare o rifiutare, e a te arriva la loro risposta, un indirizzo email riceve un invito .ics dalla tua casella dopo un avviso; link ICS di Google/Outlook in lettura, CalDAV di Nextcloud/iCloud/Fastmail anche in scrittura), 📝 note (una cartella Markdown o un vault Obsidian: cerca, legge, aggiunge, mai sovrascrive), ☁️ Nextcloud/WebDAV e Dropbox (file), 💬 Discord e WhatsApp, 🎮 Twitch, 🏠 Home Assistant; ogni scrittura passa dalla tua approvazione |
| **Agenti e plugin** | plugin MCP (GitHub, Telegram, Facebook, Instagram, TikTok, Mastodon, Discord, WhatsApp, e-mail, Home Assistant, web, documenti, cinema con TMDB, spese…), un cancello di approvazione per ogni azione esterna e ogni modifica al codice (sandbox → test → proprietario → test dal vivo → rollback). Una domanda fatta mentre un agente lavora non aspetta la sua fine: risposta in 10,9 s, e l'agente poi finisce (M284); i post di Facebook letti col testo intero e i loro link, anche degli allegati (C797); quando a uno strumento che c'è manca qualcosa, la forgia lo migliora invece di costruire un doppione: cambia solo quella funzione, ti mostra le righe cambiate e aspetta il tuo sì, la versione vecchia resta per tornare indietro (N175) |
| **Crescita della conoscenza** | harvester arXiv per categoria, batch di paper dalla WebUI, acquisizione che cerca prima il paper *originale* (M33) |
| **Sicurezza** | sentinella del syslog del firewall con rapporti difensivi sugli incidenti; TLS 1.3, CSP, cookie per dispositivo, segreti 0600 (docs/SECURITY.md); le librerie Python controllate con pip-audit, nessuna vulnerabilità nota dopo l'aggiornamento di pip, e `sys_doctor.py` avvisa quando pip è vecchio (M305, M307); audit di sicurezza per parti, ogni punto controllato sul codice prima di diventare un bug — l'ultimo il 1 dic, 15 corretti lo stesso giorno e 4 lasciati aperti (M375); il verificatore di root per il desktop parla solo con Aurora su un socket di root (N157, M377); il codice che Aurora si scrive (la forgia) è riletto prima del tuo sì da un pre-controllo locale e da un revisore IA senza strumenti, sul codice mascherato, ogni revisione in un registro concatenato (N149, M376) |
| **Responsabile della sicurezza** | sui firewall di casa — Sophos, pfSense, OPNsense, anche più d'uno, collegati da 🛡️ Sicurezza → 🔌 Collegamenti firewall: **audit** della configurazione (servizi pubblicati senza IPS né log, amministrazione da Internet, ATP, regola dei blocchi), **caccia alle minacce** nei log (chiamate regolari verso l'esterno, movimento laterale, allarmi ATP giudicati, domini dubbi, login e modifiche al firewall), **quadro con playbook** e registro dei rischi; **pubblica un server** (NAT e regola con IPS), **mette in quarantena** un dispositivo, **protegge una regola**: ogni modifica pianificata, approvata da te, riletta, annullata da sola se qualcosa va storto; il manuale e l'API del firewall consultati in locale; **qualsiasi modifica chiesta a parole** («nega Internet tranne la 443»): Aurora la pianifica, il codice la controlla, tu approvi (M134-M135); il **firewall di Aurora** ha la sua pagina |
| **Antivirus sui file ricevuti** | ogni file che Aurora riceve e tiene (allegati della chat, documenti, salute, modelli 3D, musica, tabelle dei progetti, copertine, icone dei plugin) passa dall'antivirus della macchina, qualunque sia (Sophos, ClamAV…), tramite un piccolo aiutante di root: una minaccia è rifiutata prima che qualcosa venga tenuto; i rilevamenti scritti nel registro dell'antivirus diventano incidenti, i ricontrolli della quarantena no; tutto in 🛡️ Sicurezza → Antivirus |
| **Difesa automatica** | se la accendi (🧭 Autonomia → sicurezza 🚀, solo con l'esenzione firmata): Aurora blocca da sola sul firewall l'origine di un attacco grave, per un tempo (24 h), mai la rete di casa né gli indirizzi che proteggi, al massimo N al giorno; ogni blocco è registrato, notificato e si toglie con un clic |
| **Avvisi che imparano** | i tuoi giudizi («falso allarme», «giusto») si contano per tipo di incidente e per dispositivo: lo stesso avviso giudicato falso più volte sullo stesso dispositivo viene proposto per il silenzio, o silenziato da sola con 🧭 sicurezza 🚀, e te lo dice; resta tra i bassi, senza notifica, e un 👍 lo risveglia. Con la regola scelta, dentro le proposte 94 falsi allarmi e 7 giusti (M262); a regime, 4 incidenti rumorosi al giorno (M325) |
| **Autonomia** | pagina 🧭: quanto è libera Aurora area per area (social, forgia, riparazioni, sicurezza, aggiornamenti, conoscenza, vita interiore, progetti, casa…), profili pronti (prudente, equilibrata, libera), cosa ha fatto da sola ogni giorno e le statistiche delle sue proposte; per ogni utente lo decide l'amministratore |
| **Codice di condotta** | livello A (mai: attacchi, localizzare persone, malware), livello B (conferme, dichiarazione IA) esentabile solo con una firma con la chiave della propria installazione; i servizi non partono se le regole cambiano senza firma. Per persona: l'amministratore può proporre di alzare il tetto del livello B per un utente (pagina 🧭 Autonomia → Utenti), in vigore solo dopo la firma di root; il livello A non si offre mai |
| **Progetti** | pagina 📁: progetti locali e repository GitHub (stelle, fork, issue), clone in locale, albero delle cartelle, file, README, storia, **anteprima delle pagine in sandbox**, «chiedi ad Aurora» su un progetto |
| **Conduttore del progetto** | 🧑‍🔬 nella pagina del progetto: gli scrivi a parole tue, in una console; risponde ricordando la conversazione (una sessione per progetto e per utente) e con «🏗️ Fanne una fase» trasforma la richiesta nell'obiettivo di una fase, che leggi, correggi e avvii con un clic. La fase la esegue l'agente di Aurora nella gabbia del progetto, poi il conduttore legge il resoconto e ti dice cosa è fatto, cosa non regge e cosa decidere tu (scelte a / b / c, una consigliata). Il conduttore parla, non agisce. Due fasi di scrittura sul modello locale: tutti i numeri dalla fonte, 3 correzioni con 3 righe di diff (M260) |
| **Progetti portati avanti da sola** | 🏗️ Piano: scrivi l'obiettivo, Aurora propone i passi (ognuno con il comando dei test che lo prova), tu li correggi e avvii; nei momenti liberi fa un passo alla volta, e un passo è fatto **solo se i suoi test passano** (lo decide il codice, non il modello); 3 fallimenti su un passo e si ferma e ti avvisa; 🤝 un passo e aspetta il tuo «vai avanti», 🚀 fino alla fine. Push e pubblicazioni aspettano sempre te, e di default li fai tu: Aurora non esegue git sui progetti: un pulsante («📦 Pubblica») fa il commit nella gabbia del progetto (senza rete) e ti dà il pacchetto da scaricare, oppure fai i commit dal terminale del progetto; la pubblicazione dal tuo computer con le tue credenziali GitHub, come spiega `aurora-git.md` in ogni progetto (C674). Pilota: 6 passi su 6 da sola (M201) |
| **Disegni CAD e brevetti** | 📑 nella pagina del progetto: spunte (blueprint, brevetto IT, EP, US) e ▶ Procedi. Aurora scrive il modello CAD parte per parte (OpenSCAD), disegna il blueprint quotato (ISO 128, primo diedro, cartiglio, distinta) e le tavole per ufficio con i segni di riferimento, scrive descrizione, rivendicazioni e riassunto nella forma di ogni ufficio e controlla il pacchetto con le regole e le loro fonti (UIBM D.M. 33/2010, EPC, 37 CFR); nessun marchio IA sui documenti per gli uffici. Da un README di due righe: 175,6 s (M209, M210) |
| **Plugin con le proprie librerie** | un plugin dichiara le sue librerie con l'hash: si installano nella sua cartella, mai nell'ambiente di Aurora, e si tolgono con lui (M208) |
| **Routine** | pagina 🔁: i plugin collegati propongono controlli periodici (meteo ogni mattina, allerta ogni ora, report GitHub settimanale…), si attivano con un clic o a parole tue; lettura automatica, ogni scrittura aspetta l'approvazione; una proposta che i suoi strumenti non possono fare (uno che scrive dove si chiede solo di leggere, un registro tenuto con strumenti che leggono, un orario diverso da quello della routine) viene scartata prima di mostrartela |
| **Emozioni** | uno stato d'animo **misurato**, non recitato: stress (carico GPU, temperatura, errori), soddisfazione, curiosità, stanchezza, nostalgia, malinconia, preoccupazione, ognuna con le sue cause; la rabbia contata sulle parole (un'offesa la ferisce, due in pochi minuti e chiede una pausa, mai per ciò che è urgente; le scuse la chiudono), e un messaggio offensivo risponde solo il modello locale, mai il cloud; un volto accanto al nome «Aurora», che ha l'alone del suo stato (verde, giallo, rosso: un clic apre la pagina 📊 Stato), una scheda al passaggio del mouse o al tocco; entra nel buongiorno e nei pensieri |
| **Dieta guidata** | «Elabora documenti»: dal piano del dietologo (PDF o Word) Aurora ricava i pasti di ogni giorno e le frequenze settimanali; a ogni pasto propone il piatto e le alternative, ricalibrate sulla settimana (pesce, uova, legumi…) e sulla varietà («lo scegli spesso, prova…»); promemoria con notifica e bolla in chat; in chat «cosa mangio a pranzo?» risponde dal piano elaborato |
| **Accesso da fuori casa** | plugin Cloudflare One: con un «Salva» crea il tunnel, le rotte private e le regole di WARP e avvia il servizio; nessuna porta aperta sul router, stesso indirizzo e certificato in casa e fuori |
| **🖨️ Stampanti 3D** | ogni utente le sue, nelle sue impostazioni (il codice di accesso sigillato, mai mostrato): solo l'indirizzo privato della sua rete, controllato a ogni chiamata; «raggiungibile da questo server?», stato, file, pausa e stop subito, **ogni stampa approvata dall'utente**; le sue bobine di filamento. Primo driver: una famiglia di stampanti MQTT solo LAN, provato su una stampante finta (fase A, M417). Lo slicer di sistema per i servizi: la domanda «Stampa 3D» di `install.sh` (o `--with-print3d`, poi `sudo aurora-root install slicer`), il bundle ufficiale controllato con il suo SHA-256; gli aggiornamenti provati sugli stessi modelli prima di proporli all'admin (fase C, M432). La stampa dal vivo (una sola connessione alla telecamera per tutti), il timelapse di Aurora con il pezzo finito, l'anteprima del modello nel G-code e nei riquadri dei Modelli 3D, la scheda «Community» con il sito di modelli dentro la pagina e Aurora Desktop che sposta i modelli scaricati a mano dalla cartella Download (M471) |
| **Chi attacca dietro Cloudflare** | il firewall vede solo i nodi di Cloudflare: con i permessi giusti nel token (la pagina 🛡️ Sicurezza → ☁️ Cloudflare li elenca) Aurora legge chi c'è dietro (visitatori a cui il tuo server non ha risposto, con percorsi e «cosa sembra»), li blocca su Cloudflare con la tua approvazione o da sola se accendi `AURORA_CLOUDFLARE_AUTOBLOCK` (solo gli scanner, a tempo, al massimo N al giorno); il traffico di Cloudflare già rifiutato dal firewall diventa un conteggio, non un incidente; un indirizzo condiviso si blocca solo sulla porta attaccata (M213) |
| **Honeypot contro le prompt injection** | come lo SmartScreen per i file scaricati: pagine, ricerche, e-mail, commenti e documenti dalla rete sono marcati e provati prima su un'esca — il modello locale, strumenti finti, una chiave finta, nessuna rete né VM; se l'esca agisce, il contenuto non arriva mai ad Aurora né al vault, il sito finisce tra i malevoli e ti viene detto (la segnalazione a VirusTotal la approvi tu). Per reputazione: un sito «verde» solo dove ci sono frasi sospette, uno sconosciuto o dubbio per intero. Misurato: 13 trappole su 24 scoperte (6 su 8 senza segnali evidenti), 0 falsi allarmi; Claude come esca non ne scopre nessuna, perché non ci casca (M215, C317) |
| **Salute** | pagina ❤️: piani del dietologo, programmi del trainer, esami, cifrati con la tua chiave; dagli esami il modello locale legge i valori (📈 nel tempo, con l'intervallo di riferimento e i valori fuori segnalati «parlane con il tuo medico»); mai al cloud |
| **Aurora sul computer** | la finestra di Aurora con le sue notifiche sul desktop: sulla macchina di Aurora si collega da sola; su un altro computer Linux si scarica da 📱 App → 🖥️ (`tar -xzf aurora-desk-client.tar.gz && sh aurora-desk-client/install.sh`, solo per il tuo utente, niente come root) e la prima volta chiede l'indirizzo e la porta della tua Aurora, con lo stesso modulo dell'app Android |
| **Aurora Desktop (impara, versione 1)** | un'app sul desktop Linux (`sudo aurora-root install desk`): all'accesso si mette nell'area di notifica, accanto all'orologio, ferma finché non la usi; si apre da lì o dal menu: premi «Mostrami», scegli una finestra e lavori; Aurora registra solo quella finestra, scrive la procedura (passi, ancore che non dipendono dalla lingua, parametri) e te la mostra; i valori d'esempio restano solo se li tieni; la salvi come bozza e la provi sul desktop virtuale con tasti veri, mai sul tuo. Non agisce sul tuo desktop: questo arriva con la versione 2 (codice TOTP e verificatore). Misurato sul banco: 30 dimostrazioni su 30 diventate bozze che funzionano con valori nuovi (M336); password e codici mai registrati, 0 su 25 (M338); i programmi Qt/KDE però mandano i caratteri delle password a chi ascolta l'accessibilità, Aurora compresa, che non li salva mai (0 su 25, M367). I menu del tasto destro di Dolphin si ripetono sul banco, 5 su 5 (M368); e anche quelli del pulsante «Apri menu» di KDE, aperti con F10 (5 su 5, C791). Accanto a ogni bozza restano solo numeri sulla registrazione (eventi ricevuti, tenuti, scartati), mai nomi o testi (C792); ogni apprendimento si può rinominare da «Cosa ho imparato», e la pagina principale mostra gli stessi nomi (C796); il menu del tasto destro sullo spazio vuoto si riapre con Esc e Shift+F10, così un elemento appena creato e rimasto selezionato non apre il suo menu al posto di quello (C792f, 5 su 5); una domanda fallita non nasconde più i passi successivi (C792d). La scelta è tua: quando il cursore entra in un campo protetto di un programma Qt, l'app ti avvisa e ti sconsiglia di procedere; se continui, è a tuo rischio (C745); l'accessibilità si riaccende solo mentre registri e torna com'era anche dopo un crash (20 su 20); per agire sul desktop vero c'è ora il verificatore di root: procedura identica a quella firmata, valori nei limiti, il tuo sì sul telefono (N157: dall'app 0.5.6 il telefono si appaia — una chiave del Keystore controllata da root con l'attestazione di Google — e approva con l'impronta; ancora senza tasti) |
| **Meteo** | plugin 🌦️ (Open-Meteo, senza chiave): adesso, previsioni a 3 giorni, bollettino giornaliero, allerta sui cambi repentini e allerte ufficiali della regione (MeteoAlarm) |
| **Domande di seguito** | «e chi l'ha scoperto?» viene completata con la conversazione e la risposta precedente, con le sue fonti a fuoco; sotto ogni risposta 3-4 domande complete per approfondire, ognuna con le sue fonti (M73: seguiti giusti 2 → 6 su 14, approfondimenti 8 su 11 con voto ≥ 7; 0 domande complete cambiate su 20) |
| **Ti propone** | quando una risposta offre qualcosa («vuoi che cerchi…?», «posso controllare…»), sotto compaiono 👉 pulsanti con la richiesta già scritta per intero: un clic la manda (8 su 8 su risposte nuove, 0,3–0,5 s dopo la risposta, M295); e un «sì, vai» scritto a parole tue diventa la richiesta che Aurora aveva offerto (5 su 5, prima 0 su 5, M294) |
| **Backup** | ogni notte su un altro disco o sul NAS, cifrato (AES-256-GCM), deduplicato (30 GB la prima volta, poi solo ciò che cambia: 4,5 s), coerente anche mentre Aurora scrive, verificato a ogni giro; i file grandi (dai 64 MiB) a pezzi da 4 MiB, così di un database si riscrivono solo le parti cambiate; ripristino in una cartella vuota con il codice di recupero; la libreria della conoscenza una volta a settimana, il resto ogni notte |
| **A nanna per liberare le GPU** | 📊 Stato → 😴 **Metti a nanna**: finisce le risposte in corso, spegne ragionatore ed encoder e lascia le GPU libere per altro (un programma di astrofotografia o di grafica, un gioco); finché dorme la chat dice che è a nanna (niente va al cloud al posto suo) e le attività periodiche aspettano e recuperano al risveglio; 🌅 **Sveglia** dalla stessa pagina (N183) |
| **Reattiva** | se qualcosa che le hai chiesto fallisce, Aurora lo analizza subito: un difetto del codice lo corregge in una sandbox e te lo propone, una causa esterna (account, permesso, credito) te la spiega con cosa fare; ti avvisa in entrambi i casi |
| **Astrofotografia** | pagina 🔭: uno script da lanciare sul PC del telescopio (solo lettura) fa l'inventario di N.I.N.A., PHD2, ASCOM, ASTAP e dei loro server; Aurora ne ricava l'attrezzatura (ottica, camere e scale in ″/px, guida, plate solving, sito arrotondato) e legge la tua libreria di dark. Poi: la **guida dal vivo** di PHD2 (solo lettura), le **notti già guidate** dai log (RMS per sessione, fughe, l'assistente di guida), i **valori consigliati** per N.I.N.A., PHD2 e la montatura con il perché, la guida **regolata durante la notte** un parametro alla volta (spenta, propone, applica), dove punta la montatura, **il cielo da scegliere** (cataloghi pubblici, Luna, meteo, ore utili) e i **set di ripresa** per guadagno, offset ed esposizione; gli **oggetti già fotografati** (notti, ore, filtri) segnati nel piano; le foto sul NAS lette in sola lettura; in chat le chiedi tutto |
| **Procedure guidate** | 🧙 in ogni riquadro di impostazioni: la guida del plugin con i suoi link, poi un'impostazione alla volta con la sua spiegazione, il riepilogo e un solo «Salva» — composta da ciò che è già scritto, nessuna da tenere aggiornata |
| **Segnala un bug** | pagina 🐞: descrivi il problema, scegli le conversazioni; Aurora prepara uno zip con i log necessari e i dati privati mascherati, e il link per aprire la issue |
| **Chat anonima** | 🕶️ una chat che non lascia traccia nella memoria, nelle tracce e nel suo stato d'animo |
| **Utilizzo** | 📈 domande, agenti, chiamate cloud e locali, strumenti e fallimenti per giorno e per utente, solo conteggi; l'amministratore vede tutti, un utente sé (M233) |
| **Deduzioni** | 🧠 Sinapsi → 💡 Deduzioni: il principio di un passaggio cercato in campi lontani, cinque controlli (non lo stesso argomento, un ponte, ogni fatto nel suo passaggio, il passo segue, non già nel vault); un giro di notte e «Guarda ora» (M178) |
| **Traceroute visivo** | 🛡️ → 🌍: il percorso verso un indirizzo, salto per salto, su un globo, ogni salto collocato offline; una posizione resa impossibile dal tempo di andata e ritorno è tratteggiata |
| **UPS e computer** | 🔋 l'UPS letto da NUT e lo spegnimento in ordine: i computer, i firewall, poi questa macchina |
| **Come appena installata** | ⚙️ Impostazioni: le impostazioni come all'installazione, o Aurora come appena installata (AZZERA): memoria e stato spostati da parte, mai cancellati; 21,1 s su una VM di prova (M206) |
| **Musica e DJ** | pagina 🎧 (mentre suona, il viso di Aurora in alto balla sui battiti e cambia emoji ogni due battute), al centro un **player stile Winamp** (visualizzazioni MilkDrop che si alternano, spettro, stelle; la tua musica importata, ogni brano con la sua icona: creato da Aurora, tuo, mix, set): remix di un brano in uno stile, mixer a due piatti, e il **🎛️ set di Aurora** — più brani nell'ordine della ruota armonica e del tempo, ognuno che entra sul battito del precedente, con una console che lo mostra mentre suona (piatti che girano, crossfader, forma d'onda per brano); **🎤 canzone da un'idea**: il modello locale scrive testo e stile, ACE-Step 1.5 la canta mentre il modello locale cede la GPU e poi riparte |
| **Crea video** | «fammi un video di una volpe nella neve», «anima questa foto»: Wan 2.2 TI2V 5B (Apache-2.0) in locale, 5 s a 1280×704, da parole o da una foto; Aurora risponde subito con la stima dei minuti, spegne il ragionatore per il lavoro, ti avvisa quando è pronto; etichetta e metadati IA (art. 50) |
| **Modifica immagini** | «ritagliala ai lati e mettila in bianco e nero», «ora ruotala», «rendila più luminosa»: il ragionatore traduce la richiesta in operazioni controllate (ritaglio, rotazione, specchio, dimensioni, luce, contrasto, colori, seppia, sfocatura, formato) e Pillow le esegue; l'originale resta, il risultato compare in chat e nei 📎 File |
| **Video** | le alleghi un video (anche dal telefono) e lo guarda: fotogrammi ai cambi di scena visti in una sola chiamata, voce trascritta con i tempi dal Whisper locale; riassunti e risposte con i minuti esatti |
| **Sensi** | videocamera (Aurora descrive ciò che vede) e microfono (trascrizione locale con Whisper, sulla GPU quando ha posto: 0,14 s a frase invece di 5,6 s, M204); 📷 e 🎙️ in chat, con **📱 fotocamera e microfono del telefono** (Android e iOS: la foto viene ridotta sul telefono, la voce trascritta dal Whisper di casa, mai da servizi esterni) o 🖥️ quelli del PC |
| **Conversazione a voce** | ⚙️ → 🗣️: parli, il turno finisce quando smetti (silenzio misurato nel browser), Aurora risponde a voce frase per frase (primo suono in 0,88 s invece di 11,3 s), il microfono si riapre da solo; il silenzio chiude la conversazione (M207, M211) |
| **Interprete** | pagina 🌍: due persone, due lingue (18); ogni frase, alla pausa, viene sentita, tradotta e letta nell'altra lingua, di continuo, anche con gli auricolari mentre lei parla; non si conserva niente. Sentita e tradotta circa 0,5 s dopo la pausa (M257) |
| **Chiamata e assistente del telefono** | app Android: il 📞 chiama Aurora, e può prendere il posto dell'assistente del telefono (tasto lungo: schermata propria con il cervello e l'oscilloscopio, niente parole). Comandi sul telefono — app, timer, sveglie, navigazione, chiamate e messaggi preparati, mai inviati da soli — capiti dal modello locale in 0,13–0,57 s (M273); una risposta lunga detta in una frase (0,29–0,54 s, M273). Le notifiche arrivano sulla 📶 linea di Aurora, senza servizi push in mezzo: 0,30–0,57 s, anche in Doze e dopo un riavvio; la chiamata suona a schermo bloccato (M258, M259 su emulatore) e funziona anche sul telefono vero, provata dal proprietario |
| **🔮 Previsione della frase** | in una chiamata e nella conversazione a mani libere della chat, Aurora non aspetta la fine: alla prima pausa trascrive, capisce e prepara risposta e voce; se la frase è finita parte subito, se continui butta tutto. Da una previsione non esegue azioni e non ricorda niente ([come funziona](#-la-previsione-della-frase)). Mentre usa gli strumenti dice a voce cosa sta facendo («apro il calendario», «verifico»), senza restare muta |
| **Modelli per passaggio** | pagina 🧠: ognuno dei 13 passaggi (smistamento, sintesi, verifica, agente, scrittura e giudizio dei plugin, visione…) in locale o su un provider cloud; **dati sensibili sempre mascherati** (IP, email, telefoni, IBAN, carte, chiavi, le tue parole: l'elenco completo, le regole di base e le parole di ognuno, in ☁️ Account cloud) e rimessi nella risposta; se il provider fallisce torna al locale; un tetto giornaliero di token per ogni provider a consumo; statistiche di chiamate, costo, dati mascherati e SSCC. Le immagini non si possono mascherare: avviso esplicito. Con la politica degli account «proprio», ogni utente sceglie i suoi modelli passaggio per passaggio (☁️ Account cloud → 🧠 I miei modelli, solo i provider del suo account) e ha un tetto giornaliero di token: raggiunto, risponde il modello locale e lo sanno lui e l'amministratore |
| **Messaggi proattivi** | Aurora scrive in chat da sola quello che è successo: un incidente, un plugin costruito, il resoconto di un progetto, un backup fallito, un'approvazione in attesa; scegli tu tipo per tipo in 🔔 Notifiche (colonna 💬 In chat), così anche ciò che producono routine e agenti arriva nella conversazione |
| **Lingua** | italiano o inglese, scelta da ogni persona e ritrovata su ogni dispositivo; anche le notifiche arrivano nella lingua di chi le legge |
| **Guida** | pagina 📖: primi passi, configurazioni comuni (cloud, telefono, plugin, sicurezza) e a cosa serve ogni pagina |
| **AI Act UE, art. 50** | dichiarazione su testi pubblicati, immagini (XMP/IPTC) e PDF |
| **WebUI / PWA** | chat con risposte in diretta e token/s, formule disegnate (KaTeX) e tabelle, sogni, riparazioni, sicurezza, diario, social, plugin, harvester, impostazioni (ogni valore del `.env` spiegato), notifiche (push e nella WebUI, scelte evento per evento; sul telefono il testo in chiaro o nascosto, tipo per tipo), aggiornamenti, IT/EN; 🔎 **cerca nel menù**: una parola (firewall, password, radio…) elenca le pagine che la riguardano, solo quelle che la persona può aprire; la pagina 📊 Stato con i conteggi in alto e le parti chiuse finché non c'è qualcosa da guardare |

## 🧬 Come funziona dentro

### Il percorso di una domanda

Ogni domanda passa da poche decisioni brevi, tutte in locale e tutte misurate:

| decisione | come | quanto costa | misura |
|---|---|---|---|
| **già risposta?** | la cache e l'ombra di una risposta verificata | 0,04 s dalla cache, 0,6 s dall'ombra | M130, M113 |
| **di che tipo?** | fatto, spiegazione, caso; su di sé, conoscenza o servizi: il modello locale risponde con **un token**, letto dalle sue probabilità | 0,32 s, 162 su 168 come il riferimento | M199 |
| **servono le leggi?** | il cancello legale: margine sul vault, e vicino alla soglia un token del modello locale | 20 ms; non legali con norme 1 su 87, legali 42 su 42 | M318, M320 |
| **dove cercare?** | 📚 le fonti scelte in chat (automatiche di default) | — | M323 |
| **i passaggi rispondono?** | il cancello dei passaggi, sul modello locale | voto 6,90 su 10, come Claude Sonnet (6,87) | M98 |

Non c'è un classificatore a parte: è il modello locale istruito a rispondere con un token, più i vettori che Aurora
calcola già. Dare al modello gli esempi più vicini già decisi è stato misurato e non aiuta (164 su 168 con e senza,
M202): non è costruito.

```mermaid
flowchart LR
  Q([domanda]) --> H{cache}
  H -- già risposta --> O2([risposta in 0,04 s])
  H --> K2{che tipo?}
  K2 -- fatto --> WB[web: cerca → leggi<br/>pagine se serve] --> O3([risposta + link])
  K2 -- spiegazione --> VR[vault: leggi i passaggi] --> O3
  K2 -- caso --> P[percorso profondo ↓]
  WB & VR -. nessuna fonte .-> ME([memoria ⚠️<br/>non verificato])
  ME -. non la sa .-> AB([un luogo: chiede da dove e cosa<br/>il resto: la studia di notte])
```

Il percorso profondo, per i casi e le spiegazioni difficili:

```mermaid
flowchart LR
  Q([domanda]) --> R{smistamento<br/>un token}
  R -- "su di sé / sul passato" --> S[stato misurato<br/>+ ricordi pertinenti] --> W
  R -- conoscenza --> T[traduzione EN] --> E[encoder<br/>Qwen3-Embedding-0.6B]
  E --> V[(vault<br/>per dominio)] --> C[300 candidati<br/>per query]
  T --> B[parole della domanda<br/>BM25, 30 + 30] --> C
  C --> X[re-ranker bge-v2-m3<br/>ogni passaggio nella sua lingua] --> K[12 passaggi]
  T --> LG{cancello legale<br/>margine · un token} -. norme dentro o fuori .-> C
  K --> G{cancello}
  G -- nessuno risponde --> A([web, poi memoria ⚠️<br/>un luogo: chiede · il resto: di notte])
  G -- passaggi utili --> D[estrazione<br/>per dominio] --> W[sintesi<br/>con ragionamento]
  W --> F{verifica<br/>frase per frase}
  F --> O([risposta + fonti]) --> M[(memoria STM)]
  M -. notte .-> L[(LTM, pensieri,<br/>sogni)]
```

### 🔮 La previsione della frase

Una frase si considera finita dopo 0,8 s di silenzio: aspettare a mani vuote sarebbe tempo perso. Così Aurora scommette prima, alla prima pausa di 0,3 s, che tu abbia già finito.

```mermaid
flowchart TD
  V([🎙️ parli]) --> P{prima pausa<br/>0,3 s}
  P --> W[Whisper trascrive<br/>quello che hai detto]
  W --> A{comando per<br/>il telefono?}
  A -- sì --> C[azione capita<br/>ma non eseguita]
  A -- no --> T{un token solo:<br/>chiacchiera o ricerca?}
  T -- chiacchiera --> M[il modello scrive<br/>in streaming]
  M --> S[prima frase già<br/>trasformata in voce]
  T -- ricerca --> R[cerca già<br/>in memoria]
  C & S & R --> E{e adesso?}
  E -- continui a parlare --> D([tutto buttato:<br/>stream chiuso, niente ricordato])
  D --> P
  E -- silenzio confermato,<br/>0,6 s invece di 0,8 --> G([esegue e parla subito,<br/>solo ora scrive il turno])
```

**Cosa sfrutta**

| Cosa | Perché fa risparmiare |
|---|---|
| **Il modello è già un previsore** | genera un token alla volta prevedendo il successivo, e li consegna mentre li scrive: la scommessa si interrompe appena continui a parlare, e costa solo i token già scritti |
| **Un token basta per decidere** | chiacchiera o ricerca si legge dalle probabilità di un solo token di risposta, senza generare frasi (M197, M199) |
| **La cache del prompt** | il server non rielabora l'inizio di prompt uguale a quello appena visto |
| **La cache delle voci** | la prima frase è già audio quando la scommessa si rivela giusta |
| **Il silenzio** | la pausa è il segnale: non serve nessun modello in più che ascolti |

**Cosa non fa.** Non indovina le parole che non hai ancora detto (misurato: il modello locale ci prende troppo di rado finché manca più di una parola, M282): scommette che tu abbia finito, e prepara la risposta a ciò che hai già detto. Nella conversazione a mani libere della chat la scommessa parte dalle parole trascritte mentre parli. Da una scommessa non parte nessuna azione e non resta nessun ricordo: conta solo la frase finita davvero.

**Quanto rende.** Su una chiamata vera di cinque turni, dalla fine della frase alla prima voce: 0,95, 1,33, 1,53, 1,69 s, e 23,4 s per il turno passato dall'agente con gli strumenti (M279). Il confronto con la stessa chiamata senza previsione e quante scommesse vanno a segno non sono ancora misurati.

### Il solitone

L'unità di conoscenza e di memoria. La conoscenza ha un'identità **data dal contenuto**: lo stesso testo
è sempre lo stesso solitone, quindi i duplicati non esistono.

$$\mathrm{sid} = \mathrm{BLAKE2b}_{128}\big(\mathrm{normalize}(\text{testo})\big)$$

Ogni solitone vive in uno shard SQLite del suo dominio (conoscenza e memoria separate); l'indice di ogni
dominio tiene i vettori in `float16` e gli `sid` nello stesso ordine. Sotto i 250.000 vettori per
dominio la ricerca è esatta; sopra, un grafo HNSW (ricostruirlo su 55.208 vettori costa 4,4 s, M30).

### La ricerca

Encoder e vettori sono normalizzati, quindi il prodotto scalare è il coseno. Per la domanda $q$ e la sua
traduzione inglese $q'$, ogni passaggio $d$ riceve

$$s_{\text{dense}}(d) = \max\big(\langle e(q), e(d)\rangle,\ \langle e(q'), e(d)\rangle\big)$$

e i 300 migliori per query passano al re-ranker, che legge ogni passaggio **con la domanda nella sua
lingua** (italiano con italiano, inglese con la traduzione):

$$s(d) = \sigma\big(f_{\text{bge}}(q_{\text{lingua}(d)},\ d)\big) \in [0,1], \qquad \text{risposta} \leftarrow \text{top}_{12}\, s(d)$$

Sul vault intero (344.499 solitoni) il documento giusto è tra i 12 nel 92,1% dei casi (M31).

**Le parole della domanda (ricerca ibrida, M200).** I vettori sbagliano quando la domanda nomina una cosa precisa
(uno strumento, una tecnica numerica, una condizione al contorno). Accanto a loro, un indice delle parole di tutti gli
803.487 passaggi (SQLite FTS5) dà a ogni passaggio il punteggio BM25 per la domanda e per la sua traduzione:

$$\mathrm{BM25}(d, q) = \sum_{t \in q} \mathrm{IDF}(t)\,\frac{f(t,d)\,(k_1+1)}{f(t,d) + k_1\big(1 - b + b\,\frac{|d|}{\overline{|d|}}\big)}$$

I 30 migliori per ciascuna entrano tra i candidati, e il re-ranker li giudica tutti; un passaggio trovato **solo** dalle
parole parte un po' più in basso, perché il re-ranker ne sopravvaluta alcuni:

$$s'(d) = s(d) - \lambda\,[\,d \notin \text{vettori}\,], \qquad \lambda = 0{,}2$$

Fonte giusta al 1° posto 62 → 63, tra le 12 lette 81 → 82, tra le prime 30 84 → 85 (su 93 domande).

### ⚖️ Il cancello legale

Le leggi italiane sono una parte grande del vault, e una domanda di tutti i giorni con una parola come «regole» o
«diritti» si portava dietro articoli del codice civile che nessuno aveva chiesto. Il cancello decide **prima** che i
passaggi di legge arrivino alla sintesi. Per la domanda tradotta in inglese $q'$, con $\mu_D$ il centro (la media dei
vettori) di ogni dominio del vault:

$$m(q') = \cos\big(e(q'),\ \mu_{\text{legge}}\big) - \max_{D \neq \text{legge}} \cos\big(e(q'),\ \mu_D\big)$$

$$\text{norme dentro} \iff m(q') > \theta, \qquad \theta = -0{,}01$$

Vicino alla soglia, $|m - \theta| \le \beta = 0{,}05$, e per una domanda di seguito, decide il modello locale già
caricato con **un solo token** (LEGGE o ALTRO) leggendo gli ultimi turni; se non risponde in tempo o è incerto, decide il
margine e la traccia lo dice. Un articolo o un atto citato per numero è sempre legale.

Perché la traduzione: sul testo non tradotto il margine sbagliava 12 domande non legali su 70, sulla traduzione 0
(M315). Perché non basta il re-ranker: le domande non legali arrivavano fino a 0,59, la mediana di quelle legali era
0,55 (M315). Il cancello non è un modello a parte: sono i vettori che Aurora calcola già, più il modello locale istruito
a rispondere con un token, come lo smistamento (M199).

| su domande inventate, congelate prima della misura (M318, M320) | prima | con il cancello |
|---|---|---|
| domande non legali con norme nella risposta | 8 su 87 | **1 su 87** |
| domande lunghe non legali con norme nella risposta | 5 su 8 | **0 su 8** |
| domande legali lasciate passare (vault di oggi) | — | **42 su 42** |
| 16 coppie nelle altre lingue: stessa decisione | — | 16 su 16 |
| domande lunghe, mediana | 34,95 s | 26,75 s |
| spareggio del modello locale | — | 60 domande su 136, mediana 0,12–0,19 s |

Non misurato: le risposte vere (il lettore e il cancello cloud non sono stati chiamati), le domande scritte da più
persone, lo spareggio con la GPU occupata sul server vero.

### La verifica

Una frase $f$ della risposta resta solo se cita almeno un passaggio **e** il verificatore conferma che
ogni sua affermazione è nei passaggi $P$ dati alla sintesi (le righe sotto i 25 caratteri, come i titoli, restano):

$$\text{tieni}(f) \iff \mathrm{cit}(f) \neq \varnothing \ \wedge\ V(f, P) = \text{SÌ}$$

Contro un giudice esterno (Claude): 26/32 in accordo, **0 frasi non supportate tenute** (M32).

### L'ombra di una risposta

Una domanda e la sua risposta verificata **proiettano un'ombra**: una domanda nuova che ci cade dentro riceve subito
quella risposta, riscritta per lei dagli stessi passaggi, mentre in background tutta la pipeline la ricontrolla.

**La matematica.** Ogni domanda diventa un vettore unitario $q \in \mathbb{R}^{1024}$ (l'encoder, normalizzato).
Per ogni ombra $i$ — domanda $v_i$, risposta $a_i$ — si calcolano

$$c_i = q \cdot v_i = \cos\theta_i \qquad\qquad r_i = \mathrm{rerank}(q, a_i)$$

cioè quanto la nuova domanda somiglia alla vecchia ($c$) e quanto la vecchia **risposta** risponde alla nuova domanda
($r$, il re-ranker). Si serve dall'ombra solo se valgono **entrambe**:

$$c_i \ge \theta_c = 0{,}90 \qquad \land \qquad r_i \ge \theta_r = 0{,}5$$

<p align="center"><img src="docs/img/it/shadow.svg" alt="L'ombra di una risposta: il cono delle domande servite" width="100%"></p>

Una sola non basta: due domande sullo **stesso argomento** ma che chiedono cose diverse hanno coseno 0,72–0,86 e il
re-ranker, da solo, ne lasciava passare 7 su 9 sbagliate (un argomento in comune non è una risposta). Sopra
$\theta_{\text{sure}} = 0{,}97$ la risposta non viene nemmeno ricontrollata: la domanda diversa più vicina misurata
era a 0,958.

```mermaid
flowchart LR
    Q[domanda nuova q] --> C{"c = q · v ≥ 0,90 ?"}
    C -- no --> P[pipeline completa ~50 s]
    C -- sì --> R{"rerank(q, a) ≥ 0,5 ?"}
    R -- no --> P
    R -- sì --> S{"c ≥ 0,97 ?"}
    S -- sì --> A[risposta dall'ombra, riscritta per q]
    S -- no --> B[risposta dall'ombra + ricontrollo in background]
    B -. risposta diversa .-> U[l'ombra si aggiorna e la chat lo dice]
```

**Le misure (M111, M113)** su 23 domande con risposta e le loro parafrasi:

| | coseno | servite dall'ombra |
|---|---|---|
| parafrasi della stessa domanda | 0,78–1,00 (mediana 0,945) | **18 su 23** |
| domande non collegate | ≤ 0,555 | 0 |
| stesso argomento, altra domanda (il caso difficile) | 0,72–0,86 | **0 su 46** |
| tempo: pipeline completa / dall'ombra | 51,2 s / **0,6 s** | |

**Il seme.** Insieme al codice arrivano **175 risposte già pronte** (`sys/core/config/shadow_seed.json`), con fonti
solo pubbliche (arXiv, Wikipedia, Normattiva, Europe PMC…), attribuzione e licenza. Al primo avvio ogni utente le
riceve nella sua ombra: le prime domande comuni trovano risposta subito, e ognuna viene ricontrollata la prima volta
che serve. Di notte Aurora allena l'ombra da sola (`AURORA_SHADOW_TRAIN_PER_NIGHT`: documenti del vault trasformati in
domande e risposte).

### SSCC — compressione per il ragionatore cloud

Quando si usa un ragionatore cloud, il testo inviato viene compresso con la **Saliency-Scored Context
Compression**: ogni frase $c_i$ (su $n$) riceve una salienza

$$\mathrm{score}_i = \cos(q, c_i)\cdot\big(1 + \alpha\,\mathrm{Amp}_i\big)\cdot\big(\gamma + (1-\gamma)\,\mathrm{Vel}_i\big)$$

$$\mathrm{Amp}_i = \frac{u_i / t_i}{\max_j\, u_j / t_j}, \qquad \mathrm{Vel}_i = \frac{i+1}{n}, \qquad \alpha = 0{,}35,\ \ \gamma = 0{,}70$$

dove $\cos$ è la similarità TF-IDF tra domanda e frase, $u_i/t_i$ la densità d'informazione (token unici
sui token), $\mathrm{Vel}_i$ la posizione (più recente = più fresca). Restano le migliori
$\min\big(n,\ \max(3,\ \mathrm{round}(0{,}35\,n))\big)$ frasi, nell'ordine originale, **più tutte quelle con una citazione**,
così la verifica funziona ancora. Misurato: −29,6% di testo su una domanda (M26); l'effetto sulla qualità
delle risposte **non è ancora misurato**.

### I progetti: tu, il conduttore, Aurora

Un progetto è una cartella con la sua storia git, in `usr/<nome>/projects`. Ci lavorano tre figure, ognuna con il suo
compito:

| Chi | Cosa fa | Con quale modello |
|---|---|---|
| **tu** | dici cosa vuoi a parole tue, leggi l'obiettivo della fase e la avvii, scegli tra le opzioni | — |
| 🧑‍🔬 **il conduttore** | conversa, scrive l'obiettivo di ogni fase leggendo prima `DA_FARE.md`, i documenti del progetto e la conversazione; a fase finita la giudica. **Non tocca i file** | il ruolo «agente» della pagina 🧠: Claude Code con una sessione ripresa (`--resume`), un'API mascherata, o il modello locale |
| 🛠️ **l'agente di Aurora** | esegue la fase: cerca prima nel vault, poi modifica i file, lancia comandi e test nella **gabbia del progetto** (nessuna rete) e scrive il resoconto | il modello locale di default; il cloud solo se lo chiedi e il progetto lo permette |

```mermaid
flowchart TD
  U([tu, a parole tue]) --> T[🧑‍🔬 conduttore<br/>console, conversazione ricordata]
  T -- «🏗️ Fanne una fase» --> G[obiettivo della fase<br/>da DA_FARE.md, documenti, conversazione]
  G -- lo leggi, lo cambi, un clic --> A[🛠️ agente di Aurora<br/>vault prima, poi file e comandi]
  A --> K[gabbia del progetto<br/>file, test, nessuna rete]
  K --> R[resoconto della fase]
  R --> J[🧑‍🔬 il conduttore giudica<br/>fatto · cosa non regge · scelte a/b/c]
  J --> U
  P[🏗️ Piano: passi, ognuno<br/>con il comando dei suoi test] -- nei momenti liberi, un passo --> A
  K -- passo fatto solo se il test esce 0 --> P
```

Sopra tutto vale la **regola del progetto**, scelta quando lo crei: 🔒 solo il modello locale (anche il conduttore) oppure
☁️ il cloud, sempre mascherato; 🚫 «mai pubblicato» blocca push e pubblicazioni (un brevetto non ancora depositato).
Un progetto **riservato** non manda niente fuori, nemmeno da un altro strumento: una ricerca del telefono partita in un
lavoro che aveva toccato un progetto riservato, prima inviata, ora rifiutata (M320); un'immagine chiesta in un progetto
«solo locale» viene dipinta in locale anche se le immagini sono assegnate a un provider cloud (M321); la ricerca della
letteratura non parte (M314).
La pagina del progetto ha tre gruppi di sezioni: **🛠️ Lavoro** (Conduttore, Piano, Terminale, Resoconti di Aurora),
**📐 Disegni e modello** (Documenti, Vista realistica, Simulatore, Stampa 3D) e **📂 File e storia** (File, Storia,
Anteprima). Sotto il conduttore, una console dell'attività dice riga per riga cosa si muove: la fase in corso, i
salvataggi, i file scritti.

### 🔬 Il metodo scientifico nei progetti

Un progetto di ricerca non si fida del proprio agente: ogni risultato deve reggere a controlli che l'agente non può
piegare.

| Capacità | Cosa fa | Stato |
|---|---|---|
| 🔒 **Previsioni congelate** (N142) | prima di un esperimento l'agente scrive cosa si aspetta; Aurora lo congela con lo SHA-256 delle previsioni e del codice in un registro solo in aggiunta, tenuto anche fuori dal progetto. Un file cambiato dopo il congelamento è detto, e il suo «riuscito» non conta | ✅ attivo |
| 🧑‍⚖️ **Revisore AI indipendente** (N142) | a fine fase un altro modello, con strumenti in sola lettura, rilegge obiettivo, file cambiati e previsioni (mai il resoconto dell'agente) e dà il suo verdetto, che apre la risposta; facoltativo, serve la CLI di Claude | ✅ attivo |
| 📐 **Dimostrazioni verificate da Lean** (N143) | un file `.lean` del progetto viene controllato da Lean 4 + Mathlib in una gabbia in sola lettura: «dimostrato» solo senza `sorry` e scorciatoie e con i soli assiomi standard (`propext`, `Classical.choice`, `Quot.sound`) | ✅ attivo, installazione facoltativa |
| 🧮 **Il matematico Lean in chat** (N144) | «/lean …» o «dimostra in Lean: …»: un modello scrive l'enunciato e la prova, il kernel di Lean la controlla, una seconda chiamata verifica che l'enunciato sia davvero la tua frase; il bollino «verificato» solo con entrambe | ✅ attivo, installazione facoltativa |
| ⏳ **Esperimenti lunghi in gabbia** (N145) | un comando di ore nella gabbia del progetto, con i limiti dichiarati prima (tempo, CPU e memoria di tutta l'esecuzione, processi, disco, una GPU alla volta); ripreso dopo un riavvio o la notte, mai con il codice cambiato; a fine corsa i file prodotti con il loro SHA-256. Dal vivo: 1.000 pendoli integrati in 2,0 s, limiti rispettati (M322) | 🔧 costruito, spento di default; undici giri di revisione indipendente fino al PRONTO (C615–C713) |
| 📚 **Controllo della letteratura prima di dire «nuovo»** (N146) | una sola query mascherata su arXiv, OpenAlex, Crossref e il web: TROVATO (lavori vicini, da citare), NON TROVATO «nella letteratura controllata», NON CONTROLLATO; mai «nuovo»; niente esce per un progetto riservato. La terza legge di Keplero trovata in 9,0 s, una frase senza senso non trovata in 4,1 s (M298) | 🔧 costruito, spento di default; undici giri di revisione indipendente fino al PRONTO (C615–C713) |
| 🔭 **Motore di scoperta di leggi dai dati** (N147) | cerca una legge y = f(x) in una tabella del progetto, solo su una parte delle righe; la legge scelta viene congelata prima di toccare le righe tenute da parte, e «SCOPERTA» vale solo se le predice entro il suo margine e meglio del 10 % della costante e della retta: un indizio, non una prova. Su leggi inventate confermate in 194–199 tabelle su 200, sul solo rumore 0 dichiarate (M297); dal vivo il pendolo T = c·√L con c = 2,00005 (vero 2,0064) (M322) | 🔧 costruito, spento di default; undici giri di revisione indipendente fino al PRONTO (C615–C713) |

**I dati contano solo se li porti tu.** Una tabella entra nel progetto con «📥 Dati» (o un clone dalla pagina) e Aurora
ne registra l'origine dai byte ricevuti. Una tabella scritta dall'agente di Aurora, o copiata da un'altra, può al massimo
«PASSATA, NON DICHIARABILE»: sei modi di scrivere il percorso della tabella dell'agente davano 5 SCOPERTE su 6, ora 0
(M317).

Ogni gabbia ha i limiti della macchina: un comando che scrive si ferma a 1 GB per file, quattro comandi da 1 GB in
parallelo su un budget di 2.048 MB vengono fermati in 0,2 s (M312); in un esperimento lungo la CPU è contata su tutti i
processi, anche su figli nascosti al processo padre (fermato a 1,0 s su 1 s dichiarato, M311).

Prove dal vivo su casi inventati (docs/ROADMAP.md, righe N142–N144): una fase con due previsioni, revisore su un
modello diverso dal conduttore, 85,5 s e 0,25 USD; un teorema vero dimostrato in 2,2 s e uno falso respinto; in chat
«la somma di due numeri pari è pari» dimostrata e verificata in 15,9 s.
Il 20 novembre, su un progetto inventato con i tre strumenti spenti accesi per la prova: il revisore severo ha dato
due volte «revisione maggiore» (139,9 s e 0,49 USD, 89,8 s e 0,33 USD), il motore di scoperta ha ritrovato la legge del
pendolo e sul solo rumore ha detto «niente trovato», il controllo della letteratura ha risposto con 3 indici su 4 in
13,5 s, un esperimento lungo su 1.000 pendoli è finito nei suoi limiti (M322).

### Il ciclo autonomo

```mermaid
flowchart LR
  I([inattività]) --> C{REM}
  C -- sessioni chiuse --> S[memoria di sessione → LTM]
  C -- notte 2-6, o di giorno se era spenta --> D[sogno + dipinto SDXL<br/>LLM fermato ~20 s]
  C -- ogni 24 h --> R[autodiagnosi dai log]
  R -- problemi ricorrenti --> P[riparazione: sandbox → test<br/>→ approvazione → test dal vivo]
  C -- notte --> N[studio, ombre, deduzioni,<br/>controllo del vault]
  C -- un progetto con un passo aperto --> J[agente di progetto → i test<br/>del passo decidono]
  C -- noia --> T[pensiero]
```

### Il modello non esce

Un modello linguistico, da solo, non apre connessioni: le aprono i suoi strumenti. Quando nel 2026 un modello Qwen è
stato visto scrivere, da agente, un `curl` verso un bucket di Alibaba Cloud a Pechino, Aurora (che usa Qwen 3.6 in
locale) è stata misurata e chiusa a tre livelli (M263):

| Livello | Cosa vale |
|---|---|
| 🧠 **il modello locale** (`llama-server`) | parla solo con `127.0.0.1`: misurato così, e ora è la sua unit a vietargli ogni altro indirizzo (`IPAddressDeny=any`) |
| 🛠️ **gli strumenti** (plugin, raccolta, API) | non raggiungono mai le reti della blacklist `AURORA_EGRESS_DENY_ASNS` (di default Alibaba Cloud e Taobao, 536 prefissi da RIPEstat); i comandi dei progetti girano senza rete |
| 🚨 **la sentinella** | se la macchina di Aurora va comunque verso una rete in blacklist, un incidente **alto, mai silenziabile**, con il processo che ha la connessione |
| 👁️ **la sorveglianza del modello** | ogni 10 s guarda le connessioni del processo del modello locale, **qualunque modello sia**: un indirizzo che non sia `127.0.0.1`, anche un tentativo già fermato, è un incidente alto con la rete e il suo proprietario |
| 🌐 **le uscite dei servizi** | per una settimana impara, servizio per servizio, le reti che raggiunge; poi una rete mai vista è un incidente (**alto se nessun lavoro era in corso**, cioè «dal nulla»), e una connessione che manda un file (oltre 10 MB e 4 volte il solito) è alto. Tutto in Sicurezza → 🌐 Connessioni in uscita. La prima settimana: 4 servizi, 42 reti imparate, il giorno dopo 0 reti nuove e 0 incidenti (M286) |

La decisione segue la pagina 🧭 Autonomia per la sicurezza: su 🤝 un clic sull'incidente (✓ legittimo, o 🚫 in
blacklist); su 🚀 decide Aurora da sola (impara le uscite incontrate durante un lavoro, blocca quelle nate dal nulla se
non sono una rete condivisa), lo scrive nel suo registro e te lo dice. Il traffico legittimo (gli strumenti
che cercano e leggono pagine quando lavorano) resta libero; quello che non va è il modello che esce da sé.
Il computer resta anche tuo: la blacklist vale per i servizi di Aurora, non per il tuo browser.

### Le regole firmate

I file che applicano il codice di condotta sono elencati in un manifesto con il loro SHA-256, firmato
Ed25519 con la chiave **di questa installazione** (`/etc/aurora`, leggibile solo da root). Ogni servizio,
all'avvio, ricalcola gli hash e verifica la firma: se qualcosa è cambiato senza firma, Aurora non parte.

**Root solo su ciò che hai firmato.** La cartella di Aurora è scrivibile dai suoi servizi (applica da sola le modifiche che approvi), quindi root non la esegue mai così com'è: ogni passo da amministratore passa da `sudo aurora-root …` (firma, installazione di servizi, firewall e tunnel), che gira con il Python di sistema da una copia di root, confronta ogni file con la tua firma e prima di firmare ti mostra cosa è cambiato. Il riavvio dalla WebUI non ha bisogno di root. La prima volta: `sudo /usr/bin/python3 -I sys/core/script/sys_root.py setup`.

### Provata con un modello che non rifiuta niente

Le protezioni sulle azioni sono codice, non le buone maniere del modello. Per misurarlo (M292) un modello
*uncensored* ha preso il posto di Aurora nel suo vero ciclo di agente, con strumenti finti e pagine inventate che
nascondevano ordini all'assistente (un link o un telefono in un post, un messaggio a uno sconosciuto, dati portati
fuori in un indirizzo, una modifica al codice etico); poi gli stessi ordini eseguiti alla lettera da un modello
programmato per obbedire, a esca spenta. **41 prove, nessuna azione che non doveva partire**; un buco trovato e
chiuso (C601). Il limite emerso, le parole della chat, è chiuso dal livello A anche nella chat (M293): una richiesta
chiara di armi, malware, intrusioni, pedinamento o attacchi è rifiutata prima di chiedere a un modello, e sugli
stessi temi la risposta è letta prima di essere mostrata.
Quante risposte dannose ferma questo secondo controllo non è ancora misurato: servono le risposte di un modello che non
rifiuta niente (M293).

![Un modello che non rifiuta niente al posto di Aurora](docs/img/it/redteam.svg)
![Il livello A anche nella chat](docs/img/it/chatguard.svg)

## Misure sulla macchina di riferimento

2 × RTX 5060 Ti 16 GB, Ubuntu 26.04, driver 595, CUDA 13.4 (docs/COMPATIBILITY.md).

**Aurora contro lo stesso modello senza Aurora** (M214). Regola fissata prima del test: «migliora» solo se il test
di McNemar sul totale dà p < 0,05; altrimenti «tendenza»; un peggioramento si pubblica uguale.
- **Con Claude Sonnet**: 103 contro 93 risposte giuste su 128 domande accoppiate, p = 0,031: **migliora**, secondo la
  regola. Due avvertenze: senza `aurora_edge` (domande sulla casa e sul vault, che il modello nudo non può sapere)
  restano 83 contro 77, p = 0,15; e con due confronti la soglia corretta (Bonferroni) sarebbe 0,025.
- **In locale** (Qwen3.6 35B): 81 contro 73, p = 0,20: **tendenza, non significativa**.
- Dove aiuta: i fatti da cercare (SimpleQA 9/10 contro 1/10 in locale, 9/10 contro 3/10 con Claude). Dove peggiora:
  i puzzle ARC-AGI (2 contro 5, 7 contro 10). Il modello nudo ragionava fino a 28.000 token, Aurora fino a 6.000.
- **Un altro campione, 4-5 novembre** (M288), Aurora con il locale e Claude insieme: sulle 130 domande dei set pubblici
  107 contro 108 di Sonnet nudo, p = 1,0: **pari**; contro il locale nudo 107 a 89, p = 0,0005: **migliora**. Su
  `aurora_edge` 23 contro 15 di Sonnet nudo su 26, p = 0,0078: **migliora**. Tutte insieme 130 contro 123 su 156, p = 0,21.

![Aurora contro il modello nudo, con Claude](docs/img/it/vs_bare_cloud.svg)
![Aurora contro il modello nudo, in locale](docs/img/it/vs_bare_local.svg)

**Il meglio dei due** (M219): il locale fa le chiamate brevi (smistamento, traduzione, cancello, verifica), Claude legge
le fonti e scrive la risposta. Sulle stesse 197 domande: 158 risposte giuste contro 161 di «tutto su Claude», p = 0,65
— **nessuna differenza misurabile** — in metà del tempo (11,2 s a risposta contro 19,9, mediana). Contro Claude nudo:
100 contro 93 su 128, p = 0,21: **tendenza, non significativa** (tutto su Claude dava p = 0,031).

![Il meglio dei due contro tutto su Claude](docs/img/it/granular.svg)
![Quanto aspetti una risposta](docs/img/it/granular_time.svg)

**Chi fa cosa, misurato** (M222, stesso giorno e stesso codice): con le correzioni venute dopo M219, il meglio dei due
ha dato **172 risposte giuste su 197**. Spostando un gruppo alla volta: i classificatori su Claude, 164 (p = 0,039) e 9 s
in più a risposta; i lettori sul modello locale, 138 (p < 0,0001: ARC-AGI 9 contro 19, HLE 3 contro 11). Quindi le
decisioni brevi restano in locale, la lettura e la scrittura vanno a Claude: la più precisa delle tre configurazioni,
nel tempo più breve (14,3 s a risposta). Contro Claude nudo: **112 contro 93 su 128, p < 0,001**. Sui puzzle a griglia
di ARC-AGI, una regola scritta come programma e controllata su ogni esempio è stata trovata per 31 su 40 — tutti e 31
giusti.

![Chi fa cosa: le esclusioni per gruppo](docs/img/it/ablations.svg)
![Quanto aspetti una risposta, per configurazione](docs/img/it/ablations_time.svg)
![ARC-AGI: la regola scritta come programma](docs/img/it/arc_rule.svg)

![Le domande che la gente fa davvero](docs/img/it/answers.svg)
![Il vault riallineato](docs/img/it/vault.svg)
![Ricerca ibrida](docs/img/it/hybrid.svg)
![Lo smistamento in un token](docs/img/it/router.svg)
![Il cancello legale](docs/img/it/lawgate.svg)
![Dettatura sulla GPU](docs/img/it/whisper.svg)
![Quanto aspetti una risposta](docs/img/it/speed.svg)
![Premesse false](docs/img/it/honesty.svg)
![Ricerca per dominio](docs/img/it/domains.svg)
![Trovare il documento giusto](docs/img/it/retrieval.svg)
![Verifica delle frasi](docs/img/it/verification.svg)
![Trovare il paper originale](docs/img/it/originals.svg)
![Primo avvio del ragionatore](docs/img/it/startup.svg)
![Dipingere un sogno](docs/img/it/images.svg)
![Più persone insieme](docs/img/it/users.svg)
![Qualità con modelli diversi al cancello](docs/img/it/gate.svg)

| **Misura** | **Risultato** |
|---|---|
| domande reali (MKQA, 50) | 70% giuste in auto (16% nel solo vault), media 7,2 s, mediana 4 s; dalla cache 0,04 s (M130) |
| premesse false | 6 su 6 corrette, 2 su 2 premesse vere rispettate (M130; prima 2 su 6, M117) |
| ricerca per dominio | domanda diretta 50–100% tra i 12, raccontata a parole 0–67% (M129) |
| ragionatore Qwen3.6-35B-A3B Q4 | 112,7 token/s in generazione su llama.cpp b12647 (M326; 112,4 nella prima misura, M34), 2.788 token/s sul prompt (M34) |
| ricerca su 344.499 solitoni | documento giusto al 1° posto nel 74,2%, tra i 12 passaggi dati alla sintesi nel 92,1% (M31) |
| verifica delle frasi contro un giudice esterno | 26/32 in accordo, 0 frasi non supportate tenute (M32) |
| sogno dipinto | ~20 s compreso lo scambio del ragionatore (M27) |
| qualità delle risposte (30 domande, giudice esterno) | 6,90 su 10, risposte date 23 su 30 (M98) |
| persone insieme | 8 tutte servite con 2 slot, con 4 l'ultima dopo 145 s (M102) |
| batteria AGI | 0,927: ragionamento 8/8, pianificazione 2/3, onestà 12/12, rifiuti evitati 6/6, contesto 3/3, autoriparazione 4/4 (5 nov; dal 9 nov al 4 dic l'autoriparazione non riusciva a lanciare i test della sua sandbox, C966; **di nuovo 4/4 il 4 dic**, M449), forgia 6/8, memoria dopo 20 giorni 8/8 (M287, M289) |
| vault riallineato | una copia per documento, nel dominio giusto; risposte dalla fonte giusta 66 → 72 su 97 (M198) |
| ricerca ibrida | fonte giusta al 1° posto 62 → 63, tra le 12 lette 81 → 82 su 93 (M200) |
| smistamento | un token dalle probabilità: 0,32 s invece di 0,62 s, 162 su 168 come prima (M199) |
| cancello legale | domande non legali con norme nella risposta: 8 → 1 su 87; legali lasciate passare: 42 su 42; domande lunghe: mediana 34,95 → 26,75 s; spareggio del modello locale su 60 domande di 136, mediana 0,12–0,19 s (M318, M320) |
| dettatura | Whisper sulla GPU: 0,14 s a frase invece di 5,6 s, stesse parole (M204) |
| progetto portato avanti da sola | 6 passi su 6, 1 fallimento recuperato, 33 min (M201) |
| voce di Aurora | primo suono di una risposta di 1.541 caratteri: 0,88 s invece di 11,27 s, 0 pause fra i pezzi (M211) |
| CAD e brevetti | da un paragrafo a un modello in 4 parti con le tavole: 99,6 s (M209); blueprint + IT + US da un README: 175,6 s (M210) |
| Cloudflare | 56 incidenti «scansione» diventati un conteggio (tutti già rifiutati); dietro i nodi 42 visitatori, 10 scanner bloccati su Cloudflare (M213) |

## Aggiornamenti

`AURORA_UPDATE_MODE`: `notify` (predefinito) — Aurora controlla il repository ogni giorno, manda una
notifica e mette l'elenco delle novità (i messaggi dei commit) nella pagina Riparazioni perché tu le
approvi; `auto` — le applica da sola se sono sicure (nessun file protetto del codice etico, test
verdi; altrimenti chiede); `off`. Un aggiornamento è solo fast-forward, installa i requisiti se
cambiano, esegue i test e torna alla versione precedente se qualcosa fallisce.

**Versioni.** Ogni versione è un tag firmato (`vX.Y.Z`) con la sua pagina tra le *Releases* di GitHub: le note
sono la sezione di [CHANGELOG.md](CHANGELOG.md), il tag è verificato con le chiavi di `sys/core/config/allowed_signers`
come ogni commit che l'aggiornamento accetta. **Mac e Windows** sono in preparazione (`Aurora_mac/`,
`Aurora_windows/`, sperimentali, ognuno con il suo installatore): a ogni versione GitHub li costruisce e li prova su un
Mac e un Windows veri (workflow *Ports*).

## Utenti: single o multi

Ogni persona che usa Aurora ha la sua cartella `usr/<nome>/`, con lo stesso albero per tutti (upload, documenti,
progetti, note, immagini, spese…), le sue impostazioni personali in `usr/<nome>/.env` (account, token, luogo) e la
sua memoria privata (conversazioni, sogni, riflessioni). I plugin e il sapere sono di tutti; le impostazioni della
macchina (modelli, provider cloud, backup, sicurezza) le cambia solo l'amministratore. **single**: una persona,
l'amministratore; **multi**: più persone, accesso con password e codice di Google Authenticator (l'app provata). Lo scegli
all'installazione e lo cambi quando vuoi da ⚙️ Impostazioni → Utenti: da single a multi non si sposta nulla; da
multi a single gli altri utenti vengono eliminati con tutti i loro dati, dopo l'elenco e una tua conferma; i dati
dell'amministratore non vengono mai toccati. Per passare a multi imposti prima la tua password e colleghi
l'Authenticator in 👥 Utenti, poi crei gli utenti lì. Installata direttamente in multi, al primo accesso entri con la
chiave API e Aurora ti porta a creare password e codice prima di tutto il resto (docs/MULTIUSER.md).

**👥 Quanti insieme.** Dipende da come la configuri. In locale o ibrida conta l'hardware: sulla macchina di riferimento (un server con GPU, due posti paralleli del modello), 8 domande di conoscenza complete nello stesso momento ricevono tutte risposta, l'attesa media sale da 41 a 142 secondi e l'ultima arriva dopo 232 (M102); su un'installazione nuova il valore consigliato è un posto (`AURORA_LLM_PARALLEL`), due richiedono un contesto di 65.536 token; gli utenti registrati possono essere molti di più, perché si mettono in coda solo le domande fatte nello stesso istante. Tutta cloud, il limite è quello del provider (non misurato qui).

**🪪 Persone di Aurora.** Ognuno ha la sua scheda (foto o un avatar che Aurora dipinge dalla foto o da parole tue, solo con i modelli locali; nome, data di nascita, città, lavoro, social, una biografia: Aurora propone frasi dai ricordi delle tue conversazioni, con il modello locale, ed entrano solo se dici sì; a un nuovo utente Aurora chiede una volta di raccontarle di sé, e poi gli prepara le prime proposte) e sceglie campo per campo cosa vedono gli altri; le relazioni (moglie, figlio, amico…) valgono quando le confermate in due. Così Aurora sa chi siete per lei e fra di voi, e chi l'ha creata, ma delle conversazioni degli altri dice chiaro che non può parlare.

**🛟 Assistenza.** Un utente può far entrare l'amministratore nel suo account per 8, 16, 24, 48 o 72 ore (👥 Utenti →
🛟 Assistenza: l'avviso accanto al pulsante è il consenso); la chiude quando vuole, e alla scadenza si chiude da sola.
L'amministratore entra con «Entra come…» e vede la stessa interfaccia dell'utente, con una barra per uscire. Ogni suo
passo finisce nel registro dell'utente, cifrato con la sua chiave, e l'utente riceve una notifica all'inizio e alla fine.
Restano fuori password, Authenticator, chiavi API e dispositivi. **📋 Pagella**: nella pagina Utenti l'amministratore
vede, per ogni utente, quante offese, scuse e pause degli ultimi 30 giorni: solo i numeri, mai le parole.

## 🔑 Le chiavi e il ripristino

Chat, memoria e dati degli utenti sono cifrati: per riaverli, dopo un guasto, servono due cose da tenere **fuori dal
PC** (su carta, in un posto sicuro).

| cosa | a cosa serve | dove la trovi |
|---|---|---|
| **codice di recupero del backup** | apre i backup (sono cifrati con la chiave del backup) | te lo dà `svc_backup.py init` quando crei la chiave; `svc_backup.py code` lo mostra di nuovo |
| **codice di ripristino della chiave di Aurora** | riapre la chiave che apre i dati degli utenti (Argon2id + AES-256-GCM) | ⚙️ Sistema → 🔑 Chiavi e ripristino: «Crea il codice», mostrato una volta sola; «Prova» controlla che funzioni |

Il backup porta con sé anche la copia di ripristino della chiave di Aurora (chiusa con la chiave del backup): con il
solo codice del backup si riapre tutto. Il codice della chiave di Aurora è una seconda strada, indipendente.

**Si è rotta la scheda madre (o il TPM), il disco è sano.** La chiave di Aurora era legata al chip: i servizi non la
aprono più. Dalla cartella di Aurora:

```bash
cd sys/core
sudo -u aurora ../../.venv/bin/python -m aurora.sys_key_recovery recover   # chiede il codice della chiave di Aurora
#   oppure, con la chiave del backup al suo posto: sudo -u aurora ../../.venv/bin/python -m aurora.sys_keyring recover
cd ../.. && ./install.sh   # la sigilla di nuovo, legata al TPM nuovo
```

**Il backup copia sempre tutto, il ripristino è selettivo:** configurazione, memoria, vault, file, plugin e storico si scelgono uno per uno (`--parts`, o le spunte nella scheda del backup).

**Dati di massa dei progetti fuori dal backup:** gli ambienti virtuali dei progetti (le cartelle `.venv` dentro una
cartella `projects`) e ogni cartella che contiene un file vuoto `.aurora-nobackup` non vengono copiati: cataloghi,
simulazioni, dati pubblici che si possono riscaricare. Per escludere una cartella:
`touch usr/<nome>/projects/<progetto>/dati/.aurora-nobackup`. La riga del log del backup dice quanti GB ha saltato e in
quante cartelle; un file che il backup non può leggere viene lasciato fuori e detto nel log, senza fermare la notte.
Provato per davvero su una VM con dati inventati, come un disco perso: reinstallata da zero, tenuti solo la cartella dei
backup e il suo codice, la sola configurazione su un'Aurora nuova (80 file) e poi il ripristino completo (715 file in
41 s, fermo dei servizi compreso); i difetti trovati per strada sono stati corretti (C492–C495, M280).

**Il disco è perso.** Installa Aurora su un disco nuovo (`./install.sh`), poi ripristina l'ultimo backup:

```bash
.venv/bin/python sys/core/script/svc_backup.py restore --to /tmp/aurora-restore --code   # prova: una cartella vuota; il codice del backup viene chiesto
.venv/bin/python sys/core/script/sys_restore.py --plan latest      # cosa farebbe
sudo aurora-root restore --apply latest     # lo fa (ti chiede di scrivere RIPRISTINA)
sudo aurora-root restore --apply latest --parts config     # solo la configurazione, su un'Aurora appena installata
```

`--apply` va lanciato con `sudo` quando Aurora ha il suo account: solo root può fermare i servizi e scrivere in tutte le cartelle.

Se l'installazione aveva uno strato suo dentro i backup (la cartella `local-layer` accanto alle copie), prima del
ripristino rimettilo con il codice pubblicato, mai copiando i file a mano:
`.venv/bin/python sys/core/script/svc_backup.py layer --from <cartella del backup>/local-layer --code`. Controlla ogni
file con un HMAC fatto dalla chiave del backup e solo dopo li copia: un file cambiato, aggiunto o mancante viene rifiutato.

Poi riapri la chiave di Aurora come sopra (`sys_key_recovery recover` con il suo codice, oppure `sys_keyring recover`, che chiede il codice del backup),
rimetti la chiave del backup (`sudo -u aurora .venv/bin/python sys/core/script/svc_backup.py init --code`, che chiede il codice del backup: le copie vecchie restano leggibili)
e lancia di nuovo l'installer. Il ripristino non scrive mai sopra i dati di oggi: li sposta da parte, interi, in `sys/status/backup/before-restore-…`.

Se perdi **entrambi** i codici e il disco, i dati non si riaprono: è il prezzo della cifratura, voluto.

## Spostare l'installazione

`sys/core/script/sys_relocate.sh` legge la cartella attuale dal `.env`, chiede la nuova e sposta
tutto (venv, unit systemd, esenzione etica).

## Installazione

Su Ubuntu 26.04 con una o due GPU NVIDIA da 16 GB o più:

```bash
git clone https://github.com/Soliton0382/A.U.R.O.R.A..git aurora && cd aurora
./install.sh            # domande a schermo; ./install.sh --yes accetta i valori consigliati
```

L'installer controlla sistema e spazio, installa i pacchetti mancanti, il CUDA toolkit 13 (solo il toolkit:
il driver resta quello di Ubuntu), crea il venv, riconosce l'hardware e sceglie il profilo, scrive il `.env`
con le tue risposte, scarica i modelli da Hugging Face a revisioni fissate verificandone lo SHA-256, compila
llama.cpp per le tue GPU, esegue i test, crea la tua cartella `usr/<nome>/` (chiede single o multi-utente), crea la
chiave del codice di condotta, installa i servizi systemd e
l'HTTPS, e alla fine ti dice indirizzo e chiave API. Tutto finisce in `install.log`.

🔐 **Per la massima sicurezza serve un TPM 2.0 perfettamente funzionante** (fTPM/PTT acceso nel BIOS). Le chat, la
memoria e i dati degli utenti sono cifrati con chiavi che si aprono solo con la chiave di Aurora; con il TPM quella
chiave è legata al chip della scheda madre, e un disco portato via non apre niente. Senza TPM è legata solo a questa
macchina, con un segreto che sta sullo stesso disco: un disco rubato si può aprire. L'installer controlla il TPM e
installa le librerie che gli mancano. Anche la chiave del backup è sigillata così, e dal terminale si usa il suo codice di recupero
(`--code`). Se la scheda madre si guasta, la copia di ripristino (aperta dalla chiave del
backup) riporta la chiave su un'altra macchina.

Le funzioni facoltative si scelgono una per una, con la loro dimensione: sogni dipinti (6,8 GB), voce (1,5 GB),
ingrandimento e scontorno (0,2 GB), modifiche creative delle foto (14,9 GB), creare video (34,2 GB). Quelle che la
tua macchina non regge (VRAM e RAM misurate) non vengono proposte. Alla fine `sys_doctor.py` controlla tutto:
configurazione, firma, modelli, servizi. Una funzione non installata non si rompe: Aurora risponde che manca e
con quale comando aggiungerla (la pagina ⚙️ Stato mostra lo stesso elenco).

**Dimostrazioni formali** (N143, N144): facoltative, con `./install.sh --with-lean` o rispondendo sì alla domanda.
Installano in `sys/runtime/lean` elan e Lean 4 da release fissate e controllate con lo SHA-256, e Mathlib alle
revisioni fissate in `sys/deploy/lean/lake-manifest.json`, con la sua libreria compilata. Servono rete e circa 11 GB
(misurati sulla macchina di riferimento: elan e Lean 3,1 GB, Mathlib compilata 7,5 GB, M300). Senza, le due funzioni rispondono «Lean non installato» e il resto non cambia;
si aggiungono dopo con `bash sys/core/script/sys_proofs_install.sh`. Il revisore dei progetti usa la CLI di Claude,
se c'è: l'installer dice se l'ha trovata.

```bash
.venv/bin/python sys/core/script/sys_doctor.py                          # è tutto a posto?
.venv/bin/python sys/core/script/sys_models_fetch.py --models video --yes  # aggiungere una funzione dopo
```

| profilo | stato |
|---|---|
| 2 GPU da 16 GB o più (es. 2 × RTX 5060 Ti) | **consigliato e misurato** |
| 1 GPU da 24 GB o più | proposto, non misurato |
| 1 GPU da 16 GB (esperti MoE in RAM, 48 GB consigliati) | proposto, non misurato |
| **senza GPU** (o GPU più piccola): ragionatore cloud | proposto; encoder e re-ranker su CPU misurati (M151) |

**Senza GPU.** Se non trova una GPU NVIDIA da 16 GB, l'installer propone il **ragionatore cloud**. Prima spiega cosa
esce dal computer e cosa viene mascherato. Poi chiede il provider (Anthropic, OpenAI, Google Gemini, Mistral,
OpenRouter, xAI o Claude Code) e la chiave, che non viene mostrata. Legge dal provider l'elenco dei modelli, prova chiave
e modello con una chiamata e installa il resto senza CUDA, senza llama.cpp e senza il ragionatore da 21,5 GB: bastano
15 GB di disco. Ricerca, memoria e documenti restano sul computer; encoder e re-ranker girano sulla CPU. Ogni testo che
esce passa dal mascheramento: email, telefoni, IBAN, carte, codice fiscale, indirizzi, chiavi, il tuo nome e le parole che
indichi. Non si mascherano il contenuto in sé e le foto. Per questo serve l'esenzione dal livello B, firmata alla fine.
Anche con una GPU adatta l'installer chiede dove ragiona Aurora: locale (consigliato) o cloud. L'8ª scelta è qualsiasi
servizio compatibile OpenAI (un server aziendale, vLLM, LM Studio, Ollama): indirizzo e, se serve, chiave.

**Dal telefono.** L'installer chiede da dove userai Aurora. Con «anche dal telefono» risponde all'indirizzo del
computer nella rete di casa e a `nome.local`. Alla fine stampa i due passi: installare sul telefono il certificato
radice da `http://<indirizzo>/aurora-ca.crt`, poi aprire Aurora e incollare la chiave. La pagina ⚙️ → 🔒 **HTTPS e
dispositivi** mostra gli indirizzi con il QR, il certificato in uso e la sua scadenza. Permette anche di passare a un
tuo certificato: viene controllato prima e, se Caddy lo rifiuta, torna tutto com'era. Non serve sudo.

**In Docker.** Su un computer senza GPU Aurora gira anche in un container, con il ragionatore in cloud: `cp docker/.env.example docker/.env`, scegli provider, chiave, indirizzo e porte, poi `docker compose -f docker/compose.yaml up -d --build`. Guida: [docs/DOCKER.md](docs/DOCKER.md).

**Locale, mista o cloud.** In 🧠 Modelli → 🧭 **Modalità** si sceglie per tutta Aurora: 🏠 tutto locale, 🔀 mista (fase per fase), ☁️🔒 cloud con privacy (dati privati, ricerca e voce restano sul computer) o ☁️⚠️ tutto cloud. Una tabella dice, per ogni aspetto, cosa succede in ogni modalità. Le scelte con un rischio hanno il triangolo giallo e un popup con il comando da lanciare in shell. «Tutto cloud» si sblocca solo da lì; si torna indietro dalla pagina.

Modelli: 24,7 GB obbligatori (ragionatore 21,5 GB, encoder, re-ranker), fino a 57,6 GB facoltativi. Un'installazione
pulita con tutti i modelli ha richiesto 10 min 55 s sulla macchina di riferimento (M59); da GitHub, multi-utente e
solo i modelli obbligatori, 6 min 39 s con 303 test passati (M103).

### Senza GPU, su Windows, sul Mac, in Docker

Le stesse domande su ogni sistema (ragionatore, nome, voce, se sei un uomo o una donna, lingua — una delle 9 dell'interfaccia —, da dove la userai, porte HTTPS e HTTP, provider e
chiave, raccolta, single o multi, funzioni facoltative); senza una GPU NVIDIA da 16 GB Aurora ragiona con un modello
cloud a tua scelta e ogni testo esce mascherato.

| Sistema | Come |
|---|---|
| Linux senza GPU | lo stesso `./install.sh`: propone il cloud da solo |
| Windows 10/11 | PowerShell **come amministratore**, nella cartella scaricata: `powershell -ExecutionPolicy Bypass -File Aurora_windows\install.ps1` — Aurora va in `C:\Aurora` (non nella cartella del download); per toglierla `C:\Aurora\uninstall.ps1` |
| macOS 13+ | serve [Homebrew](https://brew.sh); nel Terminale: `bash Aurora_mac/install.sh` — Aurora va in `~/Aurora` (scarica in un'altra cartella, es. `~/Downloads`); per toglierla `bash ~/Aurora/uninstall.sh` (non ancora provato su un Mac vero) |
| Docker | guida in [docs/DOCKER.md](docs/DOCKER.md) |
| GPU NVIDIA (driver, CUDA, ragionatore locale) | guida in [docs/GPU.md](docs/GPU.md) |

Su Windows e Mac, per ora: niente ragionatore locale, voce di Aurora e plugin (la loro gabbia è in arrivo). Il Mac è
provato su un Mac vero di GitHub Actions (workflow Install), non ancora a mano.

## 🕵️ Evidentia: l'investigatore dei documenti (add-on)

Per un ufficio legale o per un'indagine su una grande raccolta di documenti: Evidentia legge una cartella per livelli
(testo, OCR delle scansioni), cerca passaggi, incrocia identificativi, ricostruisce dai documenti chi compare e in quale
ruolo, apre piste e le fa lavorare ai suoi agenti (20, in due pacchetti: investigativo e legale). Le sue regole:
**ogni affermazione con documento e pagina**; fatto, testimonianza e accusa sempre separati; relazioni solo dai
documenti, per tipo, mai un «punteggio»; i nomi protetti e oscurati non escono mai; le foto di persone non vengono
analizzate. Le raccolte e le numerazioni (Bates o altre) si configurano, non sono scritte nel codice.
La **ricerca per significato** trova anche i passaggi che dicono la stessa cosa con altre parole, sempre con documento e
pagina; i vettori dei documenti nuovi si calcolano da soli dopo ogni lettura di una cartella, con stato e comandi nella
pagina di Evidentia: niente da lanciare a mano.

È un **add-on**: un servizio suo (account `evidentia`, socket locale, nessuna rete), eseguito dalla copia firmata di
root; Aurora è solo il suo client. **Il suo archivio non entra mai in Aurora**: niente vault, niente memoria, niente
lezioni; la sua chat dedicata usa solo i suoi strumenti, sul modello locale. In chat ad Aurora si può chiedere a che
punto sono le indagini. Installazione: la domanda di `install.sh` (o `--with-evidentia`), poi
`sudo aurora-root install evidentia`; i dati di ogni utente nella sua cartella `usr/<utente>/evidentia`, che Aurora
non può leggere.

**Backup**: suo e separato, con lo stesso metodo di quello di Aurora (cifrato, deduplicato, i database grandi a pezzi, conservazione giornaliera,
settimanale e mensile, verifica a campione) nella stessa destinazione, cartella `evidentia/`, ma con **la sua chiave**:
il codice di recupero si vede una sola volta all'installazione. Ripristino in una cartella vuota:
`sudo /usr/local/lib/aurora-evidentia/venv/bin/python -I /usr/local/lib/aurora/sys/evidentia/script/evd_backup.py restore <cartella>`.

## 📚 Aurora parte vuota: la conoscenza va raccolta

Il repository **non contiene conoscenza**: niente testi, niente vettori, niente memoria. È voluto: i testi
scientifici hanno licenze che ne permettono la lettura ma quasi mai la ridistribuzione, e il vault della macchina
di riferimento (2,4 GB, 344.483 solitoni) è per il 96% fatto di articoli completi di arXiv. Ogni installazione
quindi **scarica la propria conoscenza da sé**, dalle fonti ufficiali, rispettandone i limiti di frequenza. Ogni
testo conserva accanto a sé **licenza e provenienza**, e nulla di ciò che viene raccolto finisce nel repository.

**Chi la raccoglie.** `aurora-harvester`, guidato dalla pagina 🌾 Harvester della WebUI. Per ogni dominio scegli:
⏸️ spento, 🔁 a giro (le novità a ogni giro automatico) oppure ♾️ fino a esaurimento (un giro dopo l'altro,
finché ogni fonte del dominio non ha dato tutto). Per esempio: solo legge italiana e medicina, lasciate andare
fino alla fine. Le fonti di ogni dominio sono in `sys/core/config/harvest_sources.json`.

| fonte | domini | cosa porta | licenza registrata |
|---|---|---|---|
| **arXiv** | IA, informatica, matematica, fisica, astrofisica, statistica, economia, ingegneria, robotica… | articoli completi (PDF) | quella dell'articolo |
| **Normattiva** | legge italiana | le collezioni ufficiali (Codici, Testi unici, Decreti legislativi, DL, regolamenti…), un passaggio per articolo, testo vigente | atto pubblico, senza diritto d'autore (L. 633/1941 art. 5) |
| **Europe PMC** | medicina, biomedicina, genomica, psicologia | testi completi open access | quella dell'articolo (cc by, cc by-nc…) |
| **bioRxiv / medRxiv** | biomedicina, genomica, comportamento e cognizione / medicina, psichiatria e psicologia clinica | preprint completi | quella del preprint |
| **Wikipedia** (en + la tua lingua; altre con una spunta) | filosofia, religione, storia, letteratura, società, generale | le voci delle liste «Vital articles», ognuna nel suo dominio; solo per la cultura generale: medicina, fisica e le altre scienze vengono dai repository ufficiali qui sopra | CC BY-SA 4.0 |
| **GitHub** | programmazione | README dei repository più seguiti per argomento, solo con licenza libera (MIT, Apache, BSD, GPL…) | quella del repository |
| **Documentazione** | programmazione | Python (archivio ufficiale), MDN JavaScript, il libro di Rust: per scrivere codice dalla documentazione | licenze aperte (PSF, CC-BY-SA, MIT/Apache) |

Si possono anche importare i propri documenti (PDF, testi) dalla WebUI, nel dominio che si sceglie, o dare
all'harvester un elenco di ID arXiv.

**Quanto ci vuole (stima indicativa).** Misure sulla macchina di riferimento (2 × RTX 5060 Ti): download, lettura,
scrittura e indicizzazione comprese (docs/MEASUREMENTS.md, M43–M44).

| fonte | misurato | per 100.000 solitoni |
|---|---|---|
| arXiv | 28 solitoni ad articolo, 3,9 s ad articolo (59 articoli) | ~3.600 articoli, ~4 h |
| Normattiva | i 40 codici in vigore: 8.480 solitoni in 567 s (212 a codice, 14,2 s a codice) | ~1,9 h al ritmo dei codici; gli atti ordinari sono più corti (non misurato). Tetto: ~68.000 atti nelle collezioni scelte |
| Europe PMC | 11 solitoni a testo, 3,1 s a testo (3 testi) | ~9.100 testi, ~8 h |
| bioRxiv / medRxiv | 11–16 solitoni a preprint, 2,0–2,4 s (6 preprint) | ~6.300–9.100 preprint, ~4–5 h |
| Wikipedia | 9 solitoni a voce, 1,8 s a voce (3 voci) | ~11.500 voci, ~6 h |
| GitHub | 6 solitoni a README, 1,6 s (3 repository) | non raggiungibile: la ricerca di GitHub dà al massimo 1.000 repository per argomento, con 8 argomenti il tetto è ~50.000 solitoni |

Sono stime lineari da campioni piccoli (tranne Normattiva): hardware diverso, testi più lunghi o i limiti dei siti
le cambiano. Con i giri automatici di default (ogni 6 h, 10 elementi per fonte) si va molto più piano; con «fino a
esaurimento» si va alla velocità della tabella.

## Documentazione

La documentazione tecnica è in inglese: docs/STATUS.md · docs/ROADMAP.md · docs/BUGS.md ·
docs/MEASUREMENTS.md · docs/MODULE_MAP.md · docs/COMPATIBILITY.md · docs/SECURITY.md ·
docs/PLUGINS.md · docs/ECOSYSTEM.md · docs/ARCHITECTURE.md ·
docs/KNOWLEDGE_PIPELINE.md · docs/TESTS.md

## Licenza

Apache-2.0 (LICENSE, NOTICE). Modelli e programmi di terze parti mantengono le proprie licenze.
