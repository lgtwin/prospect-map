# Event prospects

Which people already on file keep turning up at events about our topics, but have given
little recently? The list is a place to start research. It does not predict who will give.

## Steps

1. Intake: a link, pasted text, or a PDF, text or HTML file. Duplicates are stored once.
2. Review: a person accepts, rejects (with a reason) or postpones each item. Only accepted
   items go further.
3. Extraction: a model on the same machine returns events and people as JSON. Code then
   drops anyone whose quoted sentence is not in the article or does not contain the name,
   and events marked as political.
4. Matching: same name and same organisation link automatically. Everything else waits for
   a person: two contacts with one name, no organisation stated, different spelling, a
   changed job, Korean and Latin spellings.
5. Ranking: fixed arithmetic, no model.

## Ranking

Each on-topic event in the last 24 months gives role weight x 0.5^(months / 12). Host and
sponsor count 3, speaker and panelist 2, attendee 1. Contacts need two events. Those who
gave US$1,000 or more in the same period are left out of the prospect list.

These numbers are assumptions. No open dataset found so far links event attendance to
giving, so they have not been tested. Changing them one at a time on the demo data kept 7
of the top 10 when all roles counted the same, 9 with a half-life of 6 or 24 months, and
10 when three events were required.

## What is real in the demo

| Part | Source |
| --- | --- |
| Gift months and amounts, appeals received, lifetime totals | Real. 400 records from KDD Cup 1998, a US veterans organisation's mailing file. Names were never in it. |
| Dates | Moved 29 years later so that the time window works |
| Names, organisations, titles, events, articles | Invented |

Age, income, postcode, neighbourhood and religion-related fields in the source were not
read. Attendance was drawn without looking at giving, so the demo cannot show that the two
are related. It is a file of small mail donors: the largest lifetime total in the sample is
US$9,485, below the level a high-value team works at. 120 of the 400 carry the source's
major-donor code, far more than in the full file (294 of 95,412).

## What the real records showed

| Problem in the full file (95,412 records) | Records |
| --- | --- |
| Lifetime gift count is higher than the gifts listed | 75,777 (79%) |
| Several gifts in one month | 5,578 |
| Listed gifts add up to more than the lifetime total | 16 |
| First gift date missing | 2 |

The first one matters most. The file lists only gifts tied to recent mailings, so adding
up listed gifts understates what most people gave. The tool therefore keeps the reported
total separate from the listed gifts, shows both, flags the gap, and says "no gift on
file" rather than "never gave".

## Not done yet

- Extraction has been tested with prepared answers only. `scripts/eval_extraction.py`
  scores a real local model; no result is recorded here yet.
- 9 demo articles in English and Korean are too few to say how it does on real news.
- News collection, relationship distance, co-attendance and CRM export are not built.

## Source

Parsa, I. (1998). KDD Cup 1998 [Dataset]. UCI Machine Learning Repository.
https://doi.org/10.24432/C5401H. Licensed under CC BY 4.0. Changes: fields removed, sample
taken, dates moved.
