# Aurora's Android app — changelog

## 0.5.15 - 2026-12-26

- Security audit: the app answers a page's requests only while its window is on Aurora's own page (C1075), and a 3D model found by the window is sent to Aurora only after the person says yes in a dialog (C1076).

## 0.5.14 - 2026-12-20

- The cause: the temporary file of a 3D model had a one-letter prefix, which Android refuses («Prefix string too short»): now «model-» (C1033).

## 0.5.13 - 2026-12-20

- Headers sent with a 3D model keep printable ASCII only (a cookie with other characters stopped the sending); a failure is also shown alone, kind and place first (C1033).

## 0.5.12 - 2026-12-20

- A 3D model sent to Aurora that fails shows the failure (its kind, message and place in the app) instead of closing the app (C1033).

## 0.5.11 - 2026-12-20

- 3D models into Aurora (N180 §14). A model downloaded inside the app's window — the community models site in the
  printers page's «Community» tab, a .stl, .3mf, .obj, .step or a .zip of them — is fetched by the app (also when the
  site hands the page a blob: or opens the file as a popup) and sent to the user's «Modelli 3D» on Aurora
  (POST /v1/aurora/models3d, the device's login): «Modello inviato ad Aurora», then Aurora's own «Preparo e stampo?».
  At most 300 MB, a zip's model files one by one (at most 50). Any other download as before.
- «Condividi → Aurora»: the same files shared from another app (the printer maker's app, the browser's downloads) go
  to the same place after a «yes» on the phone; another app opening that screen by itself sends nothing.

## 0.5.10 - 2026-12-18

- The approval screen also takes Aurora's free plans (N178): root's own summary of the plan (computer, app, where —
  the virtual desktop or YOUR desktop —, whether the mouse moves, each line with its class), the same «which
  program?» gesture, then the fingerprint. Refusing a plan is signed too (root pauses Aurora's plans for a while).

## 0.5.9 - 2026-12-05

- The app's own sentences (pairing, approvals, notifications, permissions) in the seven languages of the interface
  too — German, Spanish, French, Japanese, Brazilian Portuguese, Russian, Simplified Chinese — made from the English by
  the local model with the web's (N181, sys/core/script/i18n_android.py) and aligned at every publish; a phone in
  another language keeps Italian, as before.

## 0.5.8 - 2026-12-02

- The desktop's pairing and approval screens kept clear of the status bar and the camera's cut (Android 15 draws
  apps edge to edge: the text ran under the clock and the wifi), and a «Chiudi» button once it is over.
- The approval screen says where the action happens (the virtual desktop in a window, or the real desktop: root's
  choice, signed in R) and refuses anything signed that is not a request (N157 4a, review 5 N2).

## 0.5.7 - 2026-12-02

- The pairing screen updates by itself once root trusts the phone's key (`desk phone`): a notification «Telefono
  appaiato» and the screen shows it; opened again later, it says where the pairing stands.

## 0.5.6 - 2026-12-02

- N157, the desktop's approvals (Android 11+): pairing with root's desktop verifier (its fingerprint compared with
  the terminal's; a key made in the phone's Keystore, used once per fingerprint or PIN, attested to root) and a native
  screen for an action Aurora asks on the PC (the verifier's signature checked, the right program among three, then the
  fingerprint). Not exported, never captured, never pressed through an overlay.

## 0.5.5 - 2026-11-12

- The key for the page's actions goes to the WebUI itself only: a preview or a file opened as the window's page (a
  page a model wrote) gets none, and can ask the phone nothing (C594).
- The assistant's screen (a live call) opens for this app and for the system only: another app can no longer start
  it. The long press, the gesture and «Parla con Aurora» work as before.
- A link that leaves the app opens only when it is a web address (http, https): no dialler, no message, no other
  app's own links from a page.
- Asking whether the notifications are on, and opening their settings, need the page's key too.

## 0.5.4 - 2026-11-12

- The page's actions on the phone (an action Aurora was asked for, calling Aurora) need a key the app gives the main
  page only, made anew at every page: a sandboxed frame inside it (a document or a preview a model wrote) can no
  longer open a link, set an alarm or dial (C565). The WebUI passes the key; with an app of before it calls as before.

## 0.5.3 - 2026-11-03

- A WhatsApp message goes to the number WhatsApp has linked to the contact, not to the contact's first number (owner:
  «ha cercato di scriverlo ad un numero che non era su whatsapp»). A call or an SMS by a name: the exact name first,
  then the default number, then the mobile one.

## 0.5.2 - 2026-11-02

- The assistant has its own screen (owner: «se apro l'assistente si vede il full screen dell'assistente»): the long
  press, the gesture or «Parla con Aurora» open it straight away, with no page to load. No words on it: the brain as a
  watermark, its areas lit by what Aurora is doing, the steps' icons sliding under it, the scope showing who speaks
  (blue the owner, green Aurora); ✕ or back closes it. It listens at once, with no greeting.
- WhatsApp messages open straight in WhatsApp with the text written, the contact's number put in the international
  form its link needs.
- The chat's 📞 call is the plain call again (earpiece, proximity).

## 0.5.1 - 2026-11-01

- The assistant is a call to Aurora (owner: «gestire aurora assistente come se fosse una chiamata ad aurora ma con la
  gestione delle azioni cellulare»): the long press, the gesture or «Parla con Aurora» dial her as the chat's 📞 does,
  answered and on the loudspeaker, without the proximity sensor. In the call, the message «phone» is an action done
  by `PhoneActions` and its result sent back («phone_result»), which Aurora says; a plain command («apri YouTube»,
  «timer di 5 minuti») is understood by Aurora without a model, so it is done in the time of a sentence. A call that
  hands the screen to another app ends once she has said so.

## 0.5.0 - 2026-11-01

- N68, Aurora as the phone's assistant: chosen in Settings → Apps → Default apps → Digital assistant
  (`AssistService`, `AssistSessionService`, a recognition service that declines so other apps keep the phone's own),
  the long press or the gesture opens the chat with the conversation hands-free already on; also the launcher's
  long-press shortcut «Parla con Aurora» and `ACTION_ASSIST`. Nothing listens in the background.
- Phone actions (`AuroraApp.act`, `PhoneActions`): what Aurora is asked for in the chat is handed to the phone's own
  apps — a page, a web search, an app by its name, an alarm or a timer, an event in the phone's calendar, the
  navigation, a call or a message (WhatsApp or SMS) prepared, to a number or to a contact by name. The call and the
  message are only prepared: the owner presses call or send. New permissions: the clock's alarm, the contacts (asked
  the first time a name is used).

## 0.4.1 - 2026-10-27

- Full screen for the page (the music player's visualiser): the element over everything, the system bars hidden in
  immersive mode (a swipe shows them for a moment), back or the page's own button leave it (`onShowCustomView`).

## 0.4.0 - 2026-10-26

- Calling Aurora: the 📞 in the chat's bar (in the app only) opens the call screen already answered
  (`AuroraApp.callAurora`, a new bridge method that takes only a call id); Aurora prepares the call with
  `POST /v1/aurora/call/dial`, rings no phone, and answers «Ciao, dimmi pure.».

## 0.3.1 - 2026-10-25

- A call answered on another phone stops ringing here (the line's «call_answered» event).

## 0.3.0 - 2026-10-25

- F3: calls. Full-screen ring even with the phone locked (full-screen intent, call style, insistent ringtone),
  answer or decline from the notification too; in a call: time, lines, mute, speaker, hang up; screen off at the ear.
  Voice at 16 kHz on a WebSocket (its own client, `Ws`) on the HTTPS port, with Android's echo canceller and noise
  suppressor.
- A notification tapped with the WebUI already open changes page without reloading.
- The full-screen notification permission asked once (Android 14+).

## 0.2.1 - 2026-10-25

- F2: the line (LineService, a «remoteMessaging» foreground service): `GET /v1/aurora/line` held open 50 s, the
  notifications chosen for push arrive with no third-party service; it starts with the app, when the page is loaded
  and when the phone starts; it stops when the login is no longer valid. A tapped notification opens the right page.
- Notifications and battery: the permission asked once, the battery saver's exemption asked once.
- A bridge for the WebUI (`AuroraApp.notifications()`, `AuroraApp.settings()`): the 🔔 shows in the app too.
- `build.py --to DIR`: the APK copied where the WebUI offers it.

## 0.1.0 - 2026-10-25

- F1: the WebUI in a window (welcome, address and port, the WebUI's login, the microphone only for Aurora), built
  without Gradle (build.py).
