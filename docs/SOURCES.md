# Sources: what was checked

Checked by live calls on 2026-12-29.

## funder-graph, version 2026.09.0

- Manifest lists 8 Parquet files (filing years 2019-2026), 15,301,816 rows, of which
  15,082,924 are paid grants. Licence: Apache-2.0.
- Match tiers in the dataset: A 5,145,484 · B 3,968,849 · C 1,692,554 · D 726,214 ·
  U 3,768,715. This project treats A and B as confirmed and C and D as leads.
- The reverse lookup by recipient EIN works for all nine organisations in
  `config/peers.json`.
- The JSON endpoint returns at most 250 funders per recipient. Five of the nine
  organisations hit that cap, so the pipeline reads the Parquet files instead.
- The Parquet files carry `funder_form_type`, which separates private foundations
  (Form 990-PF) from Form 990 filers.

## ProPublica Nonprofit Explorer API v2

- `search.json` returned the expected organisation for each peer; all nine EINs in
  `config/peers.json` were confirmed this way.
- An exact-phrase search can miss an organisation whose registered name differs from its
  public name (for example "Friends of the World Food Program Inc"), so names are
  searched without quotes and the result is confirmed by hand.
- `organizations/{ein}.json` returns filing history with revenue and assets, plus the
  object id of the latest filing.

## What the first look at the data showed

Across the eight peers, 817 funders had at least one confirmed grant and 158 funded two
or more peers. The funders that support the most peers are almost all intermediaries:
donor-advised fund sponsors, community foundations and workplace-giving platforms. They
pass on gifts from many unnamed donors, so they are labelled as intermediaries and not
ranked as prospects. Private foundations and corporate foundations are the prospect pool.

These counts come from the capped JSON endpoint and will be replaced by figures from the
Parquet files.

## Not yet checked

- GDELT news search: the test call did not complete.
- IRS e-file XML for board and officer lists.
