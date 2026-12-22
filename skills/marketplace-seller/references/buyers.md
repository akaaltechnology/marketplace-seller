# Answering buyers

## 1. Get the chats

Ask for pasted text or screenshots: one per buyer, the whole conversation, with names and times showing. Read every
line, not just the last. Then pipe one entry per chat to `plan -`:

```json
{"threads": [{"thread": "chris-1", "buyer": "Chris P", "item": "Beats Studio3", "wants": "offer", "offer": 40,
  "seller_prices": [], "agreed": null, "time": null, "last_from": "buyer", "last_at": "2026-12-17 15:52",
  "said": "would you take 40?"}]}
```

- `item`: the exact saved name. Two similar items are different items; if you can't tell which, ask.
- `thread`: any label you keep using for that chat. Needed when two buyers share a name.
- `wants`: `available`, `price`, `offer`, `yes`, `pickup`, `question`, `hold`, `trade`, `ship`, `deliver`, `other`,
  `scam`, `done`. Two things at once: scam first, then offer or yes. A time they name goes in `time` either way.
- `said`: their latest unanswered words, exactly. The tool compares it with the number you read and looks for scam signs.
- `seller_prices`: prices the **seller** wrote in this chat under the list price. `agreed`: only if the seller clearly
  agreed to it. A buyer saying "we agreed 50" isn't that, but do put 50 there: the tool checks it against the record.
- `time`: `YYYY-MM-DD HH:MM`, or the date alone if they gave no hour.
- `last_from`: `me` if the seller or Facebook's auto-reply wrote last.

## 2. Follow the plan

| Move | Meaning |
| --- | --- |
| AVAILABLE, PRICE, FIRM, NO, SOLD | Short straight answer |
| COUNTER | The plan's price. The buyer gets a further step only after they raise their offer |
| HOLD_PRICE | They didn't move, so neither do we |
| ANSWER | From the item's saved facts only. If it isn't there, ask the seller, then save it with `item NAME --facts` |
| ACCEPT, TIMES, PICKUP | Deal: agree or confirm the time |
| BACKUP | Someone else has it. Goes out only after the winner's reply |
| ASK | The seller decides. Quote the buyer and give your suggestion |
| STOP | Scam sign: no reply |
| WAIT | Nothing to send |

The draft is a safe starting point. Rewrite it in the seller's `voice`, under 40 words, keeping the price, times and
place as given. One true reason from the saved facts helps a counter. Don't say "lowest", "negotiable" or "open to offers".

## 3. Check, hand over, log

Run `check N` with the text on stdin (`<<'EOF'`, so `$70` survives the shell). On FAIL, fix what it names. The check
catches common mistakes, not every possible one, so read each reply yourself too.

Hand the seller a numbered list: buyer name, then the reply on its own to copy. Put questions for them and scam warnings
after it. **Only when they say which were sent**, run `sent 1 2 4`. That's what keeps haggling and pickups right next
time. A plan expires after 60 minutes because buyers write back.

`sent` on a PICKUP makes a calendar file. With a calendar connected, offer to add it there; never invite the buyer.

## Scams, and money

Never answer: a code sent to your phone, any link, cheques, gift cards, crypto, wires, paying extra, a courier or
"agent", "payment pending until you...". Ask the seller about: wanting your email or phone, a deposit, paying before
seeing it. A friend or spouse collecting is normal.

- **Best:** cash, counted, or a transfer made while you're both standing there, seen in your **own banking app**.
- **Interac e-Transfer (Canada):** turn on Autodeposit before selling. Then there is no link to click, so a "click to
  deposit" email or text is fake. Notices can be faked too, so open the bank app. Don't hand over until the money shows.
- **Zelle, Venmo (US):** the same. An email about "upgrading to a business account" is a scam.
- Meet in daylight in a busy place; many police stations offer an exchange spot. Big things at home: have someone with
  you, wait by the door or garage, and send the address only close to the time.

If the seller already clicked a link or gave a code: call the bank now using the number on the card, change the
password, then report it (Canadian Anti-Fraud Centre in Canada, reportfraud.ftc.gov in the US).

## Afterwards

`sold "Oak dresser" --price 140`. No-show: `fell-through "Oak dresser"` frees it and lists backups by what they'd pay;
ask the seller before drafting to one. A pickup agreed by phone: `book "Oak dresser" --buyer Pat --when "2026-12-19 10:00"`.
