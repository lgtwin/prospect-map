# prospect-map

A demonstration tool for donor prospect research that uses only open, public data.

It answers one question a fundraising team asks all the time: *which foundations already
fund organisations like ours, and which of them fund several at once?* Starting from a
list of peer organisations, it pulls their funders from public US tax filings, ranks the
funders, and shows the overlaps as a network map. Every figure links back to its source.

Status: in development. The data model, source adapters and tests are in place; the
ranking, the web screens and the AI drafting steps are being built.

This is an independent personal project. It is not affiliated with or endorsed by the
World Food Programme or any organisation named in the data.

## How it works

1. `config/peers.json` lists a topic (first: school meals) and its peer organisations,
   each identified by its EIN.
2. The pipeline asks an open grants dataset who paid grants to those peers.
3. Funders are matched by EIN. Name-only matches are held as leads until a person
   confirms them.
4. Each funder gets three scores with the evidence shown beside them: how much it gave,
   how central the topic is to its giving, and how many peers it funds.
5. An AI step drafts a short profile from the stored facts only. Sentences without a
   source are dropped, and nothing is shown as final until a person approves it.

## Data sources

| Source | Used for |
| --- | --- |
| [funder-graph](https://funders.opengrants.io/) (IRS Form 990 / 990-PF grant data) | Who funded whom, how much, in which year |
| [ProPublica Nonprofit Explorer API](https://projects.propublica.org/nonprofits/api) | Organisation identity, classification and assets |

See [docs/SOURCES.md](docs/SOURCES.md) for what was checked against each source and the
known limits.

## Ground rules

- Organisations first. Individuals appear only in public roles listed in filings.
- No home addresses, wealth estimates, political data or social-media scraping.
- US Federal Election Commission contributor data is not used; using it to solicit
  donations is prohibited.
- The donor-management screens run on synthetic data and say so.

## Run it

```
pip install -r requirements.txt
python db/init_db.py
python -m pytest -q
```

## Built with AI assistance

The author designs the method, sets the rules and reviews the output; the code is written
with Claude. Prompts and model details for every AI step are kept in `agents/`.
