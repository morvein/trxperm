![Trxperm banner](docs/assets/trxperm-banner.png)

# Trxperm

**TRON Permission Intelligence** — a Python command-line tool for analyzing public permissions and cryptographic signatures on TRON Mainnet.

Inspect which keys belong to an account's permissions, whether their weights meet the required threshold, and which transactions were signed by a recovered key. A shared key establishes a technical relationship between addresses; it does not identify their owners.

## Features

- Inspect Owner, Active, and Witness permissions, key weights, thresholds, and allowed operations.
- Compare accounts using current permissions, observed permission history, and recovered transaction signers.
- Explore connected addresses with bounded breadth-first traversal.
- Index permission updates from an explicit range of solidified blocks.
- Find accounts associated with a key within locally observed updates.
- Resume scans and history retrieval using a persistent SQLite database.
- Browse results in an interactive terminal or export structured JSON.

## Requirements

CPython 3.11 or newer with the built-in `sqlite3` module. Use CPython 3.11–3.13 for prebuilt binary dependencies. Run the installation commands from the project directory.

## Installation

### Windows PowerShell

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\python.exe -m trxperm --help
```

### Linux and macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
trxperm --help
```

With the virtual environment activated, use `trxperm`. Alternative entry points are `python -m trxperm` and `python main.py`.

On Debian and Ubuntu, creating a virtual environment may require the `python3-venv` package for your Python version. On macOS, use Python 3.11+ from python.org or Homebrew; both Apple Silicon and Intel are supported.

## Quick start

Launch the interactive menu:

```bash
trxperm
```

Or run a command directly. Replace `ACCOUNT_A`, `ACCOUNT_B`, and `KEY_ADDRESS` with public Base58Check addresses or hexadecimal addresses with the `41` prefix.

```bash
trxperm analyze ACCOUNT_A --max-pages 2 --page-size 25
trxperm --interactive correlate ACCOUNT_A ACCOUNT_B
trxperm --max-requests 100 explore ACCOUNT_A --depth 2 --max-addresses 12
trxperm index --start 88601762 --end 88601764
trxperm coverage
trxperm --interactive reverse KEY_ADDRESS --mode all --limit 25
```

**Global options go before the command.** Command-specific options go after it.

## Commands

| Command | Purpose |
| --- | --- |
| `analyze` | Inspect permissions, weights, thresholds, operations, observed updates, and signatures. |
| `correlate` | Compare two or more distinct addresses using current and historical permissions, observed signers, and direct authority held by a supplied address. |
| `explore` | Traverse controlling addresses, signers, and locally indexed candidates breadth-first. The default depth is 2. Discovery paths explain how an address was found; evidence applies to specific address pairs. |
| `index` | Scan an explicitly selected, inclusive range of solidified blocks. Repeating a range resumes unprocessed blocks and retries previously unavailable blocks. Specify a new range to extend the index. |
| `reverse` | Search other accounts in observed permission updates. Supports `current`, `historical`, and `all` modes. Current state is fetched again for discovered candidates; candidates whose state cannot be checked remain separately identified. |
| `coverage` | Inspect the local index without network access: first and last touched blocks, processed and unavailable blocks, gaps between ranges, and updates found in processed blocks. |
| `menu` | Open the interactive command menu. This is the default when launched without arguments in a terminal. |

### Interactive menu

Run `trxperm`, `python main.py`, or `trxperm menu` to open the menu with an ASCII logo and these entries:

```text
01  Analyze
02  Correlate
03  Index
04  Reverse
05  Explore
06  Coverage
00  Exit
```

Enter addresses and options when prompted. Press Enter to accept a value shown in brackets, type `back` to return to the menu, or press Ctrl+C to cancel the current operation. After viewing results, you can return to the menu and choose another command. Color-capable terminals use a dark purple menu background, with a compact layout for narrow windows.

Global settings apply to every operation launched from the menu:

```bash
trxperm --db real-search.sqlite3 --max-requests 100 menu
```

For scripts, specify a command explicitly. `--json`, `--output`, and `--no-interactive` require an analysis command instead of the menu.

## Configuration

The default API endpoint is `https://api.trongrid.io`. Access without an API key depends on the provider's quotas. For regular analysis, set `TRON_API_KEY` in your shell.

**PowerShell**

```powershell
$env:TRON_API_KEY = '<your TronGrid API key>'
```

**Bash**

```bash
export TRON_API_KEY='<your TronGrid API key>'
```

