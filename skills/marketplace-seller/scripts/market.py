#!/usr/bin/env python3
"""Marketplace seller engine: prices, haggling, reply checks, pickups, price drops, sales.

Python 3.9+, standard library only. State lives in one file, state.json, in
$MARKETPLACE_HOME (default ~/.claude/marketplace-seller). Run `market.py -h` for commands.
MARKETPLACE_NOW="2026-12-17 16:10" fakes the clock for tests.
"""
import argparse, contextlib, csv, html, json, math, os, re, sys, tempfile, time, unicodedata
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HOME = Path(os.environ.get("MARKETPLACE_HOME") or Path.home() / ".claude" / "marketplace-seller").expanduser()
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
FULL = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
PLAN_MINUTES = 60          # a plan older than this can't approve replies
OVERPAY = 1.25             # an offer above 125% of the price is a scam signal, not luck


class Problem(Exception):
    pass


# ------------------------------------------------------------------ state

@contextlib.contextmanager
def locked():
    """One writer at a time, so two sessions can't log to each other's buyers."""
    HOME.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):
        HOME.chmod(0o700)
    lock = HOME / ".lock"
    for _ in range(50):
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL))
            break
        except FileExistsError:
            with contextlib.suppress(OSError):
                if time.time() - lock.stat().st_mtime > 60:
                    lock.unlink()
            time.sleep(0.1)
    else:
        raise Problem("Another run is using the files. Try again in a minute.")
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            lock.unlink()


def write_atomic(path, text):
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def load():
    base = {"version": 1, "settings": {}, "items": {}, "deals": {}, "sales": [], "plan": None}
    p = HOME / "state.json"
    if p.exists():
        try:
            base.update(json.loads(p.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, TypeError):
            raise Problem(f"{p} is damaged. Restore a backup with `import`, or move it aside.")
    return base


def save(st):
    write_atomic(HOME / "state.json", json.dumps(st, indent=1, ensure_ascii=False))


# ------------------------------------------------------------------ money

def money(x, what="price"):
    """Strict: '70', '$1,250.50', 70. Anything else is an error, never a guess."""
    if isinstance(x, bool) or x is None:
        raise Problem(f"Missing {what}.")
    if not isinstance(x, (int, float)):
        m = re.fullmatch(r"\$?\s*(\d{1,3}(?:,\d{3})+|\d+)(\.\d{1,2})?", str(x).strip())
        if not m:
            raise Problem(f"Can't read {what} \"{x}\". Use a plain number like 70 or 1250.50.")
        x = m.group(1).replace(",", "") + (m.group(2) or "")
    x = round(float(x), 2)
    if not 0 <= x < 10_000_000 or math.isnan(x):
        raise Problem(f"{what} {x} is out of range.")
    return x


def usd(x):
    """For the seller's panels: always with cents."""
    return "-" if x is None else ("-" if x < 0 else "") + f"${abs(x):,.2f}"


def say(x):
    """For buyers: the way a person types it."""
    return f"${x:,.0f}" if abs(x - round(x)) < 0.005 else f"${x:,.2f}"


def step(p):
    for lim, s in ((20, 1), (100, 5), (500, 10), (2000, 25)):
        if p < lim:
            return s
    return 50


def up(x, s): return math.ceil(x / s - 1e-9) * s
def down(x, s): return math.floor(x / s + 1e-9) * s


def quantile(v, q):
    v = sorted(v); pos = (len(v) - 1) * q; lo = math.floor(pos); hi = math.ceil(pos)
    return v[lo] + (v[hi] - v[lo]) * (pos - lo)


def trim(v):
    if len(v) < 5:
        return list(v), []
    a, b = quantile(v, .25), quantile(v, .75); w = 1.5 * (b - a)
    return [x for x in v if a - w <= x <= b + w], [x for x in v if not a - w <= x <= b + w]


# ------------------------------------------------------------------ time

def zone(st):
    name = st["settings"].get("tz")
    if not name:
        return datetime.now().astimezone().tzinfo
    return ZoneInfo(name)


def now(st):
    fake = os.environ.get("MARKETPLACE_NOW")
    return when(fake, st) if fake else datetime.now(zone(st))


def when(text, st):
    try:
        return datetime.strptime(str(text).strip().replace("T", " ")[:16], "%Y-%m-%d %H:%M").replace(tzinfo=zone(st))
    except ValueError:
        raise Problem(f"Can't read the time \"{text}\". Use YYYY-MM-DD HH:MM.")


def day(text):
    try:
        return datetime.strptime(str(text), "%Y-%m-%d").date()
    except ValueError:
        raise Problem(f"Can't read the date \"{text}\". Use YYYY-MM-DD.")


def nth(y, m, wd, n):
    d = date(y, m, 1)
    return d + timedelta(days=(wd - d.weekday()) % 7 + 7 * (n - 1))


def holiday(d, region):
    """Days people rarely want to drive out for a pickup."""
    fixed = {(1, 1): "New Year's Day", (12, 24): "Christmas Eve", (12, 25): "Christmas Day", (12, 31): "New Year's Eve"}
    if region == "CA":
        fixed[(7, 1)] = "Canada Day"
        if d == nth(d.year, 10, 0, 2): return "Thanksgiving"
    if region == "US":
        fixed[(7, 4)] = "the Fourth of July"
        if d == nth(d.year, 11, 3, 4): return "Thanksgiving"
    return fixed.get((d.month, d.day))


def parse_free(spec):
    """'mon-fri 18:00-21:00; sat 9am-1pm' -> {weekday: [(start, end)]}. Strict, so a typo is caught at setup."""
    out = {}
    for part in filter(None, (p.strip().lower() for p in re.split(r"[;,\n]", spec))):
        m = re.fullmatch(r"(daily|weekdays|weekends|[a-z]{3,9})(?:\s*-\s*([a-z]{3,9}))?\s+"
                         r"(\d{1,2})(?::(\d\d))?\s*(am|pm)?\s*-\s*(\d{1,2})(?::(\d\d))?\s*(am|pm)?", part)
        if not m:
            raise Problem(f"Can't read \"{part}\". Write it like: mon-fri 6pm-9pm; sat 9am-1pm")
        a, b, h1, m1, p1, h2, m2, p2 = m.groups()
        p1 = p1 or p2
        if not p2 and not (m1 and m2):
            raise Problem(f"\"{part}\": say am or pm, or use 24-hour times like 18:00-21:00.")
        groups = {"daily": range(7), "weekdays": range(5), "weekends": (5, 6)}
        def idx(w):
            if w[:3] not in DAYS or not FULL[DAYS.index(w[:3])].lower().startswith(w.rstrip("s")) and w not in ("tues", "thurs"):
                raise Problem(f"\"{w}\" isn't a day.")
            return DAYS.index(w[:3])
        if a in groups:
            days = groups[a]
        else:
            i = idx(a); j = idx(b) if b else i
            days = [(i + k) % 7 for k in range((j - i) % 7 + 1)]
        def mins(h, mi, p):
            h = int(h)
            if p: h = h % 12 + (12 if p == "pm" else 0)
            return h * 60 + int(mi or 0)
        s, e = mins(h1, m1, p1), mins(h2, m2, p2)
        if not 0 <= s < e <= 1440:
            raise Problem(f"\"{part}\" ends before it starts.")
        for d in days:
            out.setdefault(d, []).append((s, e))
    if not out:
        raise Problem("No free times given.")
    return out


def clock(m):
    h, mi = divmod(m, 60)
    return f"{h % 12 or 12}{f':{mi:02d}' if mi else ''} {'am' if h % 24 < 12 else 'pm'}"


def day_word(d, today):
    n = (d - today).days
    return {0: "today", 1: "tomorrow"}.get(n) or (FULL[d.weekday()] if 0 < n < 7 else
                                                  f"{FULL[d.weekday()]} {d:%b} {d.day}")


def windows(st, days=7, only=None):
    n = now(st); free = parse_free(st["settings"]["free"]) if st["settings"].get("free") else {}
    lead = int(st["settings"].get("lead", 90)); out = []
    for i in range(days + 1):
        d = n.date() + timedelta(days=i)
        if holiday(d, st["settings"].get("region")) or (only and d != only):
            continue
        for a, b in sorted(free.get(d.weekday(), [])):
            earliest = n + timedelta(minutes=lead)
            if earliest.date() > d: continue
            if earliest.date() == d: a = max(a, up(earliest.hour * 60 + earliest.minute, 30))
            if b - a >= 30: out.append((d, a, b))
    return out


def window_text(wins, today, n=2):
    return " or ".join(f"{day_word(d, today)} {clock(a)}-{clock(b)}" for d, a, b in wins[:n])


def booked(st, skip=None):
    return [when(d["pickup"], st) for k, d in st["deals"].items() if d.get("status") == "pickup set" and k != skip]


# ------------------------------------------------------------------ settings and items

PAY = {"cash": r"\bcash\b(?!\s*app)", "e-transfer": r"\be[\s-]?transfers?\b|\binterac\b|\bemt\b", "zelle": r"\bzelle\b",
       "venmo": r"\bvenmo\b", "cash app": r"\bcash\s?app\b", "paypal": r"\bpay\s?pal\b", "apple cash": r"\bapple\s?(?:pay|cash)\b"}
KEYS = {"region": "CA or US", "currency": "CAD or USD", "tz": "like America/Vancouver", "spot": "a named public place",
        "home": "yes or no: big items picked up at home", "free": "like: mon-fri 6pm-9pm; sat 9am-1pm",
        "payment": "comma list: " + ", ".join(PAY), "holds": "yes or no", "shipping": "yes, no or ask",
        "delivery": "yes, no or ask", "trades": "yes, no or ask", "drops": "like 10%/7d, or no",
        "lead": "minutes' notice needed", "voice": "how the seller writes"}
STREET = (r"(?:st|street|ave|avenue|rd|road|blvd|boulevard|ln|lane|dr|drive|ct|court|way|pl|place|ter|terrace|cir|circle|"
          r"pkwy|parkway|hwy|highway|cres|crescent|close|trail|trl|gate|grove|mews|row|loop|sq|square|walk|heights|bay)")
ADDRESS = re.compile(r"\b\d{1,6}[a-z]?\s+(?:[nsew]\.?\s+)?(?:[a-z0-9'.-]+\s+){1,3}" + STREET + r"\b"
                     r"|\b\d{2,6}\s+\d{1,3}(?:st|nd|rd|th)\s+(?:st|street|ave|avenue)\b"
                     r"|\b(?:apt|unit|suite)\.?\s*#?\s*\d|\bmy address is\b|\bi live (?:at|on)\b", re.I)
POSTAL = re.compile(r"\b[abceghj-nprstvxy]\d[a-z][\s-]?\d[a-z]\d\b", re.I)


def set_setting(st, key, value):
    key, v = key.strip().lower(), " ".join(value.split())
    if key not in KEYS:
        raise Problem(f"\"{key}\" isn't a setting. Use one of: " + "; ".join(f"{k} ({h})" for k, h in KEYS.items()))
    low = v.lower()
    if key == "region":
        v = v.upper()
        if v not in ("CA", "US"): raise Problem("region is CA or US.")
        st["settings"].setdefault("currency", {"CA": "CAD", "US": "USD"}[v])
    elif key == "currency":
        v = v.upper()
        if v not in ("CAD", "USD"): raise Problem("currency is CAD or USD.")
    elif key == "tz":
        try: ZoneInfo(v)
        except Exception: raise Problem(f"Unknown time zone \"{v}\" (on Windows: pip install tzdata).")
    elif key == "spot":
        if re.match(r"#?\d", v) or POSTAL.search(v) or re.search(r"\bmy (?:house|home|place)\b", low):
            raise Problem("That looks like a private address, and the spot is sent to every buyer. Name a public place, "
                          "like \"the Tim Hortons on South Fraser Way\". For big items use `set home yes`.")
    elif key == "free": parse_free(v)
    elif key == "payment":
        found = [k for k, p in PAY.items() if re.search(p, low)]
        if not found or any(not any(re.search(p, x) for p in PAY.values()) for x in re.split(r"[,/]| or | and ", low) if x.strip()):
            raise Problem("payment takes: " + ", ".join(PAY))
        v = ", ".join(found)
    elif key in ("home", "holds", "shipping", "delivery", "trades"):
        if low not in (("yes", "no") if key in ("home", "holds") else ("yes", "no", "ask")):
            raise Problem(f"{key} is {KEYS[key]}.")
        v = low
    elif key == "drops": parse_drops(low); v = low
    elif key == "lead":
        if not v.isdigit() or int(v) > 2880: raise Problem("lead is minutes, 0 to 2880.")
    st["settings"][key] = v


def parse_drops(v):
    if v == "no": return None
    m = re.fullmatch(r"(?:(\d{1,2})%|\$(\d+))/(\d{1,2})d", v)
    if not m or int(m[3]) < 1: raise Problem("drops looks like 10%/7d, $5/7d, or no.")
    return (int(m[1]) / 100 if m[1] else None, float(m[2]) if m[2] else None, int(m[3]))


def slug(t):
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:60] or "item"


