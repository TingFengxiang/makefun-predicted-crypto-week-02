"""Quiet Tide: scheduled spot trades on the predicted.gg paper exchange."""

import argparse
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import http.client
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from urllib.parse import urlsplit


HOST = "api.predicted.gg"
BASKET = {"BTC-USD": "250", "ETH-USD": "200", "SOL-USD": "150"}
BRAKE = Decimal("99200")
UTC = timezone.utc
BATCHES = {
    "batch1": datetime(2026, 12, 30, 4, tzinfo=UTC),
    "batch2": datetime(2027, 1, 1, 14, tzinfo=UTC),
    "batch3": datetime(2027, 1, 3, 14, tzinfo=UTC),
}
BUY_STOP = datetime(2027, 1, 4, 12, tzinfo=UTC)
FLATTEN = datetime(2027, 1, 4, 20, 30, tzinfo=UTC)
SELL_STOP = datetime(2027, 1, 4, 21, 40, tzinfo=UTC)
DEADLINE = datetime(2027, 1, 4, 21, 54, tzinfo=UTC)
EXIT = datetime(2027, 1, 4, 22, 10, tzinfo=UTC)


def now():
    return datetime.now(UTC)


def stamp(when):
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


class BotError(Exception):
    """Only use fixed messages or non-sensitive status codes here."""


def error_text(exc):
    return str(exc) if isinstance(exc, BotError) else type(exc).__name__


class PaperAPI:
    def __init__(self, url, key):
        endpoint = urlsplit(url)
        if (endpoint.scheme != "https" or endpoint.hostname != HOST
                or endpoint.username is not None or endpoint.path not in ("", "/")
                or endpoint.query or endpoint.fragment or endpoint.port == 0):
            raise BotError("Expected an HTTPS origin at api.predicted.gg")
        self.port = endpoint.port
        self.headers = {
            "User-Agent": "quiet-tide-paper-bot/1.0 (python)",
            "Accept": "application/json",
            "Authorization": f"Bearer {key}",
        }

    def request(self, method, path, order=None):
        connection = http.client.HTTPSConnection(HOST, self.port, timeout=20)
        try:
            headers = self.headers.copy()
            body = None
            if order is not None:
                headers["Content-Type"] = "application/json"
                body = json.dumps(order).encode("utf-8")
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            if method == "POST":
                return response.status
            if response.status != 200:
                raise BotError(f"GET {path} returned HTTP {response.status}")
            return json.loads(response.read())
        finally:
            connection.close()

    def get(self, path):
        for attempt in range(5):
            try:
                return self.request("GET", path)
            except (OSError, http.client.HTTPException):
                if attempt == 4:
                    raise
                time.sleep(2 ** attempt)

    def place(self, order):
        return self.request("POST", "/v1/orders", order)


def new_state():
    return {
        "seq": int(time.time()), "completed": [], "braked": False,
        "us_bought": False, "sold_flat": False, "cooldowns": {},
        "failures": [], "attempted": {},
    }


def load_state(path):
    try:
        with path.open(encoding="utf-8") as source:
            state = json.load(source)
    except FileNotFoundError:
        return new_state()
    # Never silently reset the sequence or the brake on corrupt state.
    if (type(state["seq"]) is not int or state["seq"] < 0
            or any(type(state[k]) is not bool for k in ("braked", "us_bought", "sold_flat"))
            or not isinstance(state["completed"], list)
            or not set(state["completed"]).issubset(BATCHES)
            or not isinstance(state["cooldowns"], dict)
            or not isinstance(state["failures"], list)):
        raise BotError("Invalid bot state")
    for batch, symbols in state.setdefault("attempted", {}).items():
        if batch not in BATCHES or not isinstance(symbols, list) or not set(symbols).issubset(BASKET):
            raise BotError("Invalid batch progress")
    return state


