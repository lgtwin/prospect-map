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
