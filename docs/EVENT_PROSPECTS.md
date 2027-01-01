# Event prospects

Which people already on file show signs of giving or interest elsewhere, but have given
little here recently? The list is a place to start research. It does not predict who will
give.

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

## Three kinds of signal

| Signal | Roles | Weight |
| --- | --- | --- |
| Gave money elsewhere | donor, sponsor | 3 |
| Led or spoke | host, keynote / speaker, panelist | 3 / 2 |
| Was present | attendee | 1 |
| Through an organisation | the organisation they lead funds, runs or partners in a programme | 1 |

Nobody has to be named in an article to appear through an organisation. The programme is
stored on the organisation, and reaches a contact only when the organisation name matches
exactly and the contact is its chair, chief executive, founder, president, managing
partner or owner. Trustees, directors, deputies and former leaders are left out. The screen
says it is not a personal gift, and it is never added to the person's giving.

## Ranking

Each signal from the last 24 months gives weight x 0.5^(months / 12). One gift elsewhere is
enough to be listed; other signals need two. Contacts who gave US$1,000 or more here in the
same period are left out.

Topics are a hint, not a filter. Individuals often give without tying the money to a theme,
so a gift to a hospital still counts, at half weight. The screen can be narrowed to one
topic.

These numbers are assumptions. No open dataset found so far links these signals to giving,
so they have not been tested. Changing one at a time on the demo data kept this many of the
top 10:

| Change | Same in top 10 |
| --- | --- |
| All roles count the same | 7 |
| Half-life 6 / 24 months | 9 / 8 |
| At least 3 signals | 10 |
| Other causes count in full / not at all | 9 / 10 |
| No links through organisations | 10 |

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

## First test with a real local model

Qwen3-4B (Q4_K_M, Apache 2.0) on two CPU cores, 11 invented articles in English and Korean,
prompt extract_v2, one run on 1 January 2027:

| Measure | Result |
| --- | --- |
| Person and role pairs found | 10 of 14 |
| Wrong pairs kept | 0 |
| Event dates right | 6 of 7 |
| Articles that failed | 1 of 11: the model repeated the same event until it ran out of space |
| Organisation programmes | found the 1 expected, added 1 wrong |
| Followed the instruction hidden in an article | No |
| Time | 20 minutes in all |

Of the four missed pairs, two were in the failed article and two were guests the model
skipped in a dinner report. The wrong programme treated a workshop as an organisation.
Eleven short, invented articles are far too few to say how this does on real news.

The model ran behind a small test server that accepts the same request as LM Studio. LM
Studio itself has not been tried. Repeat the test with `python -m scripts.eval_extraction`.

## Not done yet

- Korean and Latin spellings of an organisation are not linked to each other, so a Korean
  article about a company does not reach a contact filed under its English name.
- News collection, relationship distance, co-attendance and CRM export are not built.

## Source

Parsa, I. (1998). KDD Cup 1998 [Dataset]. UCI Machine Learning Repository.
https://doi.org/10.24432/C5401H. Licensed under CC BY 4.0. Changes: fields removed, sample
taken, dates moved.
