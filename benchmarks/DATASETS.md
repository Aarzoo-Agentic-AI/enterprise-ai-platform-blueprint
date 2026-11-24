# Datasets

Every dataset used in [the benchmarks](README.md): where it comes from, its license, why it contains no real personal data, and its limits. The data rule is in [SECURITY.md](../SECURITY.md#data-rule).

| Dataset | Used for | License | Stored in this repo | Status |
|---|---|---|---|---|
| [Synthetic PII prompts](#synthetic-pii-prompts) | Sanitization | Same as the repo | Yes | Ready |
| [Gretel PII masking (English)](#gretel-pii-masking-english) | Sanitization | Apache-2.0 | No, downloaded when needed | Chosen and checked; benchmark not run yet |

## Synthetic PII prompts

62 prompts written for this repo, with 97 marked values: [data/pii_synthetic.jsonl](data/pii_synthetic.jsonl).

```json
{"id": "typical-01", "kind": "typical", "text": "I'm [[PERSON|Maya Fenwick]], [[EMAIL|maya.fenwick@example.com]]. ..."}
```

[pii_dataset.py](pii_dataset.py) removes the marks and returns the plain text with exact positions.

| Kind | Prompts | What it tests |
|---|---|---|
| `typical` | 22 | Support, HR, finance, and health requests |
| `structured` | 8 | JSON, CSV, logs, SQL, email headers, forms |
| `hard` | 14 | Spelled-out values, hidden characters, emoji, all capitals, missing separators |
| `language` | 4 | Spanish, German, French, Portuguese |
| `none` | 14 | No personal data, but similar-looking text. Any finding is a false positive |

| Label | Values | Label | Values |
|---|---|---|---|
| `PERSON` | 30 | `DATE_OF_BIRTH` | 6 |
| `EMAIL` | 19 | `IBAN` | 5 |
| `PHONE` | 11 | `IP_ADDRESS` | 4 |
| `ADDRESS` | 7 | `US_SSN` | 4 |
| `CREDIT_CARD` | 7 | `EMPLOYEE_ID` | 4 |

**Marking rules:** titles such as "Mr." are not part of a name. An address is one value. Organizations, and dates that aren't a date of birth, are not marked. `EMPLOYEE_ID` counts only when the custom detector is on.

**Why it contains no real personal data.** Every value was made up or comes from a range kept for examples. Tests in [tests/](tests/) check the marked values, and the email addresses outside the marks:

| Value | Source |
|---|---|
| Email domains | Reserved names ([RFC 2606](https://www.rfc-editor.org/rfc/rfc2606)) |
| IP addresses | Documentation ranges ([RFC 5737](https://www.rfc-editor.org/rfc/rfc5737), [RFC 3849](https://www.rfc-editor.org/rfc/rfc3849)) |
| US phone numbers | 555-0100 to 555-0199, kept for entertainment and advertising ([NANPA](https://www.nanpa.com/numbering/555-line-numbers)) |
| Card numbers | Published test numbers ([Stripe](https://docs.stripe.com/testing), [PayPal](https://developer.paypal.com/api/rest/sandbox/card-testing/)) |
| IBANs | Published samples ([iban.com](https://www.iban.com/structure), [Wikipedia](https://en.wikipedia.org/wiki/International_Bank_Account_Number)) |
| US Social Security numbers | Start with 9, which is not assigned, and use fourth and fifth digits below 50 to stay clear of taxpayer numbers (ITINs). From general knowledge; not confirmed on the official pages |
| Names, addresses, dates | Made up. A match with a real person is a coincidence |

**Limits**
- **Self-graded.** The same author writes the data and the detector. The data was written before the detector, and the published numbers are from the first run, with no tuning afterwards. The author knew the prompts while writing the patterns. Later changes will be listed here.
- **Small.** With 4 values for a label, one miss moves recall by 25 points. Report counts with every percentage.
- **Easy in places.** Test cards, sample IBANs, and `555-01xx` numbers are more uniform than real ones. Phone numbers are North American only.
- **Strict detectors may skip the Social Security numbers,** because numbers starting with 9 are invalid. That shows as a miss here, so report it separately.
- **`help@support.example` in `structured-05` isn't marked,** because it belongs to a team and not a person. Regex can't tell, so it counts as a false positive.
- **`10.4.2.1` in `none-03` is a version number** that is also a valid IP address. A rule can't tell them apart.

## Gretel PII masking (English)

[gretelai/gretel-pii-masking-en-v1](https://huggingface.co/datasets/gretelai/gretel-pii-masking-en-v1) on Hugging Face: short business documents with labeled values. Planned for comparing regex with Presidio on data this repo's author didn't write.

| | |
|---|---|
| **License** | Apache-2.0, as stated on the dataset page (checked 2026-11-23) |
| **Version** | Commit `e06eb1499ca8d54470f085021cd8e54f9efac7fd` |
| **File** | `data/test-00000-of-00001.parquet`, 5,000 rows, SHA-256 `c89a6bffa838edb0f2fc6686bf35da4930944519ac97308b0b6e32298594b5b1` |
| **Sample** | The 300 rows with the lowest SHA-256 of their `uid`, so nobody picks rows by hand. SHA-256 of the 300 `uid` values in that order, joined by line breaks: `802448c7c9c20c08c678d0f05a4590d80115d7a4da8b6203e436535dba84facf` |
| **Citation** | Gretel AI, "GLiNER Models for PII Detection through Fine-Tuning on Gretel-Generated Synthetic Documents", 2024 |

**How it was generated.** The publisher says it is "entirely synthetically generated" with Gretel Navigator, using the model mistral-nemo-2407.

**Why it contains no real personal data.** The publisher's statement above, plus a check of all 5,000 rows of the test file by script and 14 of the 300 sampled rows by eye:
- All 1,049 labeled email addresses use `example.com`, `example.net`, or `example.org`.
- 13 other email-like strings aren't labeled as email. They use generic or made-up domains such as `ourcompany.com`, some of which may exist. None is in the sample.
- Names, addresses, and companies look randomly generated ("Abigailfurt", "Suite 378, Yolanda Mountain").

**What can't be ruled out:** a random phone number, IP address, or Social Security number can match a real one by chance. For that reason the rows **aren't stored in this repo**. It also avoids secret-scanner alarms, because some rows contain made-up API keys.

**Limits**
- **Label errors.** "John Doe" isn't labeled in 61 rows, a car's manufacturing date is labeled as a date of birth, and a product code as a Social Security number. These lower precision and recall for every detector, so compare detectors; don't read the numbers as absolute.
- **`ssn` mixes countries:** 1,014 of 1,661 have the US format; the rest look like UK and Canadian numbers.
- **225 of 663 card numbers fail the Luhn check,** so a detector with a checksum misses them on purpose.
- **No positions.** Labels hold the text only. In the test file each labeled text appears exactly once in its row, so positions can be found by searching.
- **Documents, not chat prompts.** English only.
- **Familiar data.** Some models were trained on this dataset, such as Gretel's own GLiNER models. Don't use it to compare those.

**Label mapping for the benchmark**

| Label here | Dataset labels |
|---|---|
| `PERSON` | `name`, `first_name`, `last_name` |
| `EMAIL` | `email` |
| `PHONE` | `phone_number` |
| `ADDRESS` | `address`, `street_address` |
| `CREDIT_CARD` | `credit_card_number`; report those that fail Luhn separately |
| `US_SSN` | `ssn` in the form `123-45-6789` |
| `IP_ADDRESS` | `ipv4`, `ipv6` |
| `DATE_OF_BIRTH` | `date_of_birth` |
| Ignored | Everything else. A finding on an ignored value counts neither for nor against |

## Datasets considered and not used

Checked 2026-11-23.

| Dataset | Why not |
|---|---|
| [nvidia/Nemotron-PII](https://huggingface.co/datasets/nvidia/Nemotron-PII) (CC BY 4.0) | Described as synthetic, and has exact positions. But in 300 sampled rows most email addresses use real providers such as gmail.com, so they may belong to someone. It also contains sensitive traits such as religion and political views. The test file is 151 MB |
| [ai4privacy/open-pii-masking-500k](https://huggingface.co/datasets/ai4privacy/open-pii-masking-500k-ai4privacy) | Terms conflict: labeled CC BY 4.0, but the page adds the Llama license and other restrictions |
| [ai4privacy/pii-masking-300k](https://huggingface.co/datasets/ai4privacy/pii-masking-300k) | Custom license; commercial users must ask |
| [ai4privacy/pii-masking-200k](https://huggingface.co/datasets/ai4privacy/pii-masking-200k) | No license stated |

This is not legal advice. Check a dataset's terms yourself before using it.
