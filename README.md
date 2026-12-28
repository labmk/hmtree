# HMTree

HMTree is a family tree for a server at home. The names, the dates and the photographs stay on that
server.

The tree is a drawing that can be moved around: every person is a card, the lines between the cards are
marriages and births. People are added one at a time or imported from a file of another genealogy
program. It works on a phone, and in English, German, Russian and Armenian.

![HMTree's tree view: cards for an invented family in four generations, joined by lines for marriages and births](docs/images/main.png)

## What you get

- **The tree as a canvas**: pan, zoom, search and step between matches; a 200-person tree stays fast.
- **Several trees** with their own editors and readers, and an all-trees view. A relative who
  belongs in two trees is one shared record, not typed twice.
- **Map, timeline and an event stream**, with estimated dates for people without a date.
- **A review queue** for what the app is unsure of, where "nobody knows" is an answer, and a
  completeness score.
- **Photos, recordings and video**, social handles, addresses and places.
- **GEDCOM 5.5.1 and 7 import and export**, a full backup export, GDPR export and erasure.
- **An optional assistant** that reads a spreadsheet or a photo of a paper chart and proposes
  people; nothing is written until you confirm.
- **Works offline** on a phone once you keep a copy; installs to the home screen.
- **New languages** are a file dropped in, no rebuild.

## Install

HMTree runs only under [HMC](https://github.com/labmk/HMC), a control panel for a small home
server that installs, updates and backs up apps like this one. HMC also signs people in.

In HMC open the **App Store**, choose HMTree, and press **Install**.

The assistant is off until HMC's Models section chooses a model for it. The map asks an outside
tile server and can be turned off.

## Limits

- It does not run without HMC.
- Without a connection, chat, AI import, merging, sharing and the places list do not work.
- Media is shown to anyone signed in who can read the person; there is no per-file permission.
- An administrator can read every tree.

## Documentation

- [How to use it](docs/user.md)
- [How it is built](docs/architecture.md)
- [Running it](docs/operations.md)
- [Development](docs/development.md)
- [Changes](CHANGELOG.md)
- [Contributing](CONTRIBUTING.md), [Security](SECURITY.md), [Third-party notices](THIRD-PARTY.md)

MIT licence, see `LICENSE`. Source: <https://github.com/labmk/hmtree>.

Made with AI, directed by a human: [AI declaration](AI-DECLARATION.md).
