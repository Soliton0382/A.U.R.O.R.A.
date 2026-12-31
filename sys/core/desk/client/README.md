# Aurora sul computer — installazione

Il pacchetto `aurora-desk-client.tar.gz` porta Aurora su un computer Linux dove Aurora **non** è installata:
la finestra di Aurora, il modulo dell'indirizzo (lo stesso dell'app Android), l'accesso e le notifiche sul desktop.
Sulla macchina dove gira Aurora non serve: c'è già.

## Sistemi supportati

| | Requisito |
|---|---|
| Sistema | Linux Mint 21 o più recente, Ubuntu 22.04 o più recente, Debian 12 o più recente |
| Processore | x86_64 (64 bit) |
| glibc | 2.34 o più recente (le librerie Qt 6.10 sono costruite per questa) |
| Desktop | una sessione grafica: X11 o Wayland (Cinnamon, MATE, Xfce, KDE, GNOME) |
| Rete | il computer raggiunge la tua Aurora via HTTPS (per esempio `https://<indirizzo>:8443`) |
| Spazio | circa 700 MB nella tua home (Qt e il suo browser) |

## Installazione, passo per passo

1. **Scarica il pacchetto** dalla tua Aurora: menu **📱 App → 🖥️ Aurora sul computer → «Scarica il pacchetto per il
   computer»**. Il file è `aurora-desk-client.tar.gz`.
2. **Apri un terminale** nella cartella dove l'hai scaricato (di solito `~/Scaricati` o `~/Downloads`).
3. **Decomprimi**:
   ```
   tar -xzf aurora-desk-client.tar.gz
   ```
4. **(Facoltativo) Controlla il computer** senza cambiare niente:
   ```
   sh aurora-desk-client/check.sh --address https://<indirizzo-di-aurora>:8443
   ```
   Ogni riga dice ✅, ⚠️ o ❌. Se c'è un ❌ il computer non è supportato e l'installazione si ferma da sola.
5. **Installa**, come utente normale (non con `sudo`):
   ```
   sh aurora-desk-client/install.sh
   ```
   L'installatore:
   - rifà il controllo del sistema;
   - se mancano dei pacchetti di sistema, te li elenca e **chiede la password** per installarli con `apt`
     (solo quelli della sua lista fissa, dai repository del sistema);
   - crea l'ambiente Python di Aurora in `~/.local/share/aurora-desk-client` e scarica da PyPI le versioni di Qt
     provate (`requirements.txt`: PyQt6 6.10.2, PyQt6-WebEngine 6.10.0; circa 240 MB, una volta sola);
   - aggiunge il comando `aurora` e la voce «Aurora» nel menu.
6. **Avvia Aurora** dal menu, oppure con `aurora` nel terminale. La prima volta chiede **l'indirizzo della tua Aurora**
   (per esempio `https://aurora.lan:8443`) e poi l'accesso con il tuo utente, come l'app Android.

## Aggiornare

Scarica di nuovo il pacchetto dalla tua Aurora e rilancia `sh aurora-desk-client/install.sh`: sostituisce la finestra
e tiene l'indirizzo e l'accesso.

## Togliere

```
sh aurora-desk-client/install.sh --remove
```
Toglie la finestra, il comando, la voce del menu e l'accesso salvato. I pacchetti di sistema installati con `apt`
restano (possono servire ad altri programmi); se vuoi toglierli, sono elencati in `check.sh`.

## Se qualcosa non va

| Messaggio | Cosa fare |
|---|---|
| ❌ Sistema / glibc | il computer è troppo vecchio per Qt 6.10: aggiorna il sistema |
| ⚠️ nessuna sessione grafica | lancia il terminale dal desktop, non da una connessione SSH |
| ⚠️ Aurora non raggiungibile | controlla indirizzo e porta (8443), che il computer sia nella stessa rete o in VPN |
| `apt` non trova un pacchetto | l'installer fa già `apt update` e sceglie da solo il nome giusto per il tuo sistema (per esempio `python3.12-venv` al posto di `python3-venv`, `libasound2` o `libasound2t64`); se ne manca ancora uno, il nome è scritto in chiaro: controlla le «Sorgenti software» (Mint) e rilancia |
| ❌ Qt non si carica | l'installer prova il browser di Qt prima di finire e scrive quali librerie mancano («manca: …»); il dettaglio è in `~/.local/share/aurora-desk-client/selftest.log` |
| la finestra non si apre | lancia `aurora` nel terminale e leggi l'errore |

## Cosa installa e dove

| Dove | Cosa |
|---|---|
| sistema (con `sudo`, via `apt`) | solo i pacchetti mancanti dell'elenco di `check.sh`, con il nome che hanno sul tuo sistema |
| `~/.local/share/aurora-desk-client/system.env` | cosa ha trovato l'installer: sistema, Python, pacchetto venv, tipo di sessione (utile se qualcosa non va) |
| `~/.local/share/aurora-desk-client` | l'ambiente Python di Aurora e la finestra |
| `~/.local/bin/aurora` | il comando |
| `~/.local/share/applications/aurora-desk-client.desktop` | la voce del menu |
| `~/.local/state/aurora-desk` | l'indirizzo e l'accesso |

**System tray:** Aurora mette un'icona vicino all'orologio. Un clic apre o nasconde la finestra; dal menu dell'icona,
«Apri Aurora» la apre e «Esci» la chiude davvero. Chiudendo la finestra Aurora resta lì, e le notifiche continuano ad
arrivare. A ogni accesso parte da sola, solo con l'icona (la voce sta in `~/.config/autostart/aurora-desk-client.desktop`;
se non la vuoi, toglila da «Applicazioni d'avvio» di Mint). Se il desktop non ha una system tray, chiudere la finestra
chiude Aurora come prima.

Questa versione porta **la finestra**. La parte che impara e agisce sul computer (Aurora Desktop completa su più PC,
N177) arriva per fasi: vedi il progetto nella ROADMAP.
