# PROGRESS

- [x] Strata's API read in its documentation; state on the PC looked at
- [x] Bench scripts (`tools/model_bench`)
- [x] Strata found by itself, key, thinking level, window with the key, off = passed over
- [x] Docs, swagger, Italian texts, tests written
- [x] The three models tried on the PC (21 requests, two rounds, no thinking; all IQ3_S, context 131072, RTX 4080 SUPER, 64 GB):

      | | Right | Median | RAM left (lowest) | First tool wrong |
      |---|---|---|---|---|
      | Qwen3.8-Flash-Next | 42/42 | 7.8 s | 10.4 GiB | none |
      | Muse-Glimmer 1.5 30B | 40/42 | 14.6 s | 31.7 GiB | an expense |
      | NemoChonk-Nano-95B | 35/42 | 6.9 s | 10.6 GiB | list of the houses (no tool), deadlines, mood, discard a house (number in place of the link) |

      Counted again: «discard house 12» needs the link, so looking the house up first is right.
      With low thinking no better, and slower. Recommended: Qwen3.8-Flash-Next without thinking
- [x] The owner chose Qwen3.8-Flash-Next
- [ ] It enters the lists after the Raspberry has this version
- [x] The Raspberry connected without a key (sharing on, one Windows firewall rule only for the Raspberry); it answered a
      question from the Oracle container. Not in any list of models yet. Version 1.2.0 there does not send the thinking
      level, so a short answer took 30 s: solved by this work, to be seen after the update
- [ ] Real run from the Raspberry: a chat answer, a tool, the PC off, a memory found
- [x] Whole conversations: `tools/model_bench/test_copy.py` (a second Hestia with made-up data) and `chats.py` (56
      conversations, 68 requests, 23 areas), tried in the cloud with the fake model
- [x] The same with Qwen3.8-Flash-Next and Muse-Glimmer on the PC
- [x] A Strata that is ready but silent (video memory taken by another program, seen on the PC: 184 s without an answer) is
      given up in time and rests two minutes
- [x] The same with the real Strata: answers and tool calls in pieces
- [x] The window of the real Strata (131072, it was taken as 8192): the list of the houses from 3 of 18 in 110 s to 18 of 18 in 29 s
- [x] Whole jobs over many messages (`chats.py run --set long`, `chats_long_it.json`): second thoughts, corrections, and at
      the end what must be really there; every end state reached by hand with the tools on a test copy
- [x] In chat the favourites and the visits could be written but not read back: `scout_search` says them
- [x] The long jobs with Muse and Qwen on the PC; what a larger context costs; the busy card tried for real
- [x] A model stuck on the same words is stopped and the next one answers (Muse on the PC, twice, 55 minutes each)
- [x] «I added the bread» without adding it, «yesterday» written on today: the two notes and the missing date that led the model there
- [x] «Stop» left the graphics card writing (22,886 to 23,871 tokens after it); a set could only be added, never corrected
- [x] Two changes of one turn on the same card wiped each other, both told as saved (every module)
- [x] Muse repeated: 68 of 77 short, 7 of 12 long; the busy card tried for real (question, queued answer, use it anyway, background waits); «Stop» in 4 s
- [x] Faults seen there: «4x8 60kg» saved as 4 kg, products used not readable, gauge at 100 % with the window not read, «Unavailable» left after the answer, stuck word seen late
- [x] Qwen, run by a script on the PC without anybody following it: 72 of 77 short, 11 of 12 long, never stuck; 256k loads (tried up to 106k tokens); «Stop» in 1.5 s; comparison given to the owner
- [x] Faults seen there: a queued message never answered when the card was busy only briefly, «do not disturb» told in UTC, «bench» saved as the bench dip
- [x] Last round on the PC with the code of PR 264: card busy 40 s and 3 minutes, the answer arrives by itself (47 and 51 s after the card is free); phone, do not disturb and bench right. The queued answer was drawn as raw text: fixed