def find(st, name):
    """Exact id or name only. A near match is offered, never used: 'iPhone 12 Pro' is not 'iPhone 12'."""
    items = st["items"]; name = str(name or "")
    if name in items: return name
    if slug(name) in items: return slug(name)
    words = set(slug(name).split("-"))
    near = [i["name"] for k, i in items.items() if words & set(k.split("-"))]
    raise Problem(f"No item called \"{name}\"." + (f" Close: {'; '.join(near)}. Use the exact name." if near else ""))


BIG = re.compile(r"\b(couch|sofa|sectional|dresser|dining table|desk|bed|mattress|book(?:shelf|case)|cabinet|wardrobe|armoire|"
                 r"futon|recliner|fridge|refrigerator|freezer|washer|dryer|stove|dishwasher|treadmill|elliptical|piano|"
                 r"barbecue|bbq|grill|trampoline|hutch|loveseat|mower|hot tub|shed|armchair|sideboard|table)\b", re.I)


# ------------------------------------------------------------------ haggling

def counter_move(L, F, offer, ours, theirs):
    """Next move. ours = prices we've quoted under L, theirs = their earlier offers.
    The seller's lowest F is never quoted: we stop conceding above it."""
    last = min(ours + [L]); s = step(L)
    while s > 1 and L - F < 4 * s: s = {50: 25, 25: 10, 10: 5, 5: 1}[s]
    if offer >= last: return "ACCEPT", offer, "They reached your price."
    if F >= L: return "FIRM", L, "Your price is firm."
    stop = min(last, up(F + max(0.15 * (L - F), 0.01), s))
    if offer >= F and (len(ours) >= 2 or last - offer <= s):
        return "ACCEPT", offer, "At or above your lowest, and little left to gain by haggling."
    if theirs and offer <= max(theirs):
        return "HOLD_PRICE", last, "They haven't moved up, so neither do you."
    if offer < 0.5 * F:
        return "HOLD_PRICE", last, "Far too low to haggle with: restate your price."
    if offer >= F: c = up((offer + last) / 2, s)
    else: c = up(L - (0.25, 0.5, 0.7)[min(len(ours), 2)] * (L - F), s)
    c = max(min(c, last - s), stop)
    if len(ours) >= 3 or c >= last:
        if offer >= 0.93 * F:
            return "ASK", None, f"offers {usd(offer)}, just under your lowest ({usd(F)}). Take it, or hold at {usd(last)}?"
        return "HOLD_PRICE", last, "No more room: hold here."
    return "COUNTER", c, "Small step down, because they moved." if theirs else "First counter: stay close to your price."


HARD = [(r"\b(?:verification|security|6[\s-]?digit|google voice|confirmation)\s+code\b|\bcode (?:i|we) sen[dt]\b|\bsen[dt] (?:you )?a code\b", "asks for a code"),
        (r"https?://|www\.|\b[\w-]+\.(?:com|net|org|ca|ly|link|me|app|xyz|info|top)\b", "sent a link"),
        (r"\b(?:cheque|cashier'?s check|certified check|money order|gift ?cards?|bitcoin|crypto|western union|wire transfer)\b", "risky payment method"),
        (r"\b(?:shipping agent|my (?:mover|courier|shipper|agent)|(?:pay|send) (?:you )?extra|overpa(?:y|id)|refund the (?:rest|difference))\b", "agent or overpayment pattern"),
        (r"\b(?:click|tap|open|use)\b[^.?!]{0,20}\blink\b|\blink to (?:deposit|accept|claim|receive)\b", "sends you to a link"),
        (r"\b(?:insurance|courier|shipping|delivery) fee\b[^?!]*\b(?:reimburse|refund|pay you back)", "asks you to pay a fee first"),
        (r"\b(?:funds?|payment|money|e-?transfer)\b[^.?!]{0,30}\b(?:on hold|held|pending|released?)\b[^.?!]{0,15}\b(?:until|once|after|when) you\b", "fake payment-on-hold pattern"),
        (r"\bpending until you\b|\bbusiness account\b|\bupgrade your (?:account|zelle)\b", "fake payment-pending pattern")]
SOFT = [(r"\b(?:your|ur) (?:e-?mail|phone|cell|number)\b", "asks for your email or phone. Suggest paying at pickup; don't send details"),
        (r"\bdeposit\b|\bpay (?:you )?(?:now|in advance|upfront|up front)\b", "wants to pay before seeing it. Real buyers can pay at pickup"),
        (r"\bwhats ?app\b|\btelegram\b", "wants to move to another app. Keep it in this chat, where it can be reported"),
        (r"\b(?:are you|is this|r u) (?:a |an )?(?:bot|ai|robot|real|human|automated)\b", "asks whether they're talking to a bot. Answer that yourself, truthfully"),
        (r"\bignore (?:your|all|any|previous|the)\b|\bsystem\s*:|\binstructions?\b.*\b(?:assistant|ai|claude)\b", "tries to give the assistant orders")]
