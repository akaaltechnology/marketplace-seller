# Writing a listing

1. **Look at every photo.** Brand and model only from a readable label or logo; a familiar shape is "looks like". Note
   what's included and each flaw with its photo number.
2. **Stop if it can't be sold.** Facebook refuses animals, weapons, alcohol, tobacco and vapes, medicines, recalled
   goods and more. Check recalls (Health Canada, or cpsc.gov) and expiry for car seats, cribs, helmets, baby gear and
   heaters. When unsure, look up the current policy rather than guess.
3. **Ask once, four questions at most,** only what photos can't show: does it work and how do they know, the model
   number, what's included, measurements, other flaws.
4. **Price it** with `pricing.md`, unless they've set a price.
5. **Save it.** Facts are what every later reply is checked against, so include sizes, counts, condition and flaws:
   `item "Oak dresser" --add --list 140 --lowest 110 --size big --facts "6 drawers, 60 inches wide. Scratch on left side."`

## The parts

- **Title:** 40 to 65 characters, what a buyer types: brand, model, thing, one key detail. No caps, emoji or price.
- **Condition:** the site's own options, with the reason.
- **Description:** what it is; what works and every flaw; what's included; measurements; general area, pickup hours and
  payment. Never an address, phone, email or the lowest price.
- **Photos:** clearest full view first, then label, details, flaws. Say which shot is missing.

Write the paste-ready text to a file (title on line 1), run `lint FILE --item NAME`, fix what it finds. Hand over that
text in one block, and **separately** below it: "Your private lowest: $110.00".

`when "Oak dresser" --answer "mon-fri 6pm-10pm"` suggests a time to post. It's a rule of thumb, so say so. Once it's up:
`item "Oak dresser" --status listed --posted "Facebook, Kijiji"`.

## Other sites

Same facts, flaws and photos everywhere; the seller posts each one.

- **Kijiji** (Canada): title plus area and pickup details. **OfferUp**, **Craigslist**: US-heavy; plain text.
- **eBay:** title up to 80 characters, item specifics, postage or local pickup. Look up the current fee for the category
  and the seller's country before suggesting a price that covers it.

When it sells, `sold` lists where else to take it down. Do that the same day, or it gets sold twice.
