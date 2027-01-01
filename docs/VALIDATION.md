# Validation: does the ranking find the right funders?

All figures are produced by `python -m pipeline.backtest school-meals` and stored in
`data/out/backtest_school-meals.json`. Pool: 972 private foundations with at least one
confirmed grant to a peer organisation.

## The first hypothesis did not hold

The first ranking was a weighted score: 0.5 recent giving, 0.3 topic relevance,
0.2 overlap across peers.

**Test 1, hide the recent years.** Rank with grants up to tax year 2023, then check who
made a confirmed grant to a school-meals peer in 2024-2025.

| | Top 20 | Random pick |
| --- | --- | --- |
| All funders | 50% | 9% |
| Funders with no school-meals grant before 2024 | 5% (one funder) | 0.6% |

The first row looks strong, but almost every hit is a funder that was already giving.
It shows that donors renew, which is not prospecting. The second row has too few
events to support any claim.

**Test 2, hide one organisation.** Remove every grant to one organisation, rank funders
on the other peers, and check whether the top 20 fund the hidden one. This is the
question a fundraising team asks: who funds organisations like us, but not us yet?
Repeated for all nine organisations (180 places in total).

| Ranking | Hits in 180 places |
| --- | --- |
| Random pick (expected) | 10.5 |
| Weighted score (first hypothesis) | 7 |
| Recent giving only | 24 |
| Number of peers funded | 90 |

The weighted score did no better than chance. Its top places went to foundations that
give a lot to a single organisation, and those rarely fund a second one.

## What the data supports

With World Food Program USA hidden, the share of foundations that fund it rises with
the number of peers they fund:

| Peers funded | Foundations | Also fund World Food Program USA |
| --- | --- | --- |
| 1 | 848 | 2.7% |
| 2 | 74 | 12.2% |
| 3 | 18 | 38.9% |
| 4 or more | 32 | 65.6% |

Of the top 20 foundations by number of peers funded, 14 fund World Food Program USA
(pool average: 6.2%).

## The ranking in use

Number of peers funded first, recent giving second. Topic relevance and the giving
pattern are shown as evidence beside each funder and do not change the order.

## Limits

- Test 2 looks at all years at once. It shows that funders of similar organisations
  overlap; it does not prove who will give next year.
- The ranking was changed after seeing these results, so it will look good on the same
  data. The test for it is a topic or a set of organisations it has not seen.
- Many top-ranked funders are corporate foundations that match employee gifts. They
  are likely to give, in small amounts. The `pattern` field marks them `broad_small`.
- Some high-ranked funders have stopped giving. Check `last_tax_year` and recent
  giving before treating a funder as active.
- Tax year 2025 is incomplete in the 2026.09.0 dataset.
- US filings only.

## Follow-up: the whole dataset, and a published donor list

Produced by `python -m pipeline.broad` (`data/out/broad_report.json`). It uses every
confirmed grant by a private foundation in the dataset: 3,821,805 grants, 82,185
foundations, 397,561 recipients.

### Can the data choose better peers than a person?

For each of the nine organisations, peers were chosen by the data (the recipients whose
funders most often also fund the target) using grants up to tax year 2021. Foundations
not yet funding the target were ranked, and the outcome was a first confirmed grant to
the target in 2022 or later. Hits in the top 20, summed over the nine targets (180
places):

| Ranking | All foundations (575 new funders) | Foundations funding 2-50 recipients (363) | Same, first gifts of $25,000 or more (90) |
| --- | --- | --- | --- |
| Random pick (expected) | 0.2 | 0.2 | 0.02 |
| Recent giving only | 10 | 5 | 5 |
| Number of recipients funded | 46 | 0 | 0 |
| Hand-picked peers funded | 30 | 6 | 4 |
| Data-chosen peers funded (20) | 46 | 4 | 2 |
| Data-chosen peers funded (50) | 53 | 2 | 0 |

What this shows:

- Across all foundations, simply counting how many organisations a foundation funds
  does almost as well as any peer ranking. The overlap signal is largely a signal of
  breadth. The broadest funders are mostly employee-matching programmes, and the
  "peers" the data picks for them are unrelated charities that such programmes fund.
- With those broad funders set aside, every ranking still beats a random pick by a wide
  margin, but the hit rate is low: a few correct names per 180 places.
- Data-chosen peers did not beat the hand-picked peers once broad funders were removed.
  The hand-picked list stays.
- For World Food Program USA alone there were 10 new narrower funders after 2021, too
  few to rank methods on that target by itself.

The honest reading: public grant records narrow roughly 60,000 foundations to a short
list that is far richer than chance, and that list still needs a person to research it.

### How much of the real donor list do the filings see?

World Food Program USA's 2023 annual report names 53 corporate and foundation
supporters. Five of them appear in the filings as funders of World Food Program USA.
Most of the others are companies that give directly, which never appears in a
foundation's tax return, and some foundation grants are not matched to a recipient.

Two consequences:

- "No WFP USA grant on file" does not mean "not a donor". S&P Global is named in the
  annual report while its foundation shows no grant to World Food Program USA in the
  filings.
- Corporate giving needs another source, such as annual-report donor lists.
