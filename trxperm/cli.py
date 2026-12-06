import argparse
import asyncio
import json
import os
import sqlite3
import sys
from pathlib import Path

from rich.console import Console

from trxperm import __version__
from trxperm.core.recursion import explore
from trxperm.core.reverse_search import ReverseSearch
from trxperm.core.service import Analyzer
from trxperm.indexer.scanner import Scanner
from trxperm.output.menu import run_menu
from trxperm.output.tables import (
    select_details,
    show_account,
    show_coverage,
    show_relationships,
    show_reverse_results,
)
from trxperm.providers.rpc import TronRPC
from trxperm.providers.trongrid import ProviderError, Settings, Transport, TronGrid
from trxperm.storage.database import Database
from trxperm.storage.repositories import Repository
from trxperm.utils.addresses import normalize_address


def positive(value):
    value = int(value)
    if value <= 0:
        raise argparse.ArgumentTypeError("Must be positive")
    return value


def nonnegative(value):
    value = int(value)
    if value < 0:
        raise argparse.ArgumentTypeError("Must be nonnegative")
    return value


def default_database():
    configured = os.getenv("TRXPERM_DB") or os.getenv("KEYSAINT_DB")
    if configured:
        return configured
    current = Path("trxperm.sqlite3")
    legacy = Path("keysaint.sqlite3")
    if not current.exists() and legacy.is_file():
        return str(legacy)
    return str(current)


def parser():
    root = argparse.ArgumentParser(prog="trxperm", description="TRON Permission Intelligence (read-only)")
    root.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    root.add_argument("--db", default=default_database())
    root.add_argument("--rpc-endpoint", default=os.getenv("TRON_RPC_ENDPOINT", "https://api.trongrid.io"))
    root.add_argument("--grid-endpoint", default=os.getenv("TRON_GRID_ENDPOINT", "https://api.trongrid.io"))
    root.add_argument("--timeout", type=float, default=30)
    root.add_argument("--concurrency", type=positive, default=2)
    root.add_argument("--rps", type=float, default=1)
    root.add_argument("--max-requests", type=positive, default=500)
    root.add_argument("--retries", type=nonnegative, default=4)
    root.add_argument("--cache-ttl", type=float, default=60)
    root.add_argument("--json", action="store_true", help="Machine-readable stdout; progress goes to stderr")
    root.add_argument("--output", type=Path, help="Save factual JSON result")
    interaction = root.add_mutually_exclusive_group()
    interaction.add_argument("--interactive", action="store_true", default=None,
                             help="Choose a record for details (default in a terminal)")
    interaction.add_argument("--no-interactive", action="store_false", dest="interactive",
                             help="Print results without prompting")
    commands = root.add_subparsers(dest="command")
    commands.add_parser("menu", help="Open the interactive command menu (default in a terminal)")
    for name in ("analyze", "correlate", "explore"):
        command = commands.add_parser(name)
        command.add_argument("addresses", nargs="+", type=normalize_address)
        command.add_argument("--max-pages", type=positive, default=2)
        command.add_argument(
            "--page-size", type=positive, choices=range(1, 201), metavar="1..200", default=50
        )
        command.add_argument("--refresh-history", action="store_true", help="Start a new history window")
        if name == "explore":
            command.add_argument("--depth", type=nonnegative, default=2)
            command.add_argument("--max-addresses", type=positive, default=25)
    index = commands.add_parser("index", help="Scan an explicitly selected inclusive solidified block range")
    index.add_argument("--start", type=nonnegative, required=True)
    index.add_argument("--end", type=nonnegative, required=True)
    reverse = commands.add_parser("reverse")
    reverse.add_argument("address", type=normalize_address)
    reverse.add_argument("--mode", choices=("current", "historical", "all"), default="all")
    reverse.add_argument("--limit", type=positive, default=100)
    commands.add_parser("coverage", help="Inspect local index without network access")
    return root