def save_state(path, state):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                      delete=False)
    try:
        with tmp:
            json.dump(state, tmp, sort_keys=True)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def snapshot(api):
    equity = Decimal(api.get("/v1/account")["equity"])
    if not equity.is_finite():
        raise BotError("Invalid account equity")
    positions = api.get("/v1/positions")
    items = positions["items"] if isinstance(positions, dict) else positions
    if not isinstance(items, list):
        raise BotError("Expected a list of positions")
    holdings = {}
    for item in items:
        symbol, qty = item["symbol"], item["qty"]
        if not isinstance(qty, str):
            raise BotError("Expected a quantity string")
        size = Decimal(qty)
        if not size.is_finite() or size < 0:
            raise BotError("Expected a nonnegative spot quantity string")
        if size == 0:
            continue
        if (symbol not in BASKET or item.get("asset_class", "crypto") != "crypto"
                or symbol in holdings):
            raise BotError("Unexpected or duplicate position")
        holdings[symbol] = qty  # Preserve trailing zeros and full precision.
    return equity, holdings


def trade(api, state, save, commit, poll, equity, holdings, actions, clock=now):
    def submit(symbol, side, amount, batch=None):
        seq = state["seq"]
        tag = f"mf1.{commit}.{seq}"
        order = {
            "symbol": symbol, "asset_class": "crypto", "side": side,
            "type": "market", "time_in_force": "gtc", "client_order_id": tag,
            "notional" if side == "buy" else "qty": amount,
        }
        label = f"{side} {symbol} {amount}"
        if save is None:
            actions.append(f"would {label}")
            return
        state["seq"] += 1
        if side == "sell":
            state["cooldowns"][symbol] = clock().timestamp() + poll
        else:
            # Reserve the leg and sequence together. After a crash we cannot
            # know whether the exchange accepted it, so never replay it.
            state["attempted"].setdefault(batch, []).append(symbol)
        save()
        if clock() >= (BUY_STOP if side == "buy" else SELL_STOP):
            raise BotError("Order window closed during state write")
        try:
            status = api.place(order)
        except (OSError, http.client.HTTPException) as exc:
            result = f"unknown {error_text(exc)}"
        else:
            if 200 <= status < 300:
                actions.append(f"{label} {tag} accepted")
                return
            result = f"refused HTTP {status}"
        actions.append(f"{label} {tag} {result}")
        state["failures"].append({"id": tag, "symbol": symbol, "result": result})
        save()

    if holdings and equity < BRAKE and not state["braked"]:
        state["braked"] = True
        actions.append("brake triggered")
        if save:
            save()

    if state["braked"] or clock() >= FLATTEN:
        state["sold_flat"] = not holdings
        for symbol, qty in holdings.items():
            when = clock()
            if when >= SELL_STOP:
                break
            if when.timestamp() < state["cooldowns"].get(symbol, 0):
                actions.append(f"{symbol} sell pending")
                continue
            submit(symbol, "sell", qty)
        if save:
            save()
        return

    for batch, start in BATCHES.items():
        if batch in state["completed"] or not start <= clock() < BUY_STOP:
            continue
        actions.append(batch)
        for symbol, notional in BASKET.items():
            if symbol in state["attempted"].get(batch, []):
                continue
            if clock() >= BUY_STOP:
                return
            submit(symbol, "buy", notional, batch)
        state["completed"].append(batch)
        state["attempted"].pop(batch, None)
        if save:
            save()


def cycle(api, path, commit, poll, dry):
    actions = []
    equity = count = "?"
    try:
        state = load_state(path)
        if not dry and not path.exists():
            save_state(path, state)
        equity, holdings = snapshot(api)
        count = len(holdings)
        save = None if dry else lambda: save_state(path, state)
        trade(api, state, save, commit, poll, equity, holdings, actions)
    except Exception as exc:
        actions.append(f"error={error_text(exc)}")
        return False
    finally:
        summary = " | ".join(actions) or "hold"
        print(f"{stamp(now())} equity={equity} positions={count} actions={summary}",
              flush=True)
    return True


