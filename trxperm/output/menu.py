"""Interactive launcher for the same commands exposed by the CLI."""

from copy import copy

from rich.control import Control
from rich.style import Style
from rich.text import Text

from trxperm.utils.addresses import normalize_address


MENU_STYLE = Style(color="#f5f1ff", bgcolor="#302449")
LOGO = r"""
    __
   / /_   _____   _  __    ____    ___    _____   ____ ___
  / __/  / ___/  | |/_/   / __ \  / _ \  / ___/  / __ `__ \
 / /_   / /     _>  <   / /_/ / /  __/ / /     / / / / / /
 \__/  /_/     /_/|_|  / .___/  \___/ /_/     /_/ /_/ /_/
                     /_/
""".strip("\n")

OPTIONS = (
    ("01", "Analyze", "inspect current permissions and signers", "analyze"),
    ("02", "Correlate", "compare wallets for shared keys", "correlate"),
    ("03", "Index", "scan blocks for permission updates", "index"),
    ("04", "Reverse", "find accounts linked to a key", "reverse"),
    ("05", "Explore", "recursively discover related wallets", "explore"),
    ("06", "Coverage", "show index coverage and statistics", "coverage"),
)


class BackToMenu(Exception):
    pass


def show_menu(console):
    width = max(1, console.width)
    inner = max(1, min(92, width - 4))
    left = max(0, (width - inner) // 2)
    spacious = console.height >= 34
    rule = "─"
    try:
        rule.encode(console.encoding)
    except (LookupError, UnicodeEncodeError):
        rule = "_"
    lines = [""]
    logo_width = max(map(len, LOGO.splitlines()))
    if logo_width <= inner:
        indent = " " * ((inner - logo_width) // 2)
        lines.extend(indent + line for line in LOGO.splitlines())
    else:
        lines.append("trxperm".center(inner))
    lines.extend(["", "created by morvein".center(inner), "", rule * inner, ""])
    for number, name, *_ in OPTIONS:
        lines.append(f"[{number}] {name}")
        if spacious:
            lines.append("")
    lines.extend(["[00] Exit", "", rule * inner, ""])
    prompt = "> Select option: "
    lines = [" " * left + line for line in lines]
    # Paint the visible terminal without changing the user's terminal profile.
    if console.is_terminal:
        console.clear()
        prompt_row = len(lines)
        lines.extend([" " * left + prompt])
        lines.extend([""] * max(0, console.height - len(lines)))
        console.print(
            Text("\n".join(line.ljust(width) for line in lines), style=MENU_STYLE),
            end="",
            soft_wrap=True,
        )
        if len(lines) <= console.height:
            console.control(Control.move_to(left + len(prompt), prompt_row))
            return console.input()
        console.print()
    else:
        console.print("\n".join(lines))
    return console.input(" " * left + prompt)


def ask(console, label, convert=str, default=None):
    while True:
        suffix = f" [{default}]" if default is not None else ""
        value = console.input(f"> {label}{suffix}: ").strip()
        if value.lower() == "back":
            raise BackToMenu
        if not value and default is not None:
            value = str(default)
        try:
            return convert(value)
        except ValueError as exc:
            console.print(f"! {exc}", style="bright_red")


def integer(minimum, maximum=None):
    def convert(value):
        try:
            number = int(value)
        except ValueError:
            raise ValueError("Enter a whole number") from None
        if number < minimum or maximum is not None and number > maximum:
            scope = f"{minimum}..{maximum}" if maximum is not None else f"at least {minimum}"
            raise ValueError(f"Enter a number {scope}")
        return number

    return convert


def addresses(minimum=1):
    def convert(value):
        result = list(dict.fromkeys(normalize_address(a) for a in value.replace(",", " ").split()))
        if len(result) < minimum:
            raise ValueError(f"Enter at least {minimum} distinct TRON address(es)")
        return result

    return convert


def mode(value):
    value = value.lower()
    if value not in ("current", "historical", "all"):
        raise ValueError("Choose current, historical or all")
    return value


def yes_no(value):
    if value.lower() in ("y", "yes"):
        return True
    if value.lower() in ("n", "no"):
        return False
    raise ValueError("Enter y or n")


def command_args(console, base_args, command):
    args = copy(base_args)
    args.command = command
    console.print(f"\n{command.capitalize()}", style="bold")
    console.print("Type back to return to the menu. Enter accepts the value in brackets.\n")
    if command in ("analyze", "correlate", "explore"):
        args.addresses = ask(
            console, "Wallet addresses (space-separated)", addresses(2 if command == "correlate" else 1)
        )
        if command == "explore":
            args.depth = ask(console, "Search depth", integer(0), 2)
            args.max_addresses = ask(
                console, "Maximum addresses", integer(len(args.addresses)), max(25, len(args.addresses))
            )
        args.max_pages = ask(console, "History pages per wallet", integer(1), 2)
        args.page_size = ask(console, "Transactions per page", integer(1, 200), 50)
        args.refresh_history = ask(console, "Refresh history window? y/n", yes_no, "n")
    elif command == "index":
        args.start = ask(console, "First block (inclusive)", integer(0))
        args.end = ask(console, "Last block (inclusive)", integer(args.start))
    elif command == "reverse":
        args.address = ask(console, "Key address", normalize_address)
        args.mode = ask(console, "Mode: current / historical / all", mode, "all")
        args.limit = ask(console, "Maximum candidate accounts", integer(1), 100)
    return args


def run_menu(args, console, execute):
    original_style = console.style
    console.style = MENU_STYLE
    try:
        while True:
            try:
                choice = show_menu(console).strip()
                if choice in ("0", "00"):
                    return
                selected = next((o for o in OPTIONS if choice in (o[0], str(int(o[0])))), None)
                if selected is None:
                    console.print("! Select an option from 01 to 06, or 00 to exit.")
                else:
                    try:
                        selected_args = command_args(console, args, selected[3])
                        console.print()
                        execute(selected_args)
                    except BackToMenu:
                        continue
                    except SystemExit as exc:
                        if exc.code not in (1, 130):
                            raise
                console.input("\nPress Enter to return to the menu...")
            except KeyboardInterrupt:
                console.print("\nCancelled. Returning to menu...")
            except EOFError:
                return
    finally:
        console.style = original_style
