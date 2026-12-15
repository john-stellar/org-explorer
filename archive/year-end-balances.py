#!/usr/bin/env python3
"""Display completed UTC year-end native XLM balances from Stellar Index.

Usage: python3 archive/year-end-balances.py Treasury=G... Issuer=G... Distributor=G...
Missing history is unknown, not zero. This reports account balances only,
not XLM held in contracts, claimable balances, or other assets.
"""

import argparse
import json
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


def getBalance(history, complete, year):
  cutoff = f"{year + 1}-01-01T00:00:00Z"
  for entry in history:
    if entry["ledger_close_time"] < cutoff:
      if entry["change_type"] == "removed":
        return Decimal(0)
      return Decimal(entry["entry"]["balance"]) / 10_000_000
  if complete and history and history[-1]["change_type"] == "created":
    return Decimal(0)
  return None


def fmt(value):
  return "Unknown" if value is None else f"{value:,.7f}"


def main():
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument("wallets", nargs="+", metavar="NAME=ACCOUNT")
  parser.add_argument("--start-year", type=int, help="First calendar year to display")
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
    print(f"Fetching {name}...", flush=True)
    histories[name] = getHistory(account)

  years = [int(entry["ledger_close_time"][:4])
           for history, _ in histories.values() for entry in history]
  firstYear = args.start_year if args.start_year is not None else min(years, default=lastYear)
  width = max(22, *(len(name) + 2 for name in accounts))
  print("\nYEAR-END BALANCES (XLM, UTC)\n")
  print(f"{'Year':<6}" + "".join(f"{name:>{width}}" for name in [*accounts, "Total"]))
  for year in range(firstYear, lastYear + 1):
    balances = [getBalance(history, complete, year) for history, complete in histories.values()]
    total = None if None in balances else sum(balances, Decimal(0))
    print(f"{year:<6}" + "".join(f"{fmt(value):>{width}}" for value in [*balances, total]))


if __name__ == "__main__":
  main()
