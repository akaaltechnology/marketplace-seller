![Marketplace Seller, a free Claude skill by Akaal Technology](assets/banner.png)

# Marketplace Seller

**A free Claude skill that helps you sell your things on Facebook Marketplace, Kijiji, Craigslist and eBay for a fair
price, without getting scammed.** Made in Canada, works in Canada and the US.

Send Claude a few photos and say **"sell this"**. Paste your buyers' messages and say **"answer my buyers"**.

## What it does

| You say | You get |
| --- | --- |
| *Sell this* + photos | A title people search for, an honest description, a price, and the best photo to lead with |
| *What's this worth?* | A price from what it **actually sold for**, in your currency, with how sure it is |
| *Answer my buyers* + pasted chats | A reply to each one, ready to copy, that never mentions your lowest price |
| *Is this buyer a scam?* | A plain answer, and what to do. Knows fake e-Transfer emails, code scams and overpayments |
| *It's not selling* | What to change, and price drops that never go under your lowest |
| *What can I sell?* + photos of a room | What's worth listing, what to bundle, what to give away |
| *Rent out my basement* + photos | An ad, replies to renters, viewing times and a checklist up to move-in |
| *How much have I made?* | Your totals, with a colourful report |

## See it work

Your headphones are listed at $70.00 and your private lowest is $50.00. After a few counters, Kim says "48?".

```text
NEEDS YOU    Kim offers $48.00, just under your lowest ($50.00). Take it, or hold at $55.00?
```

Another buyer wants to "send a code to verify you're real":

```text
SCAM SIGN    Nick asks for a code. Don't reply; report the chat if you like.
```

## Install

**In the Claude app (easiest)**

1. Download [`marketplace-seller.skill`](https://github.com/akaaltechnology/marketplace-seller/raw/main/dist/marketplace-seller.skill).
2. In Claude, open your settings, find **Skills**, and upload the file. The menu name can differ between plans.
3. Start a new chat, add a photo and say "sell this".

**In Claude Code**

```text
/plugin marketplace add akaaltechnology/marketplace-seller
/plugin install marketplace-seller@akaal-technology
```

It needs Claude with skills and code execution turned on. The tools use plain Python 3.9 or newer. Only the photo tool
needs an extra (`pip install pillow pillow-heif`).

## How it protects you

- **You press send.** It drafts and you paste. It never logs in to or messages from your accounts. Facebook and eBay
  restrict automated access, and your selling account isn't worth the risk.
- **Your lowest price stays private.** It never quotes it, and only steps down when the buyer steps up.
- **Every reply is checked** for wrong prices, times or places, and for your address, phone number or email.
- **Photos lose their location data** before you share them, when you use the photo tool.
- **Your data stays with you.** Prices and deals are saved in one file where Claude runs. Nothing is sent to Akaal Technology.

It isn't perfect: no check catches every wording, and prices are estimates. Read each reply before you send it.

## Tested

27 automated tests cover known tricks (false "we agreed" claims, fake overpayments, double bookings), rentals, and 20,000 simulated
haggles. Run them with `python3 skills/marketplace-seller/tests/test_market.py`.

## Help make it better

Seen a scam it missed? [Open an issue](https://github.com/akaaltechnology/marketplace-seller/issues) with the message, with
names and numbers removed. Pull requests are welcome.

## Who made this

[Akaal Technology](https://www.akaaltechnology.com) builds websites and software, and helps businesses with IT and online
safety. Want something like this for your business? Call **+1 833 356 0911** or email info@akaaltechnology.com.

Inspired by [marketplace-skill](https://github.com/maverickmaltin/marketplace-skill) by Maverick Maltin, and rewritten.
MIT licence: use it, change it, share it. Not affiliated with Meta, Facebook, Kijiji, eBay, Craigslist, OfferUp, Interac or Anthropic.