| Environment variable | Purpose | Default |
| --- | --- | --- |
| `TRON_API_KEY` | TronGrid API key. | Unset |
| `TRON_RPC_ENDPOINT` | HTTP node exposing `/walletsolidity/…`; also configurable with `--rpc-endpoint`. | `https://api.trongrid.io` |
| `TRON_GRID_ENDPOINT` | Source for `/v1/accounts/{address}/transactions`; also configurable with `--grid-endpoint`. | `https://api.trongrid.io` |
| `TRXPERM_DB` | SQLite database path; also configurable with `--db`. | `trxperm.sqlite3` |

The RPC node is checked against the Mainnet genesis ID at startup. A compatible Solidity node does not necessarily provide TronGrid's account transaction endpoint. The API key is sent over HTTPS to the configured TronGrid origin.

`.env.example` lists the supported variables. **`.env` files are not loaded automatically**; set the variables in your shell.

Control request volume and behavior with `--rps`, `--concurrency`, `--max-requests`, `--timeout`, `--retries`, and `--cache-ttl`. Each actual request, including retries, consumes the request budget.

### Database persistence and compatibility

The SQLite database is created in the current directory unless you specify another path. Reuse the same database for ongoing analysis:

```bash
trxperm --db real-search.sqlite3 analyze ACCOUNT_A
trxperm --db real-search.sqlite3 coverage
```

When upgrading from Keysaint, the SQLite schema is preserved. `KEYSAINT_DB` remains a fallback when `TRXPERM_DB` is unset. If the current directory contains `keysaint.sqlite3` and no `trxperm.sqlite3`, the legacy database is opened automatically. You can also choose it explicitly:

```bash
trxperm --db keysaint.sqlite3 coverage
```

## Output and export

Terminal results use compact tables with shared row numbering. Enter a row number to view full addresses, TXIDs, dates, operations, and TronScan links; press Enter to finish browsing.

- `--no-interactive` disables the detail prompt.
- `--interactive` explicitly enables it when stdin is interactive.
- Redirected output disables prompting by default.
- Table times are UTC; full dates appear in the detail view.
- `Verify` reports signature verification; `Auth` reports the key's historical authority. `Unknown` means the available evidence is insufficient.

Export JSON to stdout or a file:

```bash
trxperm --json analyze ACCOUNT_A
trxperm --output result.json analyze ACCOUNT_A
```

Progress is written to stderr. Numeric timestamps in JSON are Unix milliseconds in UTC.

## Standalone script

`trxperm.py` includes the full utility, startup menu, all six analysis commands, and the SQL schema. You can copy it to another directory and run it without the `trxperm/` package directory. CPython 3.11+ and the external dependencies are still required.

From the prepared project environment on Windows:

```powershell
.\.venv\Scripts\python.exe trxperm.py
```

On another machine, install the dependencies and launch the script:

```bash
python -m pip install "httpx>=0.27,<1" "coincurve>=20,<22" "pycryptodome>=3.20,<4" "pydantic>=2.7,<3" "rich>=13.7,<15"
python trxperm.py
```

Commands and global options work directly, for example `python trxperm.py --db real-search.sqlite3 coverage` or `python trxperm.py analyze ACCOUNT_A`. API and database configuration work as described above. If dependencies are missing, the script prints the installation command.

The modular source remains available for development. After changing it, rebuild the standalone script:

```bash
python scripts/build_standalone.py
```

## Interpreting results

### History and coverage

History pages and transaction verification results are stored in SQLite. Repeating a run resumes the history window using its saved fingerprint. After completing an older window, use `--refresh-history` to start a window with a new upper bound; previously verified records are retained. `PROVIDER_EXHAUSTED` means the provider has exhausted its pages within the selected window.

A successful permission update replaces the complete permission set. State before the first known update, or across coverage gaps, is marked `UNKNOWN`. Determining a signer's authority at the time of a transaction requires continuous local coverage from a known update through that transaction's block.

### Signatures and relationships

`VERIFIED` means the ECDSA signature was verified against the recovered key and the hash matched the TXID. Historical authorization and threshold satisfaction are reported separately. The signer may differ from the address named in the transaction contract.

`SIMULTANEOUS` and `SEQUENTIAL` rely on established validity boundaries. `CO_OBSERVED_CURRENT` means a match across current snapshots fetched in separate requests. `UNKNOWN` means there is insufficient evidence to establish the timing relationship.

### Reverse search limits

The reverse index covers only observed permission updates. It can miss accounts outside the scanned range and keys that never appeared in retrieved updates. An empty result describes only the available data.

A key's presence in a permission and its ability to authorize an action independently are separate properties. Active permissions depend on the operations mask; Witness authority relates to block production.

Indexing a large block range can take time and consume the provider's quota. Choose the range explicitly and check coverage before interpreting the results.

See [Architecture and source references](docs/architecture.md) for implementation details and the project's verified official references.

## License

Licensed under the [MIT License](LICENSE).
