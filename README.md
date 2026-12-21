# enterprise-rag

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
