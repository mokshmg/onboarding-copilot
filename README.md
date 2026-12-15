# enterprise-rag

## Known limitations

PDF table extraction is reliable for most of the corpus, with the exceptions below.
Answers that depend on these sections should be checked against the source PDF.

### Standard Chartered schedule of charges: unpaired rows

Some table cells hold several services, with their fees in the next cell. They are paired only
when the counts match. These rows do not match, so each is kept whole and a fee could be read
against the wrong service:

| Page | Section | Why it is not paired |
|---|---|---|
| 1 | Cheque Collection | 13 services, 11 fees (two entries are sub-headings) |
| 2 | Cheque / ECS Return | 5 services, 4 fees (the last entry is a note) |
| 2 | Special Account Services | 9 services, 8 fees |
| 3 | Credit Card | Benefits of both cards share one cell |
| 3 | Home Loan / HomeSaver, Loans Against Property | Several fees share one cell |

**Future work:** pair services and fees by their vertical position on the page instead of by count.

### Axis savings account T&C: NPS charges (pages 14–15)

Table extraction scrambles some words (`Initial` becomes `Initail`) and mixes text between
neighbouring cells, so the NPS charge rows are unreliable.

**Future work:** rebuild these cells from the page text, where the words are extracted correctly.