def check_orders():
    """Exercise the real schedule against an in-memory order recorder."""
    class Recorder:
        def __init__(self):
            self.orders = []

        def place(self, order):
            self.orders.append(order)
            return 201

    api = Recorder()
    state = new_state()
    first = state["seq"]
    holdings = {"BTC-USD": "0.00230000", "ETH-USD": "0.043", "SOL-USD": "1.010"}
    poll = timedelta(seconds=600)

    def run(when, positions, equity=100000):
        trade(api, state, lambda: None, "0123abcd", 600, Decimal(equity),
              positions, [], lambda: when)

    run(BATCHES["batch1"] - poll, {})
    assert not api.orders
    run(BATCHES["batch3"] + poll, {})
    run(BUY_STOP - poll, holdings, 99200)
    assert list(BATCHES) == state["completed"]
    assert [(o["symbol"], o["notional"]) for o in api.orders] == list(BASKET.items()) * 3
    assert all(o["side"] == "buy" and "qty" not in o for o in api.orders)
    run(FLATTEN, holdings)
    assert [(o["symbol"], o["qty"]) for o in api.orders[9:]] == list(holdings.items())
    assert all(o["side"] == "sell" and "notional" not in o for o in api.orders[9:])
    for seq, order in enumerate(api.orders, first):
        assert order["client_order_id"] == f"mf1.0123abcd.{seq}"
        assert order["asset_class"] == "crypto"
        assert order["type"] == "market" and order["time_in_force"] == "gtc"
    assert len(api.orders) == 12 and not state["sold_flat"]
    run(FLATTEN + poll, {"SOL-USD": "0.00010"})
    assert len(api.orders) == 13 and api.orders[-1]["qty"] == "0.00010"
    run(SELL_STOP, holdings)
    run(SELL_STOP + poll, {})
    assert len(api.orders) == 13 and state["sold_flat"]

    state = new_state()
    api.orders.clear()
    run(BUY_STOP, {})
    assert not api.orders
    run(BATCHES["batch1"], holdings, "99199.99")
    assert state["braked"] and len(api.orders) == 3
    assert all(o["side"] == "sell" for o in api.orders)
    run(BATCHES["batch2"], {})
    assert len(api.orders) == 3 and state["sold_flat"] and state["braked"]


def self_test():
    if not __debug__:
        raise BotError("Self-test requires enabled Python assertions")
    times = list(BATCHES.values())
    assert times == sorted(set(times)) and len(times) == 3
    assert times[-1] < BUY_STOP < FLATTEN < SELL_STOP < DEADLINE < EXIT
    assert BASKET == {"BTC-USD": "250", "ETH-USD": "200", "SOL-USD": "150"}
    total = sum(Decimal(n) for n in BASKET.values()) * len(times)
    buys = len(times) * len(BASKET)
    sells = len(BASKET)
    assert total == 1800 and BRAKE == 99200
    assert buys + sells == 12 and buys + sells >= 10
    check_orders()
    print("Quiet Tide | paper crypto spot | gamma=10")
    for batch, start in BATCHES.items():
        print(batch, stamp(start), ", ".join(f"{s} ${n}" for s, n in BASKET.items()))
    print(f"Planned ${total} (1.8% of $100000), {buys} buys + {sells} sells,"
          " 12 expected fills, 100% tagged, 0 out of class")
    print(f"Buy cutoff {stamp(BUY_STOP)}, brake below ${BRAKE} with holdings")
    print(f"Flatten {stamp(FLATTEN)} until {stamp(SELL_STOP)},"
          f" deadline {stamp(DEADLINE)}, exit {stamp(EXIT)}")
    print("Self-test passed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--self-test", action="store_true")
    modes.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0

    key = os.getenv("CT_API_KEY")
    if not key:
        raise BotError("CT_API_KEY is required")
    commit = os.getenv("RACE_COMMIT8", "")
    if not args.dry_run and not re.fullmatch(r"[a-fA-F0-9]{8}", commit):
        raise BotError("RACE_COMMIT8 must contain eight hexadecimal digits")
    api = PaperAPI(os.getenv("PREDICTED_API_URL", f"https://{HOST}"), key)
    path = Path(os.getenv("STATE_FILE", "bot-state.json"))
    poll = max(60, int(os.getenv("POLL_SEC", "600")))
    if args.dry_run:
        return 0 if cycle(api, path, commit, poll, True) else 1
    while now() < EXIT:
        cycle(api, path, commit, poll, False)
        time.sleep(max(0, min(poll, (EXIT - now()).total_seconds())))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"Bot failed: {error_text(exc)}", file=sys.stderr)
        sys.exit(1)