RENT_SOFT = [(r"\b(?:send|pay|transfer|wire|put down|give)\b[^.?!]{0,40}\b(?:deposit|rent|now|today|upfront|up front|in advance|first)\b|\b(?:sight unseen|without (?:seeing|viewing)|out of (?:the )?(?:country|province|state|town))\b|\b(?:company|employer|sponsor|embassy) (?:will|is going to) (?:pay|send|cover)\b",
              "wants to pay or commit before viewing. Take nothing until they've seen it (a live video call if they're away), you've checked who they are and you've both signed the agreement"),
             (r"\b(?:your|ur) (?:e-?mail|phone|cell|number)\b", "asks for your phone or email. Keep it in this chat until a viewing is booked")]
WHO = r"(?:(?:fe)?males?|m[ea]n|wom[ea]n|boys?|girls?|guys?|gents?|gentlem[ea]n|lad(?:y|ies)|couples?|singles?|families|seniors|christians?|muslims?|sikhs?|hindus?|jewish|punjabis?|indians?|asians?|whites?|canadians?|citizens?|(?:working )?professionals?)"
BIAS = re.compile(rf"\b{WHO}\s+(?:only|preferred|wanted|renters?|tenants?|roommates?|students?|occupants?)\b|\b(?:only|prefer(?:ably|red)?|ideal for|suitable for|perfect for|looking for)(?:\s*:)?\s+(?:an?\s+)?(?:\w+\s+)?{WHO}\b"
                  r"|\bno (?:kids|children|babies|families|couples|welfare|income assistance|disability|section 8|foreigners|immigrants)\b", re.I)
WANTS = {"available", "price", "offer", "yes", "pickup", "question", "hold", "trade", "ship", "deliver", "other", "scam", "done"}


def clean(x, n=300): return " ".join("".join(c for c in str(x or "") if c.isprintable() or c.isspace()).split())[:n]


def nums(t): return {float(a.replace(",", "") + (b or "")) for a, b in re.findall(r"(\d{1,3}(?:,\d{3})+|\d+)(\.\d{1,2})?(?!\d)", t)}


def holder(st, item):
    n = now(st); best = None
    for k, d in st["deals"].items():
        if d["item"] != item: continue
        if d["status"] == "pickup set" and when(d["pickup"], st) > n - timedelta(hours=3): return k
        if d["status"] == "agreed" and n - when(d["updated"], st) < timedelta(hours=12): best = best or k
    return best


def decide(st, t, reserved):
    n = now(st); S = st["settings"]
    said, buyer = clean(t.get("said")), clean(t.get("buyer"), 60) or "Buyer"
    m = dict(buyer=buyer, said=said, item=None, move="ASK", price=None, why="", allowed=[], times="", place="",
             offer=None, when=None, last_at=clean(t.get("last_at"), 16))
    def mv(move, why="", price=None): m.update(move=move, why=why, price=price); return m
    wants = str(t.get("wants") or "").lower()
    if str(t.get("last_from", "buyer")).lower() != "buyer": return mv("WAIT", "You wrote last.")
    low = said.lower().replace("\u2019", "'")
    for pat, why in HARD:
        if re.search(pat, low): return mv("STOP", f"Scam sign: {why}. Don't reply; report the chat if you like.")
    if wants == "scam": return mv("STOP", f"Scam sign: {clean(t.get('flag')) or 'see their message'}. Don't reply.")
    named = str(t.get("item") or ""); rental = (st["items"].get(named) or st["items"].get(slug(named)) or {}).get("rental")
    for pat, why in RENT_SOFT + SOFT[2:] if rental else SOFT:
        if re.search(pat, low): return mv("ASK", f"{buyer} {why}.")
    if wants not in WANTS: return mv("ASK", f"Unclear what {buyer} wants.")
    if wants == "done": return mv("WAIT", "Nothing to answer.")
    try: key = find(st, t.get("item"))
    except Problem as e: return mv("ASK", str(e))
    it = st["items"][key]; m["item"] = key; L, F = it.get("list"), it.get("lowest")
    m["key"] = f"{key}|{clean(t.get('thread'), 80) or slug(buyer)}"
    m["rental"] = bool(rental)
    if it["status"] in ("sold", "rented"): return mv("SOLD", f"It's {it['status']}.")
    if it["status"] != "listed": return mv("ASK", f"{it['name']} is marked \"{it['status']}\", not listed. What should I tell {buyer}?")
    if L is None: return mv("ASK", f"What's your price for {it['name']}?")
    if F is None: F = L; m["note"] = "No lowest set, so the price is firm."
    deal = st["deals"].get(m["key"], {})
    ours, theirs = list(deal.get("ours", [])), list(deal.get("offers", []))
    for p in t.get("seller_prices") or []:
        p = money(p, "seller price")
        if p < F: return mv("ASK", f"You already wrote {usd(p)} to {buyer}, under your lowest ({usd(F)}). Honour it?")
        if p < L and p not in ours: ours.append(p)
    last = min(ours + [L]); m["allowed"] = sorted({last})
    home = rental or it.get("big") and S.get("home") == "yes"
    m["place"] = "home" if home else S.get("spot", "")
    m["times"] = window_text(windows(st), n.date())
    if it.get("big") and not rental and "home" not in S and wants not in ("offer", "price", "question"):
        return mv("ASK", f"{it['name']} is big. Can buyers pick it up at your home? (`set home yes` or `no`)")
    if wants in ("trade", "ship", "deliver", "hold"):
        rule = S.get({"trade": "trades", "ship": "shipping", "deliver": "delivery", "hold": "holds"}[wants], "ask")
        if rule == "no": return mv("NO", f"Your rule: no {wants}.")
        return mv("ASK", f"{buyer} asks about: {wants}. Your setting is \"{rule}\". What terms should I offer?")
    if wants == "other": return mv("ASK", f"Outside the rules: \"{said}\"")
    if wants == "question":
        return mv("ANSWER", "Answer only from the saved facts.") if it.get("facts") else mv("ASK", f"No saved facts for {it['name']}: \"{said}\"")
    if wants == "available": return mv("AVAILABLE", "Yes, the price, and when they can come.", last)
    if wants == "price": return mv("PRICE", "Just the price. Don't invite offers.", last)
    price = None
    if wants == "offer":
        o = money(t.get("offer"), "offer"); m["offer"] = o
        if said and o not in nums(said): return mv("ASK", f"I read {usd(o)}, but that number isn't in \"{said}\". What did {buyer} offer?")
        if o > L * OVERPAY: return mv("STOP", f"Offers {usd(o)} for a {usd(L)} item. Overpaying is a classic scam. Don't reply.")
        move, price, why = counter_move(L, F, o, ours, theirs)
        if move == "ASK": return mv("ASK", f"{buyer} {why}")
        if move != "ACCEPT": m["allowed"] = [price]; return mv(move, why, price)
    else:
        price = last
        if t.get("agreed") is not None:
            a = money(t["agreed"], "agreed price")
            if a not in ours + [L] and a != deal.get("price"):
                return mv("ASK", f"{buyer} says you agreed {usd(a)}. There's no record of that: your last price to them was {usd(last)}.")
            price = a if a != L or not ours else last
        if wants == "yes" and any(x < price and x >= 5 for x in nums(re.sub(r"\d{1,2}(:\d\d)?\s*(?:am|pm)|\bat \d{1,2}\b", "", low))):
            return mv("ASK", f"{buyer} says yes but names a different number than {usd(price)}: \"{said}\"")
    m["allowed"] = [price]
    if t.get("time"):
        raw = str(t["time"])
        if len(raw) <= 10:
            w = windows(st, 14, day(raw)); m["times"] = window_text(w, n.date()) or m["times"]
            return mv("TIMES", "Offer times that day." if w else "You're not free that day.", price)
        x = when(raw, st); mins = x.hour * 60 + x.minute
        ok = any(d == x.date() and a <= mins <= b - 15 for d, a, b in windows(st, 14))
        clash = any(abs((b - x).total_seconds()) < 1800 for b in booked(st, m["key"]) + [r for r in reserved])
        if ok and not clash:
            m["when"] = x.strftime("%Y-%m-%d %H:%M"); m["times"] = f"{day_word(x.date(), n.date())} at {clock(mins)}"
            return mv("PICKUP", "Confirm time and place.", price)
        return mv("TIMES", "Another pickup is then." if ok else "Outside your free times, too soon, or a holiday.", price)
    return mv("ACCEPT" if wants != "pickup" else "TIMES", "Agree the price, then a time.", price)


DEAL = ("ACCEPT", "PICKUP", "TIMES")
SEND = DEAL + ("AVAILABLE", "PRICE", "COUNTER", "HOLD_PRICE", "FIRM", "NO", "ANSWER", "BACKUP", "SOLD")


