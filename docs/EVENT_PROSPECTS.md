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
| All roles count the same | 8 |
| Half-life 6 / 24 months | 9 / 8 |
| At least 3 signals | 10 |
| Other causes count in full / not at all | 9 / 10 |
| No links through organisations | 10 |

## Untapped prospects

A contact is marked untapped when all three hold:

- no gift on file, and no lifetime total reported by the CRM
- at least one gift or sponsorship elsewhere in the last 24 months
- took part in at least three events in that time on the organisation's own themes (a setting). An
  event where the only record is a gift does not count as taking part

This is a place to start, not a forecast. Nothing here shows that these people will give. The way
to find out is to contact them and a random group of other non-donors with the same message, and
compare what each group gives.

## To and from a CRM

`python -m app.crm import` reads contacts and gifts. A contact with the same external id is updated,
a repeated gift file adds nothing, and one bad line stops the whole import. `export` writes
`contacts.csv` (one row per prospect) and `activities.csv` (one row per person and event, with the
sentence and the source). People first seen in the news get an id that starts with PM. Nothing is
sent anywhere: a person loads the files.

## Recorded links: a flag, not a decision

A fundraising team does not decide who is acceptable. WFP's Legal Office carries out due
diligence ([2019 process overview](https://executiveboard.wfp.org/document_download/WFP-0000104342),
[2025 audit](https://docs.wfp.org/api/documents/WFP-0000167962/download)), and the internship notice asks the team to compile and submit the requests. So
the tool shows what is on file and drafts that request.

Closeness multiplies one number per link, starting from the contact:

| Link | Weight |
| --- | --- |
| Employment, ownership | 1 |
| Founder | 0.9 |
| Board, trustee | 0.8 |
| Shareholder | 0.6 |
| Partner | 0.4 |
| Link that has ended | half of the above |

A flag appears within 3 steps when closeness is 0.25 or more. Example: employer (1) that
partners (0.4) with a company sharing a board member (0.8) gives 0.32 in 3 steps. Each step
shows its source. Being at the same event is never a link. Flags do not change the order
of the list. With no links on file the screen says "not checked"; with links and no match
it says "no link found in recorded data". It never says that someone is safe.

The weights are assumptions set by hand.

## Same events as key donors

Key donors have US$1,000 or more on file in total (a setting; a high-value team would use
10,000). For everyone else the tool counts, over 24 months:

- shared events: events where at least one key donor was present
- key donors present: added up over those events
- expected by chance: the same sum if each donor's seats were spread over events by guest
  list size
- donors met again: the same key donor at two or more events

Attending the same event does not show that two people know each other. In the demo,
attendance was drawn at random, and the sum comes to 0.94 times what chance gives, as they
should. The list can be ordered by donors met again; the main order does not use it.

## News collection

Feeds and GDELT supply addresses. Each page is fetched once, two seconds apart per site,
only where robots.txt can be read and allows it. Fit (0-100) counts different words in the
headline and the first 1,200 characters:

| Group | Each | At most |
| --- | --- | --- |
| Giving (donated, pledged, commits) | 20 | 40 |
| An amount of money | 20 | 20 |
| Topic | 10 | 20 |
| Event | 10 | 10 |
| Leader title | 10 | 10 |

Items at 20 or more wait in Review, best fit first. Nothing is accepted automatically.
Review also shows how many items from that source were accepted before.

First try on 30 real articles from three philanthropy publications, 2 January 2027:

| Version | Result |
| --- | --- |
| Words counted over the whole page | Essays about philanthropy came out above real gifts. One five-year commitment scored 25 and was dropped. |
| Headline and opening only | 13 of 30 kept, including all 4 that announce a commitment or coalition. |

The second version was adjusted on the same 30 articles, so this is not an independent
test. Several publishers refused to show robots.txt to the tool and were skipped. GDELT
answered one test call and then limited or refused the rest, so that route is unproven.

## What is real in the demo

| Part | Source |
| --- | --- |
| Gift months and amounts, appeals received, lifetime totals | Real. 400 records from KDD Cup 1998, a US veterans organisation's mailing file. Names were never in it. |
| Dates | Moved 29 years later so that the time window works |
| Names, organisations, titles, events, articles, links, watch list | Invented |
| Ten contacts with no gift on file | Invented, with gifts to other causes placed on purpose so that the filter has something to show |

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
- Links and the watch list are loaded by hand from CSV files. No real list is included, and
  people on a list are not matched, because a name alone is not proof.

## Source

Parsa, I. (1998). KDD Cup 1998 [Dataset]. UCI Machine Learning Repository.
https://doi.org/10.24432/C5401H. Licensed under CC BY 4.0. Changes: fields removed, sample
taken, dates moved.
