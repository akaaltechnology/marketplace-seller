# Renting out a room, suite or home

For owners renting their own place. It covers what a property manager does up to move-in: ad, enquiries, viewings,
comparing applicants, paperwork. It isn't legal advice; rules differ by province and state, so look up the local ones
and link them. The BC notes below were checked in December 2026.

## 1. Set it up

Ask in one message for what's missing: rent and what it includes, move-in date, what's shared and with whom, furnished or
not, pets, smoking, parking, deposit, length of stay, and whether the owner lives there. Then:

`item "Basement room" --add --rental --list 600 --facts "Per person, per month. WiFi, hydro and laundry included. Shared kitchen and bathroom. Available February 1. No smoking. Deposit $300."`

No `spot` is needed. `free` is viewing hours. Rents aren't sold prices, so don't use `price`: compare 5 or more similar
current ads (same area, shared or private bathroom, utilities in or out) and call it asking rent, not market rent.

## 2. Photos

Every room, daylight, clear counters. If it's unfurnished, take the furniture out of shot or say so. Look for damage,
stains, open walls and exposed pipes: suggest fixing them first, and never hide or edit them out. Strip location data with
`scripts/photos.py`; these are photos of a home.

## 3. The ad

Describe the home, not the tenant. "Male renters", "no kids", "professionals only" can break human rights law and
Marketplace's rules, and `lint` stops them. In BC the exception is when the person renting it out shares the kitchen,
bathroom or sleeping space with the tenant; if the owner says that's them, point them to the BC Human Rights Tribunal to
confirm before they word it. General area only: no street address or phone number.

`lint FILE --item NAME` also lists what renters will ask about. Those are gaps, not errors.

## 4. Enquiries

Use `plan`, `check` and `sent` as in `buyers.md`. Differences: PICKUP means a viewing, several people can view, nobody
"has" it until papers are signed, and the owner sends the address themselves shortly before.

Send everyone the same questions, in the same order: move-in date, how long, how many people, pets, smoker, and a day and
time to view. Don't ask about religion, origin, marital status, children, disability or where income comes from.

**Scams aimed at owners:** overpaying and asking for the difference back, a "company" or "agent" paying, wanting to pay
before seeing it, codes, links. Someone moving from abroad can be real: offer a live video call, and take nothing until
identity is checked and the agreement is signed. Scammers also copy real ads, so search for the ad's own photos now and then.

## 5. Choosing

Decide what matters before the viewings and use it for everyone: move-in date fits, can afford the rent, a landlord
reference, agrees to the house rules. Lay applicants out side by side on only those points, and say what's missing. **The
owner chooses.** Don't rank people, guess at character, or look them up on social media.

BC: photo ID can be looked at but not copied. Ask for references first, proof of income if those fall short, and a credit
check only with written consent, near the end, for finalists. Avoid asking for a SIN. Don't ask for bank details.

## 6. Before keys

1. Signed tenancy agreement (BC: the province's own form, RTB-1, is free).
2. Deposit. BC: half a month's rent at most, plus up to half again for a pet, and no application fee. Give a receipt.
3. Move-in inspection together, in writing, with dated photos.
4. Smoke and carbon monoxide alarms tested, home insurer told, and the suite allowed by the city.

Then `item NAME --status rented`, take the ad down everywhere, tell the others it's gone, and delete applicants' details
that aren't needed. Keep records as long as local law asks.
