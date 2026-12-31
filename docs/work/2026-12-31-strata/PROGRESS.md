# PROGRESS

- [x] Strata's API read in its documentation; state on the PC looked at
- [x] Bench scripts (`tools/model_bench`)
- [x] Strata found by itself, key, thinking level, window with the key, off = passed over
- [x] Docs, swagger, Italian texts, tests written
- [x] The three models tried on the PC (21 requests, two rounds, no thinking; all IQ3_S, context 131072, RTX 4080 SUPER, 64 GB):

      | | Right | Median | RAM left (lowest) | First tool wrong |
      |---|---|---|---|---|
      | Qwen3.8-Flash-Next | 40/42 | 7.8 s | 10.4 GiB | discard a house |
      | Muse-Glimmer 1.5 30B | 38/42 | 14.6 s | 31.7 GiB | an expense, discard a house |
      | NemoChonk-Nano-95B | 37/42 | 6.9 s | 10.6 GiB | list of the houses (no tool), deadlines, mood |

      With low thinking 18-19 of 21, and slower: no gain. Recommended: Qwen3.8-Flash-Next without thinking
- [ ] The owner chooses the model; it enters the lists after the Raspberry has this version
- [x] The Raspberry connected without a key (sharing on, one Windows firewall rule only for the Raspberry); it answered a
      question from the Oracle container. Not in any list of models yet. Version 1.2.0 there does not send the thinking
      level, so a short answer took 30 s: solved by this work, to be seen after the update
- [ ] Real run from the Raspberry: a chat answer, a tool, the PC off, a memory found
