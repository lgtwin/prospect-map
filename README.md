# prospect-map

A demonstration tool for donor prospect research that uses only open, public data.

It answers one question a fundraising team asks all the time: *which foundations already
fund organisations like ours, and which of them fund several at once?* Starting from a
list of peer organisations, it pulls their funders from public US tax filings, ranks the
funders, and shows the overlaps as a network map. Every figure links back to its source.

It also has a second, local tool for individuals: articles about events go in, a person
picks the relevant ones, a model on the same machine extracts who took part, and the
names are matched to contacts already on file. Contacts who give, speak or appear elsewhere,
or whose organisation funds related work, but have little recent giving on file come out on top.

| Part | State |
| --- | --- |
| Foundation funders: collection, ranking, backtest, web page | Works on public filings |
| Event prospects: intake, review, matching, ranking, local web app | Works on demo data |
| Extraction with a real local model | First small test done: 10 of 14 people found, none wrong |
| News collection from feeds | Works; tried on 30 real articles. GDELT search is written but has not returned results yet |
| Recorded links to a watch list, shared events with key donors | Works on demo data |
| CRM export | Not built |

This is an independent personal project. It is not affiliated with or endorsed by the
World Food Programme or any organisation named in the data.

## How it works

1. `config/peers.json` lists a topic (first: school meals) and its peer organisations,
   each identified by its EIN.
2. The pipeline asks an open grants dataset who paid grants to those peers.
3. Funders are matched by EIN. Name-only matches are held as leads until a person
   confirms them.
4. Funders are ranked by how many peers they fund, then by recent giving. A backtest
   chose this order over a weighted score that failed; see
   [docs/VALIDATION.md](docs/VALIDATION.md).

## Data sources

| Source | Used for |
| --- | --- |
| [funder-graph](https://funders.opengrants.io/) (IRS Form 990 / 990-PF grant data) | Who funded whom, how much, in which year |
| [KDD Cup 1998](https://doi.org/10.24432/C5401H) (UCI, CC BY 4.0) | Real, unnamed gift histories for the event prospects demo |
| [ProPublica Nonprofit Explorer API](https://projects.propublica.org/nonprofits/api) | Organisation identity, classification and assets |

See [docs/SOURCES.md](docs/SOURCES.md) for what was checked against each source and the
known limits.

## Ground rules

- Organisations first. Individuals appear only in public roles listed in filings.
- No home addresses, wealth estimates, political data or social-media scraping.
- US Federal Election Commission contributor data is not used; using it to solicit
  donations is prohibited.
- Names, organisations and events in the demo are invented, and the screen says so. Real
  articles and contacts stay in `data/local/`, which is not committed.
- Articles are sent only to a model on the same machine; other addresses are refused.

## Run it

```
pip install -r requirements.txt
python db/init_db.py
python -m pytest -q
DEMO=1 python -m app.server          # event prospects demo, http://127.0.0.1:8000
python -m app.server                 # empty database, local model at 127.0.0.1:1234
python -m app.collect                # fetch news into Review
python -m app.flags links.csv        # load recorded links or a watch list
python -m scripts.eval_extraction    # score the local model on the demo articles
```

On Windows PowerShell, set the variable first: `$env:DEMO=1; python -m app.server`.
See [docs/EVENT_PROSPECTS.md](docs/EVENT_PROSPECTS.md) for the method and its limits.

## Built with AI assistance

The author designs the method, sets the rules and reviews the output; the code is written
with Claude. Prompts and model details for every AI step are kept in `prompts/`.
