# PROGRESS

## Part 1 — defects
- [x] Live list of the Claude models (API key and subscription), program kept new
- [x] Names instead of ids in activity, usage, models, widget; uses named by area; gate extended
- [x] Settings: a model is chosen from the list of its service
- [x] Tests, docs, swagger
- [x] Real run of the program: list read and a newer copy installed
- [x] Look at the pages on the test bench

## Part 2 — the page
- [x] Drawings (A by use, B by service; A redrawn with several services)
- [x] Owner's choice: A (2026-12-25)
- [x] Who answers: own list for the conversation, Claude as a step like the others, pause and next model
- [x] Page, services, search and download of local models, uses with their own list
- [x] In words, with confirmation; the card is visible from every page and the page shows the change at once
- [x] Tried on the test bench, computer and phone, real Claude and Gemini

## Part 3 — the guided setup
- [x] Same page inside the setup, lists filled from what is connected, old steps and their code removed
- [x] Tried on the test bench, computer and phone; flow in `tools/cloud_test/flows_release.py`
- [x] Tests, docs, swagger
- [x] The answer of «Test» never carries the raw error of a service (note 111 of the code analysis)
- [x] «Connect»: services with a free part first with the mark, programs to install only when none is found, «Search again»
- [ ] The owner looks at it with the next version

## Part 4 — after the owner's real run (2026-12-25)
- [x] «Remove this service» and «Remove the key» ask their question in the guided setup too (the hosts were only in the shell)
- [x] «Save and try» with the Claude limit used up: access good, back at the hour Claude says; same words read by the chat and the developments
- [x] Heading in plain words
- [x] Drawings shown, his choice: clean like A, order for each job
- [x] Remove and order without opening anything, new words, lists filled without Opus and with the free services first in the background
- [x] Every button pressed on the test bench, computer and phone; `first_setup.py` and `flows_release.py` follow the new page