async def run(args, console):
    if args.command == "correlate" and len(set(args.addresses)) < 2:
        raise ValueError("correlate requires at least two distinct addresses")
    settings = Settings(
        rpc_endpoint=args.rpc_endpoint,
        grid_endpoint=args.grid_endpoint,
        api_key=os.getenv("TRON_API_KEY", ""),
        timeout=args.timeout,
        concurrency=args.concurrency,
        requests_per_second=args.rps,
        max_requests=args.max_requests,
        retries=args.retries,
        cache_ttl=args.cache_ttl,
    )
    database = Database(args.db)
    repository = Repository(database)
    transport = Transport(settings, repository)
    progress = lambda text: console.print(text, markup=False)
    try:
        if args.command == "coverage":
            return {"coverage": repository.coverage()}
        rpc, grid = TronRPC(transport), TronGrid(transport)
        await rpc.validate_mainnet()
        if args.command == "index":
            result = {"coverage": await Scanner(rpc, repository, progress).scan(args.start, args.end)}
        elif args.command == "reverse":
            result = await ReverseSearch(rpc, repository).search(
                args.address, mode=args.mode, limit=args.limit
            )
        else:
            analyzer = Analyzer(
                rpc,
                grid,
                repository,
                max_pages=args.max_pages,
                page_size=args.page_size,
                refresh=args.refresh_history,
                concurrency=settings.concurrency,
                progress=progress,
            )
            depth = args.depth if args.command == "explore" else 0
            result = await explore(
                args.addresses,
                analyzer,
                repository,
                depth=depth,
                max_addresses=args.max_addresses if depth else len(set(args.addresses)),
                progress=progress,
            )
        result["api_requests"] = transport.requests
        return result
    finally:
        await transport.close()
        database.close()


def execute(args, console, progress_console):
    try:
        if args.output and args.db != ":memory:" and args.output.resolve() == Path(args.db).resolve():
            raise ValueError("JSON output and database must use separate files")
        result = asyncio.run(run(args, progress_console))
        if args.output or args.json:
            payload = json.dumps(result, ensure_ascii=False, indent=2)
            if args.output:
                args.output.write_text(payload + "\n", encoding="utf-8")
            if args.json:
                print(payload)
                return
        records = []
        for account in result.get("analyses", []):
            show_account(console, account, records)
        if args.command != "analyze" and "relationships" in result:
            show_relationships(console, result["relationships"], records)
        if "results" in result:
            show_reverse_results(console, result, records)
        if "coverage" in result:
            show_coverage(console, result["coverage"])
        for warning in result.get("warnings", []):
            console.print(f"! {warning}")
        if result.get("warning"):
            console.print(result["warning"])
        if result.get("candidate_limit_reached"):
            console.print("! Candidate limit reached; reverse search is partial")
        interactive = args.interactive if args.interactive is not None else console.is_terminal
        if interactive and sys.stdin.isatty():
            select_details(console, records)
    except (ProviderError, ValueError, OSError, sqlite3.Error) as exc:
        if args.json:
            print(json.dumps({"error": str(exc)}, ensure_ascii=False))
        else:
            progress_console.print(f"Error: {exc}")
        raise SystemExit(1) from exc
    except KeyboardInterrupt:
        progress_console.print(
            "Interrupted. Committed blocks/pages are saved; rerun the same command to resume."
        )
        raise SystemExit(130) from None


def main(argv=None):
    root = parser()
    args = root.parse_args(argv)
    progress_console = Console(stderr=True, markup=False, highlight=False)
    console = Console(markup=False, highlight=False)
    if args.command in (None, "menu"):
        if args.json or args.output or args.interactive is False:
            root.error("Specify a command when using --json, --output or --no-interactive")
        if args.command is None and not sys.stdin.isatty():
            root.error("Specify a command, or use 'menu' to open the interactive menu")
        run_menu(args, console, lambda selected: execute(selected, console, progress_console))
    else:
        execute(args, console, progress_console)
