# SPEC — A build for every finished change

| | |
|---|---|
| **Version** | 1.3 |
| **Source** | user via external chat |
| **Status** | In progress |

## 1. Today (verified in code)
- «Updates» (1.2.0) offers the newest tag `vX.Y.Z`; the daily check asks once per version. Ready-made images exist only
  for the versions the owner publishes by hand. The `news` channel follows main but builds on the owner's computer.
- New container settings (compose) and a new image of Hephaestus are left to the installer. «Back to the previous
  version» builds on the computer. Old images stay on the disk.
- The page names Docker and Ollama.

## 2. Goal
Every finished change can be installed at once, from the button in «Updates» and with the one-click installer. Official
versions stay the owner's decision and take the intermediate builds away.

## 3. Scope and design
### 3.1 Numbers
`vX.Y.0` = official, published by the owner. `vX.Y.1`, `.2` … = builds. They are ordinary versions: the button of 1.2.0
and the installer see them without any change. An urgent fix is simply the next build. Patch numbers before 1.2.1 were
official and are never deleted.
### 3.2 Making a build (`images.yml`)
Starts when «Hestia Tests» of a merge on main is green and the merge is still the newest commit. Nothing is made when
only docs, tests or tools changed. Images for PC and ARM, all or nothing; then the GitHub pre-release with its tag, last,
so the button never offers a version without images. One build at a time; waiting ones collapse into the newest.
### 3.3 Cleaning
After an official version: GitHub release, tag and images of the builds before it are deleted (`tools/release/builds.py`).
An image still called `latest` or with any other name stays.
### 3.4 The button is enough
A module whose pages or libraries changed gets its new image, not only a restart: the page of 1.2.0 left the modules'
pages old. Each module is compared with the version of the image it runs, so one left behind catches up. The button of 1.2.0
does not know this: after its restart the new version sees what was left behind (images, container settings, new modules)
and completes that same update by itself, once. An update that brings new container settings or a new Hephaestus is applied by the page too; «Back» uses the images already
on the disk; after an update only the images in use and those of the previous version stay.
### 3.5 Texts
No names of the programs underneath (Docker, Ollama) where the owner does not need them.

## 4. New feature checklist (`docs/MARKO-RULES.md`)
1. Real job for the owner: having each change without waiting for a release.
2. Owner module (R1): Hephaestus (updates); CI.
3. Configuration: none new.
4. Push or poll; automatic and manual: builds automatic, install on his yes.
5. Who confirms: the owner, as today.
6. WebUI and Telegram: same page and tools.
7. Stop, correct, undo: «Back to the previous version».
8. Docs that change: hephaestus, ARCHITECTURE, SETUP.
9. Texts: English in code, Italian in the catalog.

## 5. Acceptance criteria
- [ ] A merge on main makes a build that a 1.2.0 installs from the button.
- [ ] The installer takes the same build.
- [ ] Builds are deleted by an official version, official ones are not.
- [ ] A build with new container settings is applied from the button.

## Added in 1.3
- A version is offered and started only when every image this home needs can be downloaded (only a registry 404 counts as
  «not out»). Nothing is touched before that check.
- The owner never reads a raw error: a sentence of ours on the page and in the notice, the raw one in the log.
