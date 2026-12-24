# Security policy

🇬🇧 **English** · 🇪🇸 [Español](SECURITY.es.md)

ClearCut opens files that come from other people and downloads programs that then run on your computer. When in doubt, the safer
option wins.

## Reporting a problem

Please **do not open a public issue** for a vulnerability. Use the **Report a vulnerability** button in the *Security* tab of this
repository. Say what you did, what happened and, if you can, attach an example. You will get an answer within a week, and confirmed
problems are fixed before any new feature. Only the latest version receives fixes.

## What it protects against

| Who | Wants to | What stops them |
|---|---|---|
| A tampered download | Run something else on your computer | HTTPS only, even after a redirect; exact version, size and SHA-256 written in the code for Python, every package, the voice cleaner and every AI model; nothing is compiled or executed while installing |
| A project (`.clearcut`) someone sends you | Read files, connect to their computer or freeze the app | It is data with known fields, types and limits, never code. Network folders are asked about first |
| A video, playlist or subtitle file | Go online, freeze the window or run something | Lists with internet addresses are refused; size limits; the text is drawn, never interpreted |
| A ZIP with malicious names | Write outside its folder | The whole ZIP is refused |
| A file with a strange name | Inject commands | No shell is used: every program receives its arguments as a list |
| An AI you connect, or a text in your project written to fool it | Change more than you asked or read your files | It can only propose changes from a closed list, checked one by one, and nothing happens until you accept; it cannot name files outside the project's library |
| Someone after your AI key | Read it from a file or have it sent elsewhere | It is kept in the system keychain, never in a file; it only travels over HTTPS to the service you chose, without following redirects |
| Another user of the same computer | Plant a program or read your temporary files | Everything lives in your user folder, and temporary folders are private |

## Design rules

- No administrator rights, ever. No accounts, statistics or telemetry: your video, voice and photos never leave the computer. The
  only exception is «Edit with AI», and only if you connect one: the window says what is sent and to whom.
- AI models are data (ONNX, CTranslate2), never `pickle`.
- Every Monday, and on every change, the pinned dependencies are checked against the [OSV](https://osv.dev) vulnerability database.
- Uninstalling deletes only what ClearCut created.

**Known limit:** the program is not signed with a paid certificate, so Windows and macOS warn you the first time if you download the
ZIP. Download it only from this page.

The full review, in Spanish: [docs/SEGURIDAD.md](docs/SEGURIDAD.md).
