# Pricing

Asking prices are hopes. Sold prices are evidence.

1. **Pin the exact thing:** brand, model, version, size, condition, extras. If the model is unknown, ask before pricing.
2. **Get sold prices, 8 or more.** Give the seller a link to open and paste or screenshot back:
   - Canada `https://www.ebay.ca/sch/i.html?_nkw=WORDS&LH_Sold=1&LH_Complete=1`, US the same on `ebay.com`.
   - Then specialists: PriceCharting (games, LEGO), Swappa (phones), StockX (shoes).
   - A web search can fill gaps, but count only a page that shows a real completed sale with a date.
3. **Get 3 to 5 nearby asking prices** from Marketplace or Kijiji the same way. They cap the price; they don't set it.
4. **Keep true matches only.** Same version, similar condition, single item, working. Skip eBay prices crossed out for
   "best offer accepted": the real price is hidden. Say what you dropped and why.
5. **Write one per line, price first, then run `price FILE`:**

```
US $62 | 2026-12-03 | eBay | black, with case
CA $85 | 2026-11-28 | eBay.ca | black, no case
ask CA $90 | | Marketplace | nearby
```

Mark the currency on every line, or pass `--currency` when they're all the same. If one differs from the seller's
currency, look up today's rate and pass `--rate`. A US price read as Canadian undersells by roughly a quarter to a third.

Give the seller the typical price, list price, suggested lowest, confidence, and the 3 closest sales so they can check.
On LOW or NOT ENOUGH SALES, say it's a guess and don't save a lowest from it. Then mention what the numbers can't see:
big items sold locally often go for less than shipped ones, and a deadline to move beats any average.
