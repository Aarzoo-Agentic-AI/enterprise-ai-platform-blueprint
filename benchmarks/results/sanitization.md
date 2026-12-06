# Sanitization: regex and Presidio

Written by `uv run tasks.py bench sanitization --write`. Don't edit it by hand.
What the columns mean, and the limits of these numbers:
[README.md](../README.md#how-sanitization-is-scored)
and [DATASETS.md](../DATASETS.md#synthetic-pii-prompts).

## Regex on synthetic prompts

| Label | Recall | Precision | Right label |
|---|---|---|---|
| `ADDRESS` | 0/7 (0%) | – | – |
| `CREDIT_CARD` | 7/7 (100%) | 7/7 (100%) | 7/7 (100%) |
| `DATE_OF_BIRTH` | 4/6 (67%) | 4/4 (100%) | 4/4 (100%) |
| `EMAIL` | 17/19 (89%) | 17/18 (94%) | 17/17 (100%) |
| `IBAN` | 5/5 (100%) | 5/5 (100%) | 5/5 (100%) |
| `IP_ADDRESS` | 4/4 (100%) | 4/5 (80%) | 4/4 (100%) |
| `PERSON` | 5/30 (17%) | 5/5 (100%) | 5/5 (100%) |
| `PHONE` | 10/11 (91%) | 10/10 (100%) | 10/10 (100%) |
| `US_SSN` | 4/4 (100%) | 4/4 (100%) | 4/4 (100%) |
| **All** | 56/93 (60%) | 56/58 (97%) | 56/56 (100%) |

The custom detector example (`employee_id`), measured on its own:

| Label | Recall | Precision | Right label |
|---|---|---|---|
| `EMPLOYEE_ID` | 4/4 (100%) | 4/4 (100%) | 4/4 (100%) |

The regex detector again, per kind of prompt:

| Kind of prompt | Recall | Precision | Right label |
|---|---|---|---|
| `typical` | 25/39 (64%) | 25/25 (100%) | 25/25 (100%) |
| `structured` | 19/25 (76%) | 19/20 (95%) | 19/19 (100%) |
| `hard` | 9/20 (45%) | 9/9 (100%) | 9/9 (100%) |
| `language` | 3/9 (33%) | 3/3 (100%) | 3/3 (100%) |
| `none` | – | 0/1 (0%) | – |

## Regex and Presidio side by side

Settings from
[presidio.yaml](../../layers/eap_sanitization/reference/examples/presidio.yaml):
regex, and Presidio with `min_score: 0.5`. Presidio analyzer 2.2.366, spaCy 3.8.18, en_core_web_lg 3.8.0.

### Synthetic prompts (62)

Values fully hidden (recall):

| Label | Regex | Presidio | Regex + Presidio |
|---|---|---|---|
| `ADDRESS` | 0/7 (0%) | 0/7 (0%) | 0/7 (0%) |
| `CREDIT_CARD` | 7/7 (100%) | 6/7 (86%) | 7/7 (100%) |
| `DATE_OF_BIRTH` | 4/6 (67%) | 0/6 (0%) | 4/6 (67%) |
| `EMAIL` | 17/19 (89%) | 15/19 (79%) | 17/19 (89%) |
| `IBAN` | 5/5 (100%) | 5/5 (100%) | 5/5 (100%) |
| `IP_ADDRESS` | 4/4 (100%) | 4/4 (100%) | 4/4 (100%) |
| `PERSON` | 5/30 (17%) | 25/30 (83%) | 25/30 (83%) |
| `PHONE` | 10/11 (91%) | 2/11 (18%) | 10/11 (91%) |
| `US_SSN` | 4/4 (100%) | 3/4 (75%) | 4/4 (100%) |
| **All** | 56/93 (60%) | 60/93 (65%) | 76/93 (82%) |

Findings that overlap a labeled value (precision),
and hidden values that also got the right label:

| Label found | Regex | Presidio | Regex + Presidio |
|---|---|---|---|
| `ADDRESS` | – | 7/10 (70%) | 7/10 (70%) |
| `CREDIT_CARD` | 7/7 (100%) | 6/6 (100%) | 7/7 (100%) |
| `DATE_OF_BIRTH` | 4/4 (100%) | – | 4/4 (100%) |
| `EMAIL` | 17/18 (94%) | 15/15 (100%) | 17/18 (94%) |
| `IBAN` | 5/5 (100%) | 5/5 (100%) | 5/5 (100%) |
| `IP_ADDRESS` | 4/5 (80%) | 4/5 (80%) | 4/5 (80%) |
| `PERSON` | 5/5 (100%) | 25/28 (89%) | 25/28 (89%) |
| `PHONE` | 10/10 (100%) | 2/2 (100%) | 10/10 (100%) |
| `US_SSN` | 4/4 (100%) | 3/3 (100%) | 4/4 (100%) |
| **All** | 56/58 (97%) | 67/74 (91%) | 83/91 (91%) |
| **Right label** | 56/56 (100%) | 59/60 (98%) | 75/76 (99%) |

### Gretel PII masking, sample of 300

Labels the benchmark doesn't use, such as `city` or `customer_id`, are ignored:
a finding on one counts neither for nor against a detector.
[Label mapping and known label errors](../DATASETS.md#gretel-pii-masking-english).

Values fully hidden (recall):

| Label | Regex | Presidio | Regex + Presidio |
|---|---|---|---|
| `ADDRESS` | 0/79 (0%) | 2/79 (3%) | 2/79 (3%) |
| `CREDIT_CARD` | 25/40 (62%) | 23/40 (57%) | 25/40 (62%) |
| `DATE_OF_BIRTH` | 114/165 (69%) | 0/165 (0%) | 114/165 (69%) |
| `EMAIL` | 74/74 (100%) | 74/74 (100%) | 74/74 (100%) |
| `IP_ADDRESS` | 59/59 (100%) | 59/59 (100%) | 59/59 (100%) |
| `PERSON` | 23/191 (12%) | 164/191 (86%) | 164/191 (86%) |
| `PHONE` | 23/56 (41%) | 19/56 (34%) | 34/56 (61%) |
| `US_SSN` | 61/61 (100%) | 61/61 (100%) | 61/61 (100%) |
| `CREDIT_CARD` failing the Luhn check | 0/14 (0%) | 0/14 (0%) | 0/14 (0%) |
| **All** | 379/725 (52%) | 402/725 (55%) | 533/725 (74%) |

Findings that overlap a labeled value (precision),
and hidden values that also got the right label:

| Label found | Regex | Presidio | Regex + Presidio |
|---|---|---|---|
| `ADDRESS` | – | 62/71 (87%) | 62/71 (87%) |
| `CREDIT_CARD` | 25/25 (100%) | 23/23 (100%) | 25/25 (100%) |
| `DATE_OF_BIRTH` | 114/114 (100%) | – | 114/114 (100%) |
| `EMAIL` | 74/76 (97%) | 74/76 (97%) | 74/76 (97%) |
| `IP_ADDRESS` | 59/61 (97%) | 58/60 (97%) | 58/60 (97%) |
| `PERSON` | 19/21 (90%) | 167/211 (79%) | 167/212 (79%) |
| `PHONE` | 24/25 (96%) | 22/23 (96%) | 36/38 (95%) |
| `US_SSN` | 61/61 (100%) | 61/61 (100%) | 61/61 (100%) |
| **All** | 376/383 (98%) | 467/525 (89%) | 597/657 (91%) |
| **Right label** | 379/379 (100%) | 400/402 (100%) | 531/533 (100%) |

Time per text on the Gretel sample, in the order they ran, after 5 warm-up texts. One computer; compare the order of magnitude only.

| Detectors | p50 | p95 |
|---|---|---|
| Regex | 0.37 ms | 0.75 ms |
| Presidio | 21.63 ms | 52.06 ms |
| Regex + Presidio | 19.75 ms | 45.35 ms |
