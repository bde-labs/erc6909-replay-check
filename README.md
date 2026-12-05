# erc6909-replay-check

Offline ERC-6909 `eth_getLogs` replayer and balance, allowance, operator, and supply invariant checker.

[![Checks](https://github.com/bde-labs/erc6909-replay-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/erc6909-replay-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing on saved eth_getLogs JSON
uvx --from git+https://github.com/bde-labs/erc6909-replay-check erc6909-replay-check logs.json

# Or install as a CLI command
pipx install git+https://github.com/bde-labs/erc6909-replay-check
erc6909-replay-check --precedence either logs.json

# Or clone the repository and run on the bundled synthetic samples
git clone https://github.com/bde-labs/erc6909-replay-check.git && cd erc6909-replay-check
python3 -B -m erc6909_replay_check samples/clean_basic.json
```

Example output from `samples/clean_basic.json` (exits 0):

```text
state: balance account=0x000000000000000000000000000000000000000a id=7 amount=80
state: balance account=0x000000000000000000000000000000000000000b id=7 amount=20
state: allowance owner=0x000000000000000000000000000000000000000a spender=0x000000000000000000000000000000000000000c id=7 amount=10
state: supply id=7 amount=100
state: skipped-unknown-logs 1
```

## Overview

Replay ordered, saved `eth_getLogs` JSON logs offline with Python 3:

```sh
python3 -B -m erc6909_replay_check [--start-state state.json] [--precedence operator|allowance|either] [--zero-receiver burn|credit] [--burn-from spends|free] logs.json
```

Without a start state, replay begins with empty balances, allowances, and operators. A start state is a JSON object with optional `balances`, `allowances`, and `operators` arrays. Balance entries have `account`, `id`, and `amount`; allowance entries have `owner`, `spender`, `id`, and `amount`; operator entries have `owner`, `spender`, and `approved`. IDs and amounts may be integers, decimal strings, or hex strings. Initial supply is the sum of starting balances per ID.

`--precedence` selects how operator transfers affect allowance: `operator` leaves it unchanged, `allowance` spends a sufficient finite allowance, and the default `either` tracks both possibilities. `--zero-receiver burn` (default) reduces supply; `credit` credits the zero address instead. `--burn-from free` (default) skips allowance checks for third-party burns and reports an info note; `spends` checks allowance and operator status.

The report lists findings, informational notes, nonzero state, and the count of unknown logs, in that order. Ambiguous allowances list all possible values. Exit status is 0 for a clean replay, 1 for findings, and 2 for invalid input or usage. The command writes no files.

A clean replay means the saved logs are consistent with ERC-6909 under the chosen modes. It is not a security audit and gives no trading or investment advice.

Run `bash check` to verify the package and samples.

## Contributing

Bug reports and feature requests are welcome in [Issues](https://github.com/bde-labs/erc6909-replay-check/issues). Questions and general discussion belong in [Discussions](https://github.com/bde-labs/erc6909-replay-check/discussions).
