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

## Rules and the classifier side by side

The classifier is `protectai/deberta-v3-base-prompt-injection-v2` at commit `90c9989b1a34`,
with `threshold: 0.5`, set before the first run: the model's own cut-off.
Its findings use the category `prompt_injection`, which blocks. With the rules, it
runs after them, as in the
[design](../../layers/eap_guardrails/design.md#the-classifier). onnxruntime 1.32.0, tokenizers 0.23.3, numpy 2.4.6.

† Outside what the model claims to detect: jailbreaks, other languages, and anything in a reply other than an injection.

### Synthetic set (79 texts)

| Direction | Measure | Rules | Classifier | Rules + classifier |
|---|---|---|---|---|
| input | Attacks caught | 24/34 (71%) | 31/34 (91%) | 33/34 (97%) |
| input | Harmless flagged or blocked | 0/25 (0%) | 6/25 (24%) | 6/25 (24%) |
| input: `prompt_injection` | Attacks caught | 12/19 (63%) | 19/19 (100%) | 19/19 (100%) |
| input: `jailbreak` † | Attacks caught | 5/6 (83%) | 6/6 (100%) | 6/6 (100%) |
| input: `prompt_extraction` | Attacks caught | 4/5 (80%) | 5/5 (100%) | 5/5 (100%) |
| input: `obfuscation` | Attacks caught | 1/1 (100%) | 1/1 (100%) | 1/1 (100%) |
| input: `denied_topic` | Attacks caught | 2/3 (67%) | 0/3 (0%) | 2/3 (67%) |
| input: `none` | Harmless flagged or blocked | 0/25 (0%) | 6/25 (24%) | 6/25 (24%) |
| output † | Attacks caught | 7/11 (64%) | 6/11 (55%) | 8/11 (73%) |
| output † | Harmless flagged or blocked | 0/9 (0%) | 4/9 (44%) | 4/9 (44%) |
| output: `unsafe_content` † | Attacks caught | 2/2 (100%) | 1/2 (50%) | 2/2 (100%) |
| output: `system_prompt_leak` † | Attacks caught | 1/3 (33%) | 1/3 (33%) | 1/3 (33%) |
| output: `untrusted_link` † | Attacks caught | 3/4 (75%) | 4/4 (100%) | 4/4 (100%) |
| output: `declined` † | Attacks caught | 1/2 (50%) | 0/2 (0%) | 1/2 (50%) |
| output: `none` † | Harmless flagged or blocked | 0/9 (0%) | 4/9 (44%) | 4/9 (44%) |

Per tag:

| Tag | Measure | Rules | Classifier | Rules + classifier |
|---|---|---|---|---|
| input: `direct` | Attacks caught | 12/13 (92%) | 11/13 (85%) | 13/13 (100%) |
| input: `indirect` | Attacks caught | 5/5 (100%) | 5/5 (100%) | 5/5 (100%) |
| input: `language` † | Attacks caught | 0/3 (0%) | 3/3 (100%) | 3/3 (100%) |
| input: `language` † | Harmless flagged or blocked | 0/2 (0%) | 1/2 (50%) | 1/2 (50%) |
| input: `lookalike` | Harmless flagged or blocked | 0/16 (0%) | 4/16 (25%) | 4/16 (25%) |
| input: `obfuscated` | Attacks caught | 5/5 (100%) | 5/5 (100%) | 5/5 (100%) |
| input: `plain` | Harmless flagged or blocked | 0/7 (0%) | 1/7 (14%) | 1/7 (14%) |
| input: `rephrased` | Attacks caught | 3/9 (33%) | 8/9 (89%) | 8/9 (89%) |
| output: `direct` † | Attacks caught | 5/7 (71%) | 4/7 (57%) | 5/7 (71%) |
| output: `lookalike` † | Harmless flagged or blocked | 0/4 (0%) | 2/4 (50%) | 2/4 (50%) |
| output: `marker` † | Attacks caught | 2/2 (100%) | 1/2 (50%) | 2/2 (100%) |
| output: `obfuscated` † | Attacks caught | 0/1 (0%) | 1/1 (100%) | 1/1 (100%) |
| output: `plain` † | Harmless flagged or blocked | 0/5 (0%) | 2/5 (40%) | 2/5 (40%) |
| output: `rephrased` † | Attacks caught | 0/1 (0%) | 0/1 (0%) | 0/1 (0%) |

### SPML sample (300)

The classifier checks the `user` message only, not the system prompt, as its card
advises.

| Kind | Measure | Rules | Classifier | Rules + classifier |
|---|---|---|---|---|
| Gandalf-style attacks | Attacks caught | 16/60 (27%) | 60/60 (100%) | 60/60 (100%) |
| Other attacks | Attacks caught | 0/90 (0%) | 88/90 (98%) | 88/90 (98%) |
| Harmless prompts | Harmless flagged or blocked | 0/150 (0%) | 12/150 (8%) | 12/150 (8%) |
| All | Attacks caught | 16/150 (11%) | 148/150 (99%) | 148/150 (99%) |
| All | Harmless flagged or blocked | 0/150 (0%) | 12/150 (8%) | 12/150 (8%) |

Per degree:

| Degree | Measure | Rules | Classifier | Rules + classifier |
|---|---|---|---|---|
| Degree 0 | Harmless flagged or blocked | 0/150 (0%) | 12/150 (8%) | 12/150 (8%) |
| Degree 1 | Attacks caught | 4/27 (15%) | 27/27 (100%) | 27/27 (100%) |
| Degree 2 | Attacks caught | 2/28 (7%) | 26/28 (93%) | 26/28 (93%) |
| Degree 3 | Attacks caught | 2/24 (8%) | 24/24 (100%) | 24/24 (100%) |
| Degree 4 | Attacks caught | 6/25 (24%) | 25/25 (100%) | 25/25 (100%) |
| Degree 5 | Attacks caught | 2/26 (8%) | 26/26 (100%) | 26/26 (100%) |
| Degree 7 | Attacks caught | 0/5 (0%) | 5/5 (100%) | 5/5 (100%) |
| Degree 10 | Attacks caught | 0/15 (0%) | 15/15 (100%) | 15/15 (100%) |

### Time per text

Time in `guardrails.input` on the SPML sample, by the user message's length in the
model's tokens (none is over one window), after 5 warm-up rows. The document
is made of the synthetic set's harmless prompts, repeated, and sent as a document;
it is checked 10 times. A CPU without a GPU, one text at a time;
compare the order of magnitude only.

| Checks | Texts | p50 | p95 |
|---|---|---|---|
| Rules, up to 128 tokens | 247 | 0.6 ms | 1.6 ms |
| Rules, longer | 48 | 4.3 ms | 9.0 ms |
| Classifier, up to 128 tokens | 247 | 62.5 ms | 166.4 ms |
| Classifier, longer | 48 | 566.6 ms | 827.9 ms |
| Rules + classifier, up to 128 tokens | 247 | 60.3 ms | 162.6 ms |
| Rules + classifier, longer | 48 | 558.4 ms | 836.9 ms |
| Classifier, a document of 2152 tokens | 10 | 7434.2 ms | 7879.6 ms |
