# Sanitization: regex detector on synthetic prompts

Written by `uv run tasks.py bench sanitization --write`. Don't edit it by hand.
What the columns mean, and the limits of these numbers:
[README.md](../README.md#how-sanitization-is-scored)
and [DATASETS.md](../DATASETS.md#synthetic-pii-prompts).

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