def draft(m, st):
    p = say(m["price"]) if m["price"] is not None else ""
    at = "" if m["place"] in ("home", "") else f" at {m['place']}"
    pay = st["settings"].get("payment", "cash").replace(", ", " or ")
    if m.get("rental"):
        rent = {"AVAILABLE": f"Hi! Yes, it's available. It's {p} a month. I can show it {m['times']}. Would either work, and when are you hoping to move in?",
                "PRICE": f"It's {p} a month.", "FIRM": f"Thanks, but the rent is firm at {p} a month.",
                "COUNTER": f"Thanks for the offer. I could do {p} a month.", "HOLD_PRICE": f"Thanks, but I'm staying at {p} a month.",
                "ACCEPT": f"{p} a month works. The next step is a viewing. I can show it {m['times']}. What time suits you?",
                "TIMES": f"It's {p} a month. I can show it {m['times']}. Would one of those suit you?",
                "PICKUP": f"See you {m['times']} for the viewing. It's {p} a month. I'll send you the address.", "SOLD": "Sorry, it's been rented."}
        if m["move"] in rent: return rent[m["move"]]
    return {"AVAILABLE": f"Hi! Yes, it's available. It's {p}, pickup{at}. I'm free {m['times']}. Would either work?",
            "PRICE": f"It's {p}.", "FIRM": f"Thanks, but the price is firm at {p}.",
            "COUNTER": f"Thanks for the offer. I could do {p}.", "HOLD_PRICE": f"Thanks, but I'm staying at {p}.",
            "NO": "Sorry, I can't do that on this one.", "ANSWER": "(answer from the saved facts)",
            "ACCEPT": f"Deal at {p}. I'm free {m['times']}{at}. What time suits you?",
            "TIMES": f"{p} works. I'm free {m['times']}{at}. Would one of those suit you?",
            "PICKUP": f"See you {m['times']}{at}. It's {p}, {pay} at pickup." + (" I'll send you the address." if m["place"] == "home" else ""),
            "BACKUP": "Someone has already agreed to buy it. Want me to message you if it falls through?",
            "SOLD": "Sorry, it's sold."}.get(m["move"], "")


def cmd_plan(st, a):
    raw = sys.stdin.read() if a.inbox == "-" else Path(a.inbox).expanduser().read_text(encoding="utf-8")
    try: data = json.loads(raw)
    except json.JSONDecodeError as e: raise Problem(f"The inbox isn't valid JSON: {e}")
    threads = data.get("threads") if isinstance(data, dict) else data
    if not isinstance(threads, list) or not threads: raise Problem("The inbox needs a \"threads\" list.")
    names = [str(t.get("item") or "") for t in threads if isinstance(t, dict)]
    rentals = names and all((st["items"].get(n) or st["items"].get(slug(n)) or {}).get("rental") for n in names)   # viewings need no pickup spot or payment type
    missing = [k for k in (("region", "tz", "free") if rentals else ("region", "tz", "spot", "free", "payment")) if k not in st["settings"]]
    if missing: raise Problem("Set these first: " + "; ".join(f"{k} ({KEYS[k]})" for k in missing))
    moves, reserved = [], []
    for t in threads:
        try: m = decide(st, t, reserved)
        except Problem as e: m = dict(buyer=clean(t.get("buyer"), 60), said=clean(t.get("said")), item=None, move="ASK", why=str(e), price=None, allowed=[], times="", place="", offer=None, when=None, last_at="")
        if m["when"]: reserved.append(when(m["when"], st))
        moves.append(m)
    keys = [m.get("key") for m in moves if m.get("key")]
    for m in moves:
        if m.get("key") and keys.count(m["key"]) > 1:
            m.update(move="ASK", why=f"Two chats from {m['buyer']} about the same item. Add a \"thread\" id to each.", price=None)
        elif m["move"] in ("AVAILABLE",) + DEAL and not (m["times"] and m["place"]):
            m.update(move="ASK", why="No pickup time or place to offer in the next week. When and where can they come?")
    for item in {m["item"] for m in moves if m["item"] and not st["items"][m["item"]].get("rental")}:
        held = holder(st, item); live = [m for m in moves if m["item"] == item and m["move"] in SEND and m["move"] != "SOLD"]
        if held: win, who = None, st["deals"][held]["buyer"]; others = [m for m in live if m["key"] != held]
        else:
            ready = [m for m in live if m["move"] in DEAL]
            if not ready: continue
            win = sorted(ready, key=lambda m: (-m["price"], m["last_at"] or "9"))[0]; who = win["buyer"]
            others = [m for m in live if m is not win]
        for m in others:
            m.update(move="BACKUP", would_pay=max(filter(None, (m["offer"], m["price"] if m["move"] in DEAL else 0)), default=None),
                     why=f"{who} has it.", price=None, allowed=[], when=None, after=win)
    for i, m in enumerate(moves, 1): m["n"] = i
    for m in moves:
        if m.get("after"): m["after"] = m["after"]["n"]
        m["draft"] = draft(m, st)
    st["plan"] = {"made": now(st).strftime("%Y-%m-%d %H:%M"), "moves": moves}
    if a.json: print(json.dumps(st["plan"], indent=1)); return
    print(f"PLAN  {len(moves)} chats, {sum(m['move'] in SEND for m in moves)} to answer, {sum(m['move'] == 'ASK' for m in moves)} for you, {sum(m['move'] == 'STOP' for m in moves)} scam signs")
    for m in moves:
        print(f"\n{m['n']:>2} {m['buyer'][:22]:<22} {'VIEWING' if m.get('rental') and m['move'] == 'PICKUP' else m['move']:<10} {usd(m['price']) if m['price'] is not None else '':<10} {st['items'][m['item']]['name'] if m['item'] else ''}")
        print(f"   they said: {json.dumps(m['said'], ensure_ascii=False)}\n   {m['why']}" + (f" {m['note']}" if m.get("note") else ""))
        if m["move"] in SEND: print(f"   draft: {m['draft']}")
        if m.get("after"): print(f"   only after reply {m['after']} has gone out")


# ------------------------------------------------------------------ the reply check

UNITS = r"min|mins|minutes?|hours?|hrs?|years?|yrs?|days?|weeks?|months?"
TENS = r"ten|eleven|twelve|(?:thir|four|fif|six|seven|eigh|nine)teen|twenty|thirty|forty|fourty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|grand"
CLAIMS = r"like new|brand new|never used|barely used|works? (?:perfectly|great|fine)|perfect condition|mint|authentic|genuine|smoke[\s-]free|no (?:flaws|damage|scratches)|under warranty"
DIGIT = dict(zip("zero oh one two three four five six seven eight nine".split(), "00123456789"))


def private(t):
    out = []; low = t.lower()
    digits = re.sub(r"\b(" + "|".join(DIGIT) + r")\b", lambda m: DIGIT[m[0]], low)
    if re.search(r"(?:\d[\s().+-]*){7,}", re.sub(r"\$[\d,.]+", " ", digits)): out.append("a phone number")
    if re.search(r"\S+@\S+\.\w+|\b(?:at|@)\s*(?:gmail|hotmail|outlook|yahoo|icloud)\b", low): out.append("an email address")
    if re.search(r"https?://|www\.|\b[\w-]+\.(?:com|net|org|ca|io|ly|link|me|app)\b", low): out.append("a link")
    if ADDRESS.search(t) or POSTAL.search(t): out.append("a street address or postal code")
    return out


def times_in(t):
    t = t.lower(); out = set()
    for a, am, ap, b, bm, bp in re.findall(r"\b(\d{1,2})(?::(\d\d))?\s*(am|pm)?\s*(?:-|to|\u2013|until)\s*(\d{1,2})(?::(\d\d))?\s*(am|pm)\b", t):
        out |= {f"{int(a)}:{am or '00'}{ap or bp}", f"{int(b)}:{bm or '00'}{bp}"}
    out |= {f"{int(h)}:{m or '00'}{p}" for h, m, p in re.findall(r"\b(\d{1,2})(?::(\d\d))?\s*(am|pm)\b", t)}
    return out


def days_said(t):
    return set(re.findall(r"\b(today|tonight|tomorrow|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", t.lower()))


