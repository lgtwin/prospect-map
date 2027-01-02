# prospect-map

A demonstration tool for donor prospect research. It reads news about sector events, records who
took part and what was on the agenda, and adds that to the contacts a charity already has.

It answers one question: *who gives elsewhere and keeps coming to events on our themes, but has
never given to us?*

1. Import contacts and gifts from a CRM as CSV.
2. Collect news from feeds, or paste a link, text or file. A person picks what is relevant.
3. A model on the same machine extracts events, people and roles. Every fact needs a sentence
   from the article, or it is dropped.
4. People are matched to contacts on file. Unclear matches wait for a person.
5. Prospects are ranked, and `Untapped` shows those who gave elsewhere, took part in three or more
   events on priority themes and have no gift on record.
6. Export contacts and activities as CSV, keyed by the CRM's own id.

The themes belong to the organisation. Edit `config/topics.json`, or point `TOPICS_FILE` at another
list such as `config/examples/refugees.json`.

A second part works on foundations: starting from a list of similar organisations, it pulls their
funders from public US tax filings, ranks them and shows the overlaps as a network map.

| Part | State |
| --- | --- |
| Foundation funders: collection, ranking, backtest, web page | Works on public filings |
| Event prospects: intake, review, matching, ranking, local web app | Works on demo data |
| Extraction with a real local model | First small test done: 10 of 14 people found, none wrong |
| News collection from feeds | Works; tried on 30 real articles. GDELT search is written but has not returned results yet |
| Recorded links to a watch list, shared events with key donors | Works on demo data |
| CRM import and export | Works as CSV files, tested on demo data. No live connection to a CRM |
| Untapped prospects | Works on demo data. Whether they go on to give has not been tested |

This is an independent personal project. It is not affiliated with or endorsed by the
World Food Programme or any organisation named in the data.

## How the foundation part works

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

- In the foundation part, individuals appear only in public roles listed in filings. In the event
  part they appear as named in an article that a person has accepted.
- Before real use: a legal basis, notice to the people listed, a way to object, and a deletion date.
  None of these is built.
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
python -m app.crm import contacts.csv gifts.csv   # from a CRM
python -m app.crm export out                      # back to a CRM
python -m scripts.eval_extraction    # score the local model on the demo articles
```

On Windows PowerShell, set the variable first: `$env:DEMO=1; python -m app.server`.
See [docs/EVENT_PROSPECTS.md](docs/EVENT_PROSPECTS.md) for the method and its limits.

## Built with AI assistance

The author designs the method, sets the rules and reviews the output; the code is written
with Claude. Prompts and model details for every AI step are kept in `prompts/`.
