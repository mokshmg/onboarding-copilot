# enterprise-rag

## Setup

You need [uv](https://docs.astral.sh/uv/) and Docker.

1. Install the dependencies: `uv sync`
2. Copy `.env.example` to `.env` and set `OPENAI_API_KEY`.
3. Start Postgres with pgvector: `docker compose up -d`

   The container is published on host port **5433**, not 5432, so it does not clash with a
   locally installed Postgres. `DATABASE_URL` and `TEST_DATABASE_URL` must use port 5433.
   If you see `password authentication failed for user "rag"`, check the port first: you
   are probably talking to another Postgres server.
4. Create the tables: `uv run python -m app.core.migrate`

   This applies the SQL files in `migrations/` that have not run yet, so it is safe to
   run again. The ingest command stops with a hint if you forget this step.

### Test database

Database tests use `TEST_DATABASE_URL` (the `rag_test` database), never `DATABASE_URL`.
They refuse to run if the database name does not end in `_test`, and they are skipped if
`TEST_DATABASE_URL` is unset or unreachable.

`docker/init.sql` creates `rag_test` only when the data volume is new. If your volume
existed before, create it once:

```
docker exec enterprise-rag-db createdb -U rag rag_test
```

Then run `uv run pytest -q`. The tests run the migrations themselves and use a fake
OpenAI client, so they make no API calls.

### Ingest the documents

```
uv run python -m app.ingestion.ingest data/raw
```

The first run embeds every chunk. Run it again: only new or changed chunks are embedded,
so the second run should report `Embedded: 0`, with every chunk under
`Skipped (unchanged)` and a cost of `$0.0000`. Add `--verbose` to also print the chunk
counts per document and a sample chunk of each type.

## Known limitations

The corpus is 8 synthetic Aravali Bank PDFs made by `scripts/generate_corpus.py`. Their layout
is clean, so they do not test the extraction problems of real-world PDFs (scanned pages,
scrambled table cells, merged cells). Running `uv run python -m app.ingestion.ingest data/raw`
on them shows these issues:

### Table chunks lose their heading

15 of the 23 table chunks have an empty `section`. Rows only get a section when the table has
its own group label, not from the heading above the table. Two tables on the same page then
share a chunk: in the personal loan credit policy, the risk-grade table and the approval
matrix are joined.

Because the table sits outside the page text, a heading whose only content is a table gets
no text of its own. It is joined to the next heading instead, for example
`5. Escalation Matrix > 6. Common Reasons for Returning a Case`. 12 text sections have a
joined heading. Some of these are expected (a heading directly followed by a sub-heading,
such as `4. Interest and Charges > 4.1 Late payment fee`).

**Future work:** give each table the heading above it on the page.

### Bullets on their own line

ReportLab draws a list bullet apart from its text, so `•` comes out as a line of its own in
9 text chunks. This adds noise but loses no content.

**Future work:** join a lone bullet to the line after it in the cleaner.

### Wrapped title heading

The savings accounts title wraps onto two lines and becomes two headings:
`Savings Accounts – Product Guide and Terms and > Conditions`.