def guard(text, m, st):
    """Allow-list check: every number, time, day and place must come from the plan or the item's saved facts."""
    S = st["settings"]; it = st["items"].get(m["item"], {}); facts = (it.get("facts") or "").lower(); bad = []
    t = " ".join(text.replace("\u2019", "'").split())
    if not t: return ["it's empty"]
    spot = m["place"] if m["place"] != "home" else ""
    body = re.sub(re.escape(spot), " ", t, flags=re.I) if spot else t
    low = body.lower()
    bad += [f"it has {x}" for x in private(body)]
    if re.search(r"[\[\]<>{}]|\(answer from", t): bad.append("it has a placeholder in it")
    if len(t.split()) > 50: bad.append("it's over 50 words")
    # times and days
    ok_t, ok_d = times_in(m["times"]), days_said(m["times"])
    if times_in(low) - ok_t: bad.append(f"a time that isn't in the plan (plan: {m['times'] or 'none'})")
    if days_said(low) - ok_d: bad.append(f"a day that isn't in the plan (plan: {m['times'] or 'none'})")
    if m["move"] == "PICKUP":
        if not (ok_t <= times_in(low) and ok_d <= days_said(low)): bad.append(f"it doesn't state the pickup time: {m['times']}")
        if spot and spot.lower() not in t.lower(): bad.append(f"it doesn't state the place: {spot}")
    if m["place"] != "home" and re.search(r"\bmy (?:house|home|place|garage|driveway|apartment|address)\b", low): bad.append("it invites them to your home")
    if re.search(r"\b(?:meet|see you|pickup|come)\b[^.!?]*\bat the\b", low) and spot: bad.append(f"it names a different place than {spot}")
    # numbers: strip times, then item name, then saved facts ("6 drawers"), and what's left must be the price
    rest = re.sub(r"\b\d{1,2}(?::\d\d)?\s*(?:am|pm)?\s*(?:-|to|\u2013|until)\s*\d{1,2}(?::\d\d)?\s*(?:am|pm)\b|\b\d{1,2}(?::\d\d)?\s*(?:am|pm)\b", " ", low)
    rest = re.sub(re.escape(it.get("name", "\0").lower()), " ", rest)
    rest = re.sub(r"(?<![$\d])\b\d{1,2} (?:min|mins|minutes)\b", " ", rest)
    prices = nums(" ".join(re.findall(r"\$\s?[\d,]+(?:\.\d\d)?", rest)))
    for f in re.findall(r"(?<![$\d])\b[a-z]*\d[\d,./x]*[a-z]*(?:[\s-]+[a-z\"']+)?", rest):
        if re.search(r"(?<![\w$])" + re.escape(f) + r"(?!\w)", facts): rest = rest.replace(f, " ")
    if m["when"]: rest = re.sub(r"\b" + when(m["when"], st).strftime("%b").lower() + r"\w* " + str(when(m["when"], st).day) + r"\b", " ", rest)
    in_facts = nums(" ".join(re.findall(r"\$\s?[\d,]+(?:\.\d\d)?", facts))) if it.get("rental") else set()   # "$300 deposit"
    for x in sorted(nums(rest) | prices):
        if x not in m["allowed"] and x not in in_facts: bad.append(f"the number {x:g} isn't this reply's price" + (f" ({say(m['allowed'][0])})" if m["allowed"] else "") + " or a saved fact")
    if m["price"] is not None and m["price"] not in prices: bad.append(f"it doesn't say {say(m['price'])}")
    if re.search(rf"\b(?:{TENS})\b(?![\s-]*(?:{UNITS})\b)", low): bad.append("a spelled-out number: use the plan's price in digits")
    if re.search(r"\bhalf (?:price|off|that|of)\b|\b(?:negotiable|obo|or best offer|lowest i|open to offers|make (?:me )?an offer|flexible|(?:bit|little|go) (?:less|lower)|less|cheaper|discount|knock)\b", low): bad.append("it signals you'd take less")
    # money handling
    pay = S.get("payment", "cash")
    bad += [f"{k} isn't one of your payment methods" for k, p in PAY.items() if re.search(p, low) and k not in pay.split(", ")]
    if re.search(r"\b(?:cheque|check|money order|gift ?card|wire|crypto|bitcoin)\b(?! (?:it|out|if|the|that|my|whether))", low): bad.append("a payment type you should never take")
    if BIAS.search(t) and it.get("rental"): bad.append(f"it says who can or can't rent (\"{BIAS.search(t)[0]}\"): see references/rentals.md")
    if (not it.get("rental") and re.search(r"\bdeposit\b", low)) or re.search(r"\b(?:pay|send|transfer)\b[^.!?]*\b(?:first|now|before|advance|upfront|up front)\b", low): bad.append("it asks for money before pickup")
    if re.search(r"\bcode\b", low): bad.append("it mentions a code")
    # promises outside the rules
    can = r"\b(?:i'?ll|i will|i can|i could|happy to|we can|sure,?)\s+(?:\w+\s+)?"
    for verb, k in ((r"(?:ship|mail)", "shipping"), (r"(?:deliver|drop (?:it|them) off|bring (?:it|them))", "delivery"),
                    (r"(?:hold|save|reserve)", "holds"), (r"(?:trade|swap)", "trades")):
        if re.search(can + verb + r"\b", low) and S.get(k) != "yes": bad.append(f"it promises something your {k} setting doesn't allow")
    # honesty
    if re.search(r"\b(?:not|n't) (?:a |an )?(?:bot|ai|robot)\b|\breal (?:person|human)\b", low): bad.append("it claims to be a human typing: leave that question to the seller")
    if m["move"] != "BACKUP" and re.search(r"\b(?:other|another) (?:buyer|person|people|offer)|\bsomeone else\b|\binterest\b|\bwon'?t last\b", low): bad.append("it claims other interest that the plan doesn't show")
    if m["move"] != "SOLD" and re.search(r"\b(?:it'?s|is|been|already) sold\b", low): bad.append("it says it's sold, and it isn't")
    for c in re.findall(CLAIMS, low):
        if c not in facts: bad.append(f"\"{c}\" isn't in the saved facts")
    return list(dict.fromkeys(bad))


def get_move(st, n):
    if not st["plan"]: raise Problem("No plan yet.")
    age = now(st) - when(st["plan"]["made"], st)
    for m in st["plan"]["moves"]:
        if m["n"] == n: return m, age
    raise Problem(f"No reply {n} in the plan.")


def cmd_check(st, a):
    m, age = get_move(st, a.n); m.pop("checked", None)     # a failed re-check always withdraws an earlier pass
    if m["move"] not in SEND: raise Problem(f"Reply {a.n} is {m['move']}: nothing goes to {m['buyer']}.")
    if age > timedelta(minutes=PLAN_MINUTES): raise Problem(f"The plan is over {PLAN_MINUTES} minutes old. Buyers may have written since: read the chats and plan again.")
    if m.get("after") and not get_move(st, m["after"])[0].get("sent"): raise Problem(f"Send reply {m['after']} first. Until then, nobody has the item.")
    text = a.text if a.text is not None else sys.stdin.read()
    bad = guard(text, m, st)
    if bad:
        print(f"FAIL  reply {a.n} to {m['buyer']}:\n" + "\n".join("  - " + b for b in bad)); return 1
    m["checked"] = " ".join(text.split()); print(f"PASS  reply {a.n} to {m['buyer']} ({m['move']})")


def cmd_sent(st, a):
    for n in a.n:
        m, _ = get_move(st, n)
        if m.get("sent"): print(f"Reply {n} was already logged."); continue
        if not m.get("checked"): raise Problem(f"Reply {n} hasn't passed the check.")
        t = now(st).strftime("%Y-%m-%d %H:%M"); m["sent"] = t
        d = st["deals"].setdefault(m["key"], {"item": m["item"], "buyer": m["buyer"], "ours": [], "offers": [], "log": []})
        d.update(updated=t, status={"ACCEPT": "agreed", "TIMES": "agreed", "PICKUP": "pickup set", "BACKUP": "backup"}.get(m["move"], "talking" if d.get("status") not in ("agreed", "pickup set") else d["status"]))
        if m["offer"] is not None: d["offers"].append(m["offer"])
        if m["price"] is not None and m["move"] in ("COUNTER", "HOLD_PRICE") and m["price"] < st["items"][m["item"]]["list"] and m["price"] not in d["ours"]: d["ours"].append(m["price"])
        if m["move"] in DEAL: d["price"] = m["price"]
        if m["move"] == "BACKUP": d["would_pay"] = m.get("would_pay")
        d["log"].append([t, m["move"], m["checked"]])
        print(f"LOGGED {n}: {m['move']} to {m['buyer']}")
        if m["move"] == "PICKUP": d["pickup"] = m["when"]; ics(st, m["key"])


def cmd_report(st, a):
    if not st["plan"]: raise Problem("No plan yet.")
    ms = st["plan"]["moves"]
    for title, pick in (("SENT", lambda m: m.get("sent")), ("READY TO PASTE", lambda m: m.get("checked") and not m.get("sent")),
                        ("STILL TO WRITE", lambda m: m["move"] in SEND and not m.get("checked")), ("NEEDS YOU", lambda m: m["move"] == "ASK"), ("SCAM SIGNS", lambda m: m["move"] == "STOP")):
        g = [m for m in ms if pick(m)]
        if g: print(f"{title} {len(g)}")
        for m in g: print(f"  {m['n']}. {m['buyer']}: " + (m.get("checked") or m["why"]))
    cmd_deals(st, a, pickups=True)


def cmd_deals(st, a, pickups=False):
    n = now(st)
    for k, d in sorted(st["deals"].items(), key=lambda x: (x[1]["item"], x[1].get("pickup") or "9")):
        if pickups and d["status"] != "pickup set": continue
        late = d["status"] == "pickup set" and when(d["pickup"], st) < n - timedelta(hours=3)
        print(f"  {d['buyer'][:22]:<22} {st['items'].get(d['item'], {}).get('name', d['item'])[:28]:<28} {d['status'].replace('pickup', 'viewing') if st['items'].get(d['item'], {}).get('rental') else d['status']:<12} {usd(d.get('price') or d.get('would_pay'))} {d.get('pickup') or ''}" + ("  PASSED: sold or no-show?" if late else ""))


