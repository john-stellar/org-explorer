#!/usr/bin/env python3
"""Display completed UTC year-end native XLM balances from Stellar Index.

Usage: python3 archive/year-end-balances.py Treasury=G... Issuer=G... Distributor=G...
Missing history is unknown, not zero. This reports account balances only,
not XLM held in contracts, claimable balances, or other assets.
"""

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from decimal import Decimal
from urllib.parse import urlencode
from urllib.request import urlopen


def getHistory(account):
  url = f"https://api.stellarindex.io/v1/accounts/{account}/entry-changes"
  cursor = None
  seen = set()
  history = []
  complete = True
  while True:
    params = {"role": "owner", "limit": 100}
    if cursor:
      params["cursor"] = cursor
    with urlopen(f"{url}?{urlencode(params)}", timeout=60) as response:
      data = json.load(response)["data"]
    complete = complete and data.get("lower_bound") is False
    for entry in data["changes"]:
      if entry["entry_type"] == "account":
        history.append(entry)
    cursor = data.get("next_cursor")
    if not cursor:
      return history, complete
    if cursor in seen:
      raise RuntimeError("Repeated pagination cursor")
    seen.add(cursor)


def getSnapshot(history, complete, year):
  cutoff = f"{year + 1}-01-01T00:00:00Z"
  for entry in history:
    if entry["ledger_close_time"] < cutoff:
      if entry["change_type"] == "removed":
        return Decimal(0), entry
      return Decimal(entry["entry"]["balance"]) / 10_000_000, entry
  if complete and history and history[-1]["change_type"] == "created":
    return Decimal(0), history[-1]
  return None, None


def fmt(value):
  return "Unknown" if value is None else f"{value:,.7f}"


def main():
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument("wallets", nargs="+", metavar="NAME=ACCOUNT")
  parser.add_argument("--start-year", type=int, help="First calendar year to display")
  parser.add_argument("--csv", action="store_true", help="Output ungrouped decimal values as CSV")
  parser.add_argument("--details", action="store_true", help="Report each balance source ledger, time, and transaction on stderr")
  args = parser.parse_args()
  accounts = {}
  for wallet in args.wallets:
    name, sep, account = wallet.partition("=")
    if not sep or not name or len(account) != 56 or not account.startswith("G") or any(c not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567" for c in account):
      parser.error(f"Expected NAME=Stellar account: {wallet}")
    if name in accounts or account in accounts.values():
      parser.error(f"Duplicate wallet: {wallet}")
    accounts[name] = account

  lastYear = datetime.now(timezone.utc).year - 1
  if args.start_year is not None and not 2015 <= args.start_year <= lastYear:
    parser.error("Start year must be a completed year from 2015 onward")

  histories = {}
  for name, account in accounts.items():
    print(f"Fetching {name}...", file=sys.stderr, flush=True)
    history, complete = getHistory(account)
    histories[name] = history, complete
    print(f"Retrieved {len(history)} account changes", file=sys.stderr, flush=True)
    if not complete:
      print(f"Warning: {name} reported incomplete historical coverage; pre-creation balances may be unknown.", file=sys.stderr)

  years = [int(entry["ledger_close_time"][:4])
           for history, _ in histories.values() for entry in history]
  firstYear = args.start_year if args.start_year is not None else min(years, default=lastYear)
  width = max(22, *(len(name) + 2 for name in accounts))
  columns = ["Year", *accounts, "Total"]
  writer = csv.writer(sys.stdout) if args.csv else None
  if writer:
    writer.writerow(columns)
  else:
    print("\nYEAR-END BALANCES (XLM, UTC)\n")
    print(f"{columns[0]:<6}" + "".join(f"{name:>{width}}" for name in columns[1:]))
  for year in range(firstYear, lastYear + 1):
    snapshots = [getSnapshot(history, complete, year) for history, complete in histories.values()]
    balances = [balance for balance, _ in snapshots]
    total = None if None in balances else sum(balances, Decimal(0))
    if writer:
      writer.writerow([year, *("Unknown" if value is None else f"{value:.7f}" for value in [*balances, total])])
    else:
      print(f"{year:<6}" + "".join(f"{fmt(value):>{width}}" for value in [*balances, total]))
    if args.details:
      for name, (balance, entry) in zip(accounts, snapshots):
        if entry is None:
          print(f"{year} {name}: unknown; no qualifying account record", file=sys.stderr)
        else:
          reason = "before creation" if entry["ledger_close_time"] >= f"{year + 1}-01-01T00:00:00Z" else entry["change_type"]
          print(f"{year} {name}: {fmt(balance)} XLM ({reason}); ledger {entry['ledger']}; {entry['ledger_close_time']}; transaction {entry['tx_hash']}", file=sys.stderr)


if __name__ == "__main__":
  main()
