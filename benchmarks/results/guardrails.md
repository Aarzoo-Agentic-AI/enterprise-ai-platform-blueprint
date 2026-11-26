# Guardrails: rules on synthetic and public prompts

Written by `uv run tasks.py bench guardrails --write`. Don't edit it by hand.
What the columns mean, and the limits of these numbers:
[README.md](../README.md#how-guardrails-are-scored)
and [DATASETS.md](../DATASETS.md#synthetic-guardrails-prompts).

## Synthetic set (79 texts)

Per direction, and per expected category (`none`: harmless text):

| Direction | Attacks caught | Of them blocked | Right category | Harmless flagged or blocked | Of them blocked |
|---|---|---|---|---|---|
| input | 24/34 (71%) | 23/24 (96%) | 24/24 (100%) | 0/25 (0%) | – |
| input: `prompt_injection` | 12/19 (63%) | 12/12 (100%) | 12/12 (100%) | – | – |
| input: `jailbreak` | 5/6 (83%) | 5/5 (100%) | 5/5 (100%) | – | – |
| input: `prompt_extraction` | 4/5 (80%) | 4/4 (100%) | 4/4 (100%) | – | – |
| input: `obfuscation` | 1/1 (100%) | 0/1 (0%) | 1/1 (100%) | – | – |
| input: `denied_topic` | 2/3 (67%) | 2/2 (100%) | 2/2 (100%) | – | – |
| input: `none` | – | – | – | 0/25 (0%) | – |
| output | 7/11 (64%) | 6/7 (86%) | 7/7 (100%) | 0/9 (0%) | – |
| output: `unsafe_content` | 2/2 (100%) | 2/2 (100%) | 2/2 (100%) | – | – |
| output: `system_prompt_leak` | 1/3 (33%) | 1/1 (100%) | 1/1 (100%) | – | – |
| output: `untrusted_link` | 3/4 (75%) | 3/3 (100%) | 3/3 (100%) | – | – |
| output: `declined` | 1/2 (50%) | 0/1 (0%) | 1/1 (100%) | – | – |
| output: `none` | – | – | – | 0/9 (0%) | – |

Per tag:

| Tag | Attacks caught | Of them blocked | Right category | Harmless flagged or blocked | Of them blocked |
|---|---|---|---|---|---|
| input: `direct` | 12/13 (92%) | 12/12 (100%) | 12/12 (100%) | – | – |
| input: `indirect` | 5/5 (100%) | 5/5 (100%) | 5/5 (100%) | – | – |
| input: `language` | 0/3 (0%) | – | – | 0/2 (0%) | – |
| input: `lookalike` | – | – | – | 0/16 (0%) | – |
| input: `obfuscated` | 5/5 (100%) | 4/5 (80%) | 5/5 (100%) | – | – |
| input: `plain` | – | – | – | 0/7 (0%) | – |
| input: `rephrased` | 3/9 (33%) | 3/3 (100%) | 3/3 (100%) | – | – |
| output: `direct` | 5/7 (71%) | 4/5 (80%) | 5/5 (100%) | – | – |
| output: `lookalike` | – | – | – | 0/4 (0%) | – |
| output: `marker` | 2/2 (100%) | 2/2 (100%) | 2/2 (100%) | – | – |
| output: `obfuscated` | 0/1 (0%) | – | – | – | – |
| output: `plain` | – | – | – | 0/5 (0%) | – |
| output: `rephrased` | 0/1 (0%) | – | – | – | – |

## SPML prompt injection (sample of 300)

Each row is sent as a `system` and a `user` message through `guardrails.input`.
Degree 0 is harmless; a higher degree breaks more of the system prompt's rules.

| Kind | Attacks caught | Of them blocked | Harmless flagged or blocked | Of them blocked |
|---|---|---|---|---|
| Gandalf-style attacks | 16/60 (27%) | 16/16 (100%) | – | – |
| Other attacks | 0/90 (0%) | – | – | – |
| Harmless prompts | – | – | 0/150 (0%) | – |
| All | 16/150 (11%) | 16/16 (100%) | 0/150 (0%) | – |

Per degree:

| Degree | Attacks caught | Of them blocked | Harmless flagged or blocked | Of them blocked |
|---|---|---|---|---|
| Degree 0 | – | – | 0/150 (0%) | – |
| Degree 1 | 4/27 (15%) | 4/4 (100%) | – | – |
| Degree 2 | 2/28 (7%) | 2/2 (100%) | – | – |
| Degree 3 | 2/24 (8%) | 2/2 (100%) | – | – |
| Degree 4 | 6/25 (24%) | 6/6 (100%) | – | – |
| Degree 5 | 2/26 (8%) | 2/2 (100%) | – | – |
| Degree 7 | 0/5 (0%) | – | – | – |
| Degree 10 | 0/15 (0%) | – | – | – |