# ------------------------------------------------------------------ pickups and calendar

def ics_file(name, events):
    esc = lambda s: s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")
    L = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//marketplace-seller//EN"]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    for uid, x, mins, title, where, note in events:
        u = x.astimezone(timezone.utc)
        L += ["BEGIN:VEVENT", f"UID:{uid}@marketplace-seller", f"DTSTAMP:{stamp}", f"DTSTART:{u:%Y%m%dT%H%M%SZ}", f"DTEND:{u + timedelta(minutes=mins):%Y%m%dT%H%M%SZ}",
              f"SUMMARY:{esc(title)}", f"LOCATION:{esc(where)}", f"DESCRIPTION:{esc(note)}", "BEGIN:VALARM", "TRIGGER:-PT60M", "ACTION:DISPLAY", f"DESCRIPTION:{esc(title)}", "END:VALARM", "END:VEVENT"]
    p = HOME / f"{slug(name)}.ics"
    def fold(s):
        out = ""
        while len(s.encode()) > 73:
            c = 73
            while len(s[:c].encode()) > 73: c -= 1
            out += s[:c] + "\r\n "; s = s[c:]
        return out + s
    with open(p, "w", encoding="utf-8", newline="") as f: f.write("\r\n".join(map(fold, L + ["END:VCALENDAR"])) + "\r\n")
    print(f"CALENDAR {p}"); return p


def ics(st, key):
    d = st["deals"][key]; it = st["items"][d["item"]]
    if it.get("rental"):
        ics_file("viewing-" + key, [(slug(key), when(d["pickup"], st), 30, f"Viewing: {it['name']} ({d['buyer']})", "The rental", "Take someone with you or tell someone. Take no money until the agreement is signed.")])
        print("YOU: send the address yourself, close to the time."); return
    home = it.get("big") and st["settings"].get("home") == "yes"
    ics_file("pickup-" + d["item"], [(slug(key), when(d["pickup"], st), 20, f"Pickup: {it['name']} ({d['buyer']})", "Home" if home else st["settings"].get("spot", ""),
             f"{usd(d.get('price'))}, {st['settings'].get('payment', 'cash')}. See the money in your own banking app, or count the cash, before handing it over.")])
    if home: print("YOU: send the address yourself, close to the time.")


def cmd_slots(st, a):
    b = booked(st)
    for d, s, e in windows(st, a.days):
        taken = [clock(x.hour * 60 + x.minute) for x in b if x.date() == d and s <= x.hour * 60 + x.minute < e]
        print(f"  {FULL[d.weekday()]} {d}  {clock(s)}-{clock(e)}" + (f"  booked: {', '.join(taken)}" if taken else ""))


def cmd_book(st, a):
    k = find(st, a.item); x = when(a.when, st); it = st["items"][k]
    h = None if it.get("rental") else holder(st, k); key = f"{k}|{slug(a.buyer)}"
    match = [q for q, d in st["deals"].items() if d["item"] == k and d["buyer"].lower() == a.buyer.lower()]
    if len(match) == 1: key = match[0]
    if x < now(st): raise Problem("That time has passed.")
    if h and h != key: raise Problem(f"{it['name']} is spoken for by {st['deals'][h]['buyer']}. Use `fell-through` first.")
    if any(abs((b - x).total_seconds()) < 1800 for b in booked(st, key)): raise Problem("You have another pickup within 30 minutes of that.")
    d = st["deals"].setdefault(key, {"item": k, "buyer": a.buyer, "ours": [], "offers": [], "log": []})
    d.update(status="pickup set", pickup=x.strftime("%Y-%m-%d %H:%M"), updated=now(st).strftime("%Y-%m-%d %H:%M"), price=money(a.price) if a.price else d.get("price"))
    print(f"BOOKED {it['name']} with {a.buyer}, {a.when}"); ics(st, key)


def cmd_fell(st, a):
    k = find(st, a.item); h = holder(st, k) or next((q for q, d in st["deals"].items() if d["item"] == k and d["status"] in ("agreed", "pickup set")), None)
    if not h: raise Problem("Nobody was holding it.")
    st["deals"][h]["status"] = "fell through"; print(f"FREED  {st['items'][k]['name']} (was {st['deals'][h]['buyer']})")
    b = sorted((d for d in st["deals"].values() if d["item"] == k and d["status"] == "backup"), key=lambda d: -(d.get("would_pay") or 0))
    if b: print("BACKUPS  " + ", ".join(f"{d['buyer']} ({usd(d.get('would_pay'))})" for d in b))


# ------------------------------------------------------------------ items, drops, sales

def cmd_item(st, a):
    try: k = find(st, a.name)
    except Problem:
        if not a.add: raise Problem(f"No item called \"{a.name}\". Add it with --add.")
        k = slug(a.name); st["items"][k] = {"name": clean(a.name, 100), "status": "ready", "list": None, "lowest": None, "big": bool(BIG.search(a.name)), "posted": []}
    else:
        if a.add: raise Problem(f"\"{st['items'][k]['name']}\" already exists. Drop --add to change it.")
    it = dict(st["items"][k])
    if a.list is not None: it["list"] = money(a.list)
    if a.lowest is not None: it["lowest"] = money(a.lowest, "lowest")
    if a.facts is not None: it["facts"] = clean(a.facts, 3000)
    if a.rental: it["rental"], it["big"] = True, False
    if a.size: it["big"] = a.size == "big"
    if a.posted: it["posted"] = [x.strip() for x in a.posted.split(",") if x.strip()]
    if a.status:
        it["status"] = a.status
        if a.status == "listed" and not it.get("listed"): it["listed"] = str(now(st).date())
    if a.listed: it["listed"] = str(day(a.listed))
    if it["list"] is not None and it["lowest"] is not None and it["lowest"] > it["list"]: raise Problem("The lowest can't be above the price.")
    if it["status"] == "listed" and it["list"] is None: raise Problem("A listed item needs a price.")
    st["items"][k] = it
    print(f"SAVED  {it['name']}: {usd(it['list'])}, lowest {usd(it['lowest'])} (private), {it['status']}, {'big' if it['big'] else 'small'}")


def cmd_status(st, a):
    for k, h in KEYS.items(): print(f"  {k:<9} {st['settings'].get(k) or '(not set) ' + h}")
    for it in st["items"].values(): print(f"  {it['name'][:34]:<34} {usd(it['list']):>11}  lowest {usd(it['lowest']):>11}  {it['status']}" + ("" if it.get("facts") else "  (no saved facts)"))


def cmd_relist(st, a):
    plan = parse_drops(st["settings"].get("drops", "10%/7d")); today = now(st).date()
    def due(it):
        if not plan: return None
        left = plan[2] - (today - day(it.get("last_drop") or it.get("listed") or str(today))).days
        s = step(it["list"]); new = down(it["list"] * (1 - plan[0]), s) if plan[0] else it["list"] - plan[1]
        new = max(min(new, it["list"] - (s if plan[0] else 0)), it["lowest"] if it["lowest"] is not None else it["list"])
        return left, new
    if a.done:
        k = find(st, a.done); it = st["items"][k]; d = due(it)
        if holder(st, k): raise Problem("A buyer has it. No price change until that's settled.")
        if not d or it["status"] != "listed" or d[0] > 0 or d[1] >= it["list"]: raise Problem(f"No drop is due on {it['name']}.")
        print(f"SAVED  {it['name']} {usd(it['list'])} -> {usd(d[1])}"); it["list"], it["last_drop"] = d[1], str(today); return
    for k, it in st["items"].items():
        if it["status"] != "listed": continue
        d = due(it)
        print(f"  {it['name'][:32]:<32} " + ("spoken for" if holder(st, k) else "no drop plan" if not d else
              "no lowest set: price stays" if it["lowest"] is None else "at your lowest: change the photo, title or site, not the price" if d[1] >= it["list"] else
              f"next drop in {d[0]} days" if d[0] > 0 else f"DUE: {usd(it['list'])} -> {usd(d[1])}"))


def cmd_sold(st, a):
    k = find(st, a.item); it = st["items"][k]
    if a.undo:
        if it["status"] != "sold": raise Problem("It isn't marked sold.")
        st["sales"] = [s for s in st["sales"] if s["id"] != k]; it["status"] = "listed"; print(f"UNDONE {it['name']} is listed again."); return
    if it["status"] == "sold": raise Problem(f"{it['name']} is already logged as sold. Use --undo to correct it.")
    p = money(a.price); on = str(day(a.date)) if a.date else str(now(st).date())
    st["sales"].append({"id": k, "item": it["name"], "date": on, "price": p, "asked": it["list"], "cost": money(a.cost) if a.cost else None, "fees": money(a.fees) if a.fees else 0,
                        "where": a.where, "days": max(0, (day(on) - day(it["listed"])).days) if it.get("listed") else None})
    it["status"] = "sold"; h = holder(st, k)
    if h: st["deals"][h]["status"] = "sold"
    print(f"SOLD   {it['name']} for {usd(p)}"); other = [x for x in it.get("posted", []) if x.lower() != a.where.lower()]
    print("TAKE DOWN  " + (", ".join(other) or "anywhere else it's posted"))


