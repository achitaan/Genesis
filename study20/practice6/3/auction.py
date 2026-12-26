# Run a timed online auction with proxy (maximum) bidding.
#
#   lot ID start=10 [reserve=50] [buy=200] closes=HH:MM:SS Title of the lot
#   user NAME CREDIT
#   HH:MM:SS bid USER LOT MAX
#   HH:MM:SS buy USER LOT
#   HH:MM:SS retract USER LOT
#   HH:MM:SS watch LOT
#
# Bids in the last two minutes push the closing time back ("anti-sniping").

import heapq
import re
import sys

SOFT_CLOSE = 120
PREMIUM_BANDS = ((500, 0.15), (5000, 0.10), (None, 0.05))


class Rejected(Exception):
    pass


def clock(text):
    m = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d):([0-5]\d)", text)
    if not m:
        raise Rejected("bad time " + repr(text))
    h, mins, s = map(int, m.groups())
    return h * 3600 + mins * 60 + s


def hms(seconds):
    return "%02d:%02d:%02d" % (seconds // 3600, seconds // 60 % 60, seconds % 60)


def whole(text):
    if not re.fullmatch(r"[1-9]\d{0,8}", text):
        raise Rejected("amounts are positive whole numbers, got " + repr(text))
    return int(text)


def increment(price):
    for ceiling, step in ((50, 1), (200, 5), (1000, 10), (5000, 50)):
        if price < ceiling:
            return step
    return 100


def premium(price):
    """Tiered buyer's premium, each rate applying only within its band."""
    fee, floor = 0.0, 0
    for ceiling, rate in PREMIUM_BANDS:
        top = price if ceiling is None else min(price, ceiling)
        if top > floor:
            fee += (top - floor) * rate
        floor = top
    return round(fee, 2)


class Lot:
    def __init__(self, ident, title, start, reserve, buy_now, closes):
        self.ident = ident
        self.title = title
        self.start = start
        self.reserve = reserve
        self.buy_now = buy_now
        self.closes = closes
        self.maxima = {}      # user -> (maximum, order of arrival)
        self.price = 0
        self.leader = None
        self.sold_to = None
        self.open = True
        self.history = []

    def minimum_bid(self):
        return self.start if self.leader is None else self.price + increment(self.price)

    def recompute(self):
        """Derive leader and visible price from the standing maxima."""
        if not self.maxima:
            self.leader, self.price = None, 0
            return
        ranked = heapq.nsmallest(2, self.maxima.items(),
                                 key=lambda kv: (-kv[1][0], kv[1][1]))
        leader, (top, _) = ranked[0]
        if len(ranked) == 1:
            price = self.start
        else:
            second = ranked[1][1][0]
            price = min(top, second + increment(second))
        # a maximum that meets the reserve lifts the price straight to it
        if self.reserve and top >= self.reserve:
            price = max(price, self.reserve)
        self.leader, self.price = leader, price

    def status(self):
        if self.leader is None:
            return "no bids"
        met = "" if self.price >= self.reserve else ", reserve not met"
        return "%s leads at %d%s" % (self.leader, self.price, met)


class Auction:
    def __init__(self, out):
        self.lots = {}
        self.credit = {}
        self.closing = []        # heap of (time, lot id); stale entries are skipped
        self.now = 0
        self.arrivals = 0
        self.out = out

    def say(self, message):
        self.out.append("%s %s" % (hms(self.now), message))

    def add_lot(self, words):
        if len(words) < 3:
            raise Rejected("lot needs an id, options and a title")
        ident, options, rest = words[0], {}, words[1:]
        while rest and "=" in rest[0]:
            key, value = rest.pop(0).split("=", 1)
            if key not in ("start", "reserve", "buy", "closes"):
                raise Rejected("unknown lot option " + key)
            options[key] = clock(value) if key == "closes" else whole(value)
        if ident in self.lots:
            raise Rejected("lot %s already listed" % ident)
        if "start" not in options or "closes" not in options or not rest:
            raise Rejected("lot %s needs start=, closes= and a title" % ident)
        buy = options.get("buy")
        if buy is not None and buy <= options["start"]:
            raise Rejected("buy-now must exceed the starting price")
        lot = Lot(ident, " ".join(rest), options["start"], options.get("reserve", 0),
                  buy, options["closes"])
        self.lots[ident] = lot
        heapq.heappush(self.closing, (lot.closes, ident))

    def add_user(self, words):
        if len(words) != 2:
            raise Rejected("user needs a name and a credit limit")
        self.credit[words[0]] = whole(words[1])

    def committed(self, user, excluding=None):
        total = 0
        for lot in self.lots.values():
            if lot is excluding:
                continue
            if lot.open and lot.leader == user:
                total += lot.maxima[user][0]
            elif lot.sold_to == user:
                total += lot.price
        return total

    def find(self, user, ident):
        if user not in self.credit:
            raise Rejected("unknown user " + user)
        lot = self.lots.get(ident)
        if lot is None:
            raise Rejected("unknown lot " + ident)
        if not lot.open:
            raise Rejected("lot %s is closed" % ident)
        return lot

    def bid(self, user, ident, amount):
        lot, amount = self.find(user, ident), whole(amount)
        own = lot.maxima.get(user)
        if lot.leader == user:
            if amount <= own[0]:
                raise Rejected("%s can only raise a winning maximum of %d" % (user, own[0]))
        elif amount < lot.minimum_bid():
            raise Rejected("bid of %d on %s is below the minimum %d"
                           % (amount, ident, lot.minimum_bid()))
        if self.committed(user, lot) + amount > self.credit[user]:
            raise Rejected("%s lacks credit for %d" % (user, amount))
        previous = lot.leader
        self.arrivals += 1
        lot.maxima[user] = (amount, self.arrivals)
        lot.recompute()
        lot.history.append((self.now, user, lot.price))
        if previous == user:
            self.say("%s: %s raised their maximum; price %d" % (ident, user, lot.price))
        elif lot.leader == user:
            note = " (outbids %s)" % previous if previous else ""
            self.say("%s: %s leads at %d%s" % (ident, user, lot.price, note))
        else:
            self.say("%s: %s is outbid at once; %s holds at %d"
                     % (ident, user, lot.leader, lot.price))
        if lot.closes - self.now < SOFT_CLOSE:
            lot.closes = self.now + SOFT_CLOSE
            heapq.heappush(self.closing, (lot.closes, ident))
            self.say("%s: closing extended to %s" % (ident, hms(lot.closes)))

    def buy(self, user, ident):
        lot = self.find(user, ident)
        if lot.buy_now is None:
            raise Rejected("lot %s has no buy-now price" % ident)
        if lot.leader and lot.price >= lot.reserve:
            raise Rejected("buy-now is withdrawn once bidding meets the reserve")
        if self.committed(user, lot) + lot.buy_now > self.credit[user]:
            raise Rejected("%s lacks credit for %d" % (user, lot.buy_now))
        lot.open, lot.sold_to, lot.price = False, user, lot.buy_now
        self.say("%s: bought outright by %s for %d" % (ident, user, lot.price))

    def retract(self, user, ident):
        lot = self.find(user, ident)
        if user not in lot.maxima:
            raise Rejected("%s has no bid on %s" % (user, ident))
        if lot.closes - self.now < 10 * SOFT_CLOSE:
            raise Rejected("too late to retract a bid on " + ident)
        del lot.maxima[user]
        lot.recompute()
        self.say("%s: %s retracted; %s" % (ident, user, lot.status()))

    def watch(self, ident):
        lot = self.lots.get(ident)
        if lot is None:
            raise Rejected("unknown lot " + ident)
        state = lot.status() if lot.open else "closed"
        self.say("%s: %s, %d bid(s), %s" % (ident, lot.title, len(lot.history), state))

    def advance(self, until):
        """Close every lot whose time has come, in order."""
        while self.closing and self.closing[0][0] <= until:
            when, ident = heapq.heappop(self.closing)
            lot = self.lots[ident]
            if not lot.open or lot.closes != when:
                continue
            lot.open = False
            self.now = max(self.now, when)
            if lot.leader is None:
                self.say("%s: closed without bids" % ident)
            elif lot.price < lot.reserve:
                self.say("%s: unsold, best price %d is under the reserve" % (ident, lot.price))
            else:
                lot.sold_to = lot.leader
                self.say("%s: SOLD to %s for %d" % (ident, lot.sold_to, lot.price))

    def timed(self, stamp, words):
        when = clock(stamp)
        if when < self.now:
            raise Rejected("events must be in time order")
        self.advance(when)
        self.now = when
        arity = {"bid": 3, "buy": 2, "retract": 2, "watch": 1}
        action, args = words[0] if words else "", words[1:]
        if action not in arity:
            raise Rejected("unknown action " + repr(action))
        if len(args) != arity[action]:
            raise Rejected("%s takes %d values" % (action, arity[action]))
        getattr(self, action)(*args)

    def invoices(self):
        bills = {}
        for lot in self.lots.values():
            if lot.sold_to:
                bills.setdefault(lot.sold_to, []).append(lot)
        lines = []
        hammer_total = fee_total = 0
        for user in sorted(bills):
            lines.append("Invoice for " + user)
            due = 0
            for lot in bills[user]:
                fee = premium(lot.price)
                hammer_total += lot.price
                fee_total += fee
                due += lot.price + fee
                lines.append("  %-4s %-28s %7d + %8.2f" % (lot.ident, lot.title[:28], lot.price, fee))
            lines.append("  total due %.2f" % due)
        unsold = [lot.ident for lot in self.lots.values() if not lot.sold_to]
        lines.append("Hammer total %d, premiums %.2f" % (hammer_total, fee_total))
        lines.append("Unsold: " + (", ".join(unsold) or "none"))
        return lines


def main():
    out = []
    auction = Auction(out)
    for number, line in enumerate(sys.stdin, 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            if words[0] == "lot":
                auction.add_lot(words[1:])
            elif words[0] == "user":
                auction.add_user(words[1:])
            else:
                auction.timed(words[0], words[1:])
        except Rejected as why:
            out.append("line %d rejected: %s" % (number, why))
    auction.advance(24 * 3600 * 2)
    out.append("")
    out.extend(auction.invoices())
    print("\n".join(out))


if __name__ == "__main__":
    main()
