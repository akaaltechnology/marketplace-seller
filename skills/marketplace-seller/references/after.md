# After listing

## It isn't selling

`relist` shows what's due on the seller's plan (default 10% every 7 days, never under the lowest). The seller edits the
price on the same listing, then you run `relist --done "Oak dresser"`. It refuses twice in one period, or while a buyer has it.

Look at the pattern before cutting the price. No messages: first photo or title. Messages but no sale: the price is close,
and the replies or description are losing them. At the lowest and two weeks quiet: other sites, a bundle, or wait for the season.

## Bundles

Group by who buys them (one child's age, one console, one kitchen). Leave anything that sells well alone out of it.
`bundle "Kids books lot" --items "Book set A" "Book set B"` prices it, never under the sum of the lowests. `--add` saves it
once the seller agrees.

## What's worth selling (photos of a room)

List each thing with a rough used range, marked as a guess. Sort: sell alone (about $25.00 and up), bundle, give away, check
first (recalls, expiry, unknown). Name the three to start with, most money for least effort, and offer to list them.

## Flips

The seller finds candidates and pastes them. Get at least 4 real sold prices each, then:
`flip --buy 150 --sold 420 455 390 510 --fee 13 --ship 25 --travel 15 --repair 0`. All in one currency. Look up current
selling fees. It uses a cautious resale price and gives the most to pay. Add what to test in person, and check serial numbers
on bikes, phones and tools (a price far under value can mean stolen). It's an estimate, not a promise.

## Sales

`sold NAME --price 140 --cost 60 --fees 12` (`--cost` for flips; `--undo` fixes a mistake). `sales --period 2026 --html
report.html` makes a colour report with charts, `--csv` a spreadsheet. Regular flipping can count as business income: suggest
an accountant, don't advise.

## Housekeeping

`export FILE` backs everything up. `purge --days 90` deletes old buyer names and messages; suggest it now and then.