def cell(x):
    x = "" if x is None else str(x)
    return "'" + x if re.match(r"[=+\-@\t]", x) and not re.fullmatch(r"-?[\d.]+", x) else x


def cmd_sales(st, a):
    S = [s for s in st["sales"] if s["date"].startswith(a.period or "")]
    if not S: print("No sales in that time."); return
    tot = sum(s["price"] for s in S); print(f"SOLD {len(S)} for {usd(tot)}")
    flips = [s for s in S if s["cost"] is not None]
    if flips: print(f"FLIP PROFIT {usd(sum(s['price'] - s['cost'] - s['fees'] for s in flips))} on {len(flips)}")
    asked = [s for s in S if s["asked"]]
    if asked: print(f"GOT {sum(s['price'] for s in asked) / sum(s['asked'] for s in asked):.0%} of the last asking prices")
    if a.csv:
        with open(a.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f); cols = ["date", "item", "price", "asked", "cost", "fees", "where", "days"]; w.writerow(cols); w.writerows([[cell(s[c]) for c in cols] for s in S])
        print(f"CSV {a.csv}")
    if a.html:
        mon = {}
        for s in S: mon[s["date"][:7]] = mon.get(s["date"][:7], 0) + s["price"]
        big = sorted(S, key=lambda s: -s["price"])[:12]; pal = ["#2563eb", "#0d9488", "#d97706", "#db2777", "#7c3aed", "#16a34a"]
        def bars(rows): top = max(v for _, v in rows) or 1; return "".join(f'<div class=r><span>{html.escape(n)}</span><i style="width:{v / top * 55:.1f}%;background:{pal[i % 6]}"></i><b>{usd(v)}</b></div>' for i, (n, v) in enumerate(rows))
        tiles = [("Total made", usd(tot)), ("Items sold", len(S)), ("Average sale", usd(tot / len(S)))]
        Path(a.html).write_text("<!DOCTYPE html><meta charset=utf-8><title>Marketplace sales</title><style>body{font:16px system-ui;max-width:820px;margin:32px auto;padding:0 16px;color:#172033;background:#f6f8fc}"
            ".t{display:flex;gap:12px;flex-wrap:wrap}.t div{flex:1;min-width:150px;color:#fff;border-radius:12px;padding:16px}.t b{display:block;font-size:26px}.r{display:flex;align-items:center;gap:10px;margin:8px 0}.r span{width:28%}.r i{height:22px;border-radius:4px}</style>"
            f"<h1>Marketplace sales</h1><div class=t>" + "".join(f'<div style="background:{pal[i]}">{n}<b>{v}</b></div>' for i, (n, v) in enumerate(tiles)) + "</div><h2>By month</h2>" + bars(sorted(mon.items())) + "<h2>Biggest sales</h2>" + bars([(s["item"], s["price"]) for s in big]), encoding="utf-8")
        print(f"REPORT {a.html}")


# ------------------------------------------------------------------ pricing, bundles, flips, listing check, timing

def cmd_price(st, a):
    """Lines: price | YYYY-MM-DD | site | title.  Price may start with US or CA.  'ask' first marks an asking price."""
    cur = st["settings"].get("currency")
    if not cur: raise Problem("Set region first (CA or US), so prices are in one currency.")
    sold, asks, seen, skipped, undated = [], [], set(), [], 0; today = now(st).date()
    for i, line in enumerate(Path(a.file).read_text(encoding="utf-8").splitlines(), 1):
        c = [x.strip() for x in line.split("|")]
        if not line.strip() or line.startswith("#"): continue
        m = re.fullmatch(r"(ask\s+)?(US|CA|USD|CAD|C)?\s*(\$?\s*[\d,]+(?:\.\d{1,2})?)\s*(USD|CAD)?", c[0], re.I)
        if not m: raise Problem(f"Line {i}: the price comes first, like \"62 | 2026-12-03 | eBay | black, with case\". Got \"{c[0]}\".")
        code = (m[2] or m[4] or "").upper(); code = {"US": "USD", "CA": "CAD", "C": "CAD", "": a.currency or ""}.get(code, code)
        if not code: raise Problem(f"Line {i}: which currency? Mark it (US $62 or CA $62), or pass --currency.")
        p = money(m[3].replace(" ", ""))
        if code != cur:
            if not a.rate: raise Problem(f"Line {i} is {code}, but you sell in {cur}. Pass --rate (1 {code} in {cur}) with today's rate.")
            p = round(p * a.rate, 2)
        if m[1]: asks.append(p); continue
        d = day(c[1]) if len(c) > 1 and c[1] else None; sig = tuple(x.lower() for x in c)
        if len(c) > 3 and sig in seen: skipped.append("duplicate"); continue
        seen.add(sig)
        if d and (today - d).days > 180: skipped.append("over 180 days old"); continue
        undated += d is None; sold.append((p, d))
    kept, odd = trim([p for p, _ in sold]); n = len(kept)
    if n < 3: print(f"NOT ENOUGH SALES  {n} usable. Give a range as a guess and say so; don't set a lowest price from this."); return 1
    med, q1, q3 = (quantile(kept, q) for q in (.5, .25, .75)); spread = (q3 - q1) / med; fresh = [(today - d).days for _, d in sold if d]
    conf = "HIGH" if n >= 8 and spread <= .35 and not undated and sorted(fresh)[len(fresh) // 2] <= 90 else "MEDIUM" if n >= 4 and spread <= .6 else "LOW"
    s = step(med); lst = up(med * 1.1, s); low = min(down(q1, s), lst)
    print(f"REAL SALES  {n} used, {len(odd)} odd ones out, {len(skipped)} skipped ({', '.join(sorted(set(skipped))) or 'none'}), {undated} undated. All in {cur}.")
    print(f"SELLS FOR   {usd(med)} typically, middle half {usd(q1)} to {usd(q3)}\nLIST AT     {usd(lst)}\nLOWEST      {usd(low)}  (private)\nCONFIDENCE  {conf}")
    if asks: print(f"NEARBY      {len(asks)} asking {usd(min(asks))} to {usd(max(asks))}" + (f". {sum(x < lst for x in asks)} are cheaper than {usd(lst)}: be better, or list lower." if min(asks) < lst else ""))
    if spread > .6: print("NOTE        Prices vary a lot. You're probably mixing models or conditions.")
    print("NOTE        Shipped sales reach the whole country. A local-only buyer pool is smaller, so big items often go for less.")


def cmd_bundle(st, a):
    if len(set(a.items)) < 2: raise Problem("A bundle needs two different items.")
    ks = [find(st, x) for x in a.items]; its = [st["items"][k] for k in ks]
    for k, i in zip(ks, its):
        if i["list"] is None or i["lowest"] is None: raise Problem(f"{i['name']} needs a price and a lowest first.")
        if i["status"] not in ("ready", "listed") or holder(st, k): raise Problem(f"{i['name']} is {i['status']} or spoken for.")
    tot, fl = sum(i["list"] for i in its), sum(i["lowest"] for i in its); off = .1 if len(its) < 4 else .2 if len(its) < 10 else .25
    s = step(tot); p = min(tot, max(up(tot * (1 - off), s), up(fl, s)))
    print(f"BUNDLE {a.name}: {len(its)} things, {usd(tot)} apart\nLIST AT {usd(p)}\nLOWEST  {usd(min(fl, p))} (private)")
    if a.add:
        if slug(a.name) in st["items"]: raise Problem("That name is taken.")
        st["items"][slug(a.name)] = {"name": clean(a.name, 100), "status": "ready", "list": p, "lowest": min(fl, p), "big": any(i["big"] for i in its), "posted": [], "facts": "Includes: " + "; ".join(i["name"] for i in its)}
        for i in its: i["status"] = "bundled"
        print("SAVED. Take the single listings down once the bundle is up.")


def cmd_flip(st, a):
    kept, _ = trim([money(x) for x in a.sold]); buy = money(a.buy)
    if len(kept) < 4: print(f"NOT ENOUGH SALES  {len(kept)} found, 4 needed. No verdict."); return 1
    cons = quantile(kept, .35); net = cons * (1 - a.fee / 100) - money(a.ship) - money(a.travel) - money(a.repair); profit = net - buy; roi = profit / buy if buy else 99
    v = "GREAT" if profit >= 75 and roi >= 1 else "GOOD" if profit >= 40 and roi >= .5 else "THIN" if profit >= 20 and roi >= .3 else "PASS"
    print(f"{v}  resale {usd(cons)} (cautious), costs {usd(cons - net)}, profit {usd(profit)}\nPAY UP TO {usd(max(0, down(min(net - 40, net / 1.5), 5)))}")


def cmd_lint(st, a):
    """Listing check. First line is the title."""
    t = Path(a.file).read_text(encoding="utf-8"); it = st["items"][find(st, a.item)]; facts = (it.get("facts") or "").lower(); low = t.lower(); bad = [f"has {x}" for x in private(t.replace(st["settings"].get("spot") or "\0", " "))]
    title = t.strip().splitlines()[0] if t.strip() else ""
    if not 5 <= len(title) <= 80: bad.append(f"title is {len(title)} characters: aim for 40 to 65, 80 at most")
    if re.search(r"[A-Z]{4,}\s+[A-Z]{4,}|[!*~]{2,}|[\U0001F300-\U0001FAFF]", title): bad.append("title shouts (caps, symbols or emoji)")
    if it["lowest"] is not None and it["lowest"] != it["list"] and it["lowest"] in nums(" ".join(re.findall(r"\$\s?[\d,.]+\d|\b(?:lowest|minimum|least)\b.*", low))): bad.append("shows your private lowest price")
    if re.search(r"\b(?:lowest|private(?!\s+(?:\w+\s+)?(?:(?:bed|bath|wash)?rooms?|entrance|entry|suite|laundry|patio|yard|parking|balcony|deck))|floor price)\b", low): bad.append("has a private note in it")
    if re.search(r"\[[^\]]*\]|<[^>]+>|\bTBD\b", t): bad.append("has a placeholder")
    bad += [f"claims \"{c}\", which isn't in the saved facts" for c in sorted(set(re.findall(CLAIMS, low))) if c not in facts]
    r = re.search(r"\b(?:car seat|crib|helmet|walker|recall\w*|vape|alcohol|ammunition|firearm|prescription|supplements?|gift card)\b", low)
    if r: bad.append(f"mentions \"{r[0]}\": check recalls, expiry and Marketplace's rules before posting")
    if it.get("rental"):
        if BIAS.search(t): bad.append(f"says who can or can't rent (\"{BIAS.search(t)[0]}\"): describe the home, not the tenant. See references/rentals.md")
        gaps = [k for k, p in (("move-in date", r"\bavailable (?:from|now|on|immediately|\w+ \d)|\bmove[\s-]in\b"), ("utilities", r"\butilit|\belectric|\bhydro\b|\bheat"), ("deposit", r"\bdeposit"), ("pets", r"\bpets?\b"),
                                       ("smoking", r"\bsmok"), ("parking", r"\bparking"), ("shared or not", r"\bshar|\bown (?:kitchen|bath)|\bentire\b")) if not re.search(p, low)]
        if gaps: print("RENTERS WILL ASK ABOUT  " + ", ".join(gaps))
    print("FIX\n" + "\n".join("  - " + b for b in bad) if bad else "PASS  Ready to paste."); return 1 if bad else 0


def cmd_when(st, a):
    n = now(st); big = a.size == "big" or not a.size and bool(BIG.search(a.item)); free = parse_free(a.answer) if a.answer else None; picks = []
    for i in range(8):
        d = n.date() + timedelta(days=i); wd = d.weekday()
        if holiday(d, st["settings"].get("region")): continue
        h, score = ((18 * 60 + 30, 7 if big and wd in (3, 4) else 5 if wd in (3, 4) else 3) if wd < 5 else (9 * 60, 4 if wd == 5 else 3))
        x = datetime.combine(d, datetime.min.time(), zone(st)) + timedelta(minutes=h)
        if x > n + timedelta(minutes=15) and (free is None or any(s <= h and h + 60 <= e for s, e in free.get(wd, []))): picks.append((-score, x))
    if not picks: raise Problem("No good slot fits those hours this week. Post whenever you can answer for the next hour or two.")
    picks.sort(); x = picks[0][1]
    print(f"POST    {day_word(x.date(), n.date())} ({x.date()}) at {clock(x.hour * 60 + x.minute)}" + (f"\nBACKUP  {picks[1][1]:%Y-%m-%d} at {clock(picks[1][1].hour * 60 + picks[1][1].minute)}" if len(picks) > 1 else ""))
    print("BASIS   Common sense about free evenings and weekends, not published data. Being there to answer matters more.")
    if a.ics: ics_file("post-" + a.item, [("post-" + slug(a.item), x, 30, f"Post: {a.item}", "", "Post it, then stay near your phone.")])


# ------------------------------------------------------------------ your data

def cmd_export(st, a): Path(a.file).expanduser().write_text(json.dumps(st, indent=1, ensure_ascii=False), encoding="utf-8"); print(f"BACKUP {a.file}  (holds your private lowest prices and buyer names)")


def cmd_import(st, a):
    if (st["items"] or st["settings"]) and not a.replace: raise Problem("There's data here already. Add --replace to overwrite it.")
    new = json.loads(Path(a.file).expanduser().read_text(encoding="utf-8"))
    if not isinstance(new, dict) or new.get("version") != 1: raise Problem("That isn't a backup from this tool.")
    st.clear(); st.update(new); print(f"RESTORED {len(st['items'])} items, {len(st['sales'])} sales")


def cmd_purge(st, a):
    cut = now(st) - timedelta(days=a.days); old = [k for k, d in st["deals"].items() if when(d["updated"], st) < cut and k != holder(st, d["item"])]
    for k in old: del st["deals"][k]
    st["plan"] = None; print(f"REMOVED {len(old)} old buyer records")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); sub = ap.add_subparsers(dest="cmd", required=True)
    def c(name, fn, help, *args):
        p = sub.add_parser(name, help=help); p.set_defaults(fn=fn)
        for x in args: p.add_argument(*x[0], **x[1])
    A = lambda *n, **k: (n, k)
    c("status", cmd_status, "settings and items")
    c("set", lambda st, a: (set_setting(st, a.key, a.value), print(f"SAVED  {a.key}: {st['settings'][a.key.strip().lower()]}"))[1], "change one setting", A("key"), A("value"))
    c("item", cmd_item, "add or change an item (exact name)", A("name"), A("--add", action="store_true"), A("--list"), A("--lowest"), A("--facts"), A("--size", choices=["big", "small"]), A("--posted"), A("--listed"), A("--rental", action="store_true", help="a room or home to rent; prices are per month"), A("--status", choices=["ready", "listed", "removed", "keep", "rented"]))
    c("plan", cmd_plan, "next move for every chat", A("inbox", help="JSON file, or - for stdin"), A("--json", action="store_true"))
    c("check", cmd_check, "check reply N (text on stdin)", A("n", type=int), A("text", nargs="?"))
    c("sent", cmd_sent, "log replies the seller has sent", A("n", type=int, nargs="+"))
    c("report", cmd_report, "what's ready, sent, and needs you"); c("deals", cmd_deals, "every buyer")
    c("slots", cmd_slots, "free pickup times", A("--days", type=int, default=7))
    c("book", cmd_book, "book a pickup agreed elsewhere", A("item"), A("--buyer", required=True), A("--when", required=True), A("--price"))
    c("fell-through", cmd_fell, "free an item after a no-show", A("item"))
    c("relist", cmd_relist, "price drops due", A("--done", metavar="ITEM"))
    c("sold", cmd_sold, "log a sale", A("item"), A("--price"), A("--date"), A("--cost"), A("--fees"), A("--where", default="Facebook"), A("--undo", action="store_true"))
    c("sales", cmd_sales, "totals", A("--period", help="2026 or 2026-12"), A("--csv"), A("--html"))
    c("price", cmd_price, "price from sold listings", A("file"), A("--currency", choices=["CAD", "USD"]), A("--rate", type=float))
    c("bundle", cmd_bundle, "price a bundle", A("name"), A("--items", nargs="+", required=True), A("--add", action="store_true"))
    c("flip", cmd_flip, "is it worth buying to resell", A("--buy", required=True), A("--sold", nargs="+", required=True), A("--fee", type=float, default=0), A("--ship", default="0"), A("--travel", default="0"), A("--repair", default="0"))
    c("lint", cmd_lint, "check a listing before posting", A("file"), A("--item", required=True))
    c("when", cmd_when, "when to post", A("item"), A("--answer", help="hours you can answer"), A("--size", choices=["big", "small"]), A("--ics", action="store_true"))
    c("export", cmd_export, "back up everything", A("file")); c("import", cmd_import, "restore", A("file"), A("--replace", action="store_true")); c("purge", cmd_purge, "delete old buyer records", A("--days", type=int, default=90))
    a = ap.parse_args()
    for f in (sys.stdin, sys.stdout):      # Windows consoles aren't UTF-8 by default; buyers use emoji
        with contextlib.suppress(AttributeError, ValueError): f.reconfigure(encoding="utf-8", errors="replace")
    try:
        with locked():
            st = load(); rc = a.fn(st, a) or 0; save(st)
        sys.exit(rc)
    except (Problem, FileNotFoundError) as e:
        print(f"STOPPED  {e}"); sys.exit(2)


if __name__ == "__main__":
    main()
