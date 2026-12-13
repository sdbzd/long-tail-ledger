# Long-Tail Ledger

**A read-only due-diligence agent for Solana tokens** — built for the CoinGecko × Superteam **Long Tail: AI Agents** track.

Most token tools give a verdict. Long-Tail Ledger gives a receipt: a short due-diligence memo where every figure carries a source label and an as-of time, missing figures are labelled **missing** instead of invented, and no trading / custody / signing path exists anywhere in the code.

## Hackathon window declaration

This project was built from scratch during the hackathon window (started 2026-12-08; live CoinGecko adapter added and smoke-tested 2026-12-10; public release prepared 2026-12-13). There is no pre-existing codebase: the single-file CLI, fixture data, memo renderer, live adapter, and test suite in this repository are all new work for this track. One project, one track (Long Tail: AI Agents with CoinGecko Data).

## Setup

Requirements: Python 3.10+ standard library only. No packages to install.

```bash
git clone https://github.com/sdbzd/long-tail-ledger.git
cd long-tail-ledger
python3 long_tail_ledger.py fixture          # offline demo, labelled SAMPLE DATA
python3 -m unittest discover -s tests -v     # 11 tests, no network, no key
```

Optional output file:

```bash
python3 long_tail_ledger.py fixture --output samples/sample_memo.md
```

## Environment

See `.env.example` — placeholder names only, never commit a real key:

- `COINGECKO_API_KEY=replace-with-your-key`
- `SOLANA_RPC_URL=https://your-read-only-rpc.example`
- `LONG_TAIL_LEDGER_DATA_ATTRIBUTION=Data provided by CoinGecko (https://www.coingecko.com) — Powered by CoinGecko API (https://www.coingecko.com/en/api/)`

The key is read from the environment and sent as a request header only. Check configuration names without printing secret values:

```bash
python3 long_tail_ledger.py check-config
```

Live mode (read-only GET; no trading/custody/signing):

```bash
COINGECKO_API_KEY=... python3 long_tail_ledger.py live --token So11111111111111111111111111111111111111112
```

## How CoinGecko API is used

CoinGecko API data is the core evidence layer. The live adapter calls three read-only Pro endpoints per Solana token:

| Endpoint | What it sources |
|---|---|
| `/simple/token_price/solana` | price, market cap, 24h volume/change |
| `/onchain/networks/solana/tokens/{address}` | token name/symbol, GeckoTerminal on-chain data |
| `/onchain/networks/solana/tokens/{address}/pools` | top pool by reserve, GeckoTerminal on-chain data |

Each rendered figure keeps its source label and as-of time. Fields these endpoints do not source (holder count, top-holder share, mint/freeze authority, comparables) render as `Missing — not sourced; no figure invented.` On-chain lookups are best-effort: if one fails, the memo still renders and the failed field is declared missing. The live path is covered by mock-transport unit tests and was smoke-tested against the live API on 2026-12-10.

Data attribution: Data provided by CoinGecko (https://www.coingecko.com) — Powered by CoinGecko API (https://www.coingecko.com/en/api/)

## How Solana is used

The subject is Solana onchain tokens and pools (`network: solana`): the agent resolves a Solana mint, checks price/market data and the liquidity pools where the token actually trades via GeckoTerminal onchain data, and can use a read-only Solana RPC endpoint for token/pool account checks. It never signs transactions, never holds private keys, never trades, and never moves funds — research, monitoring, and reporting only.

## Screenshots

All screenshots show fixture mode with the SAMPLE DATA banner visible — real terminal output of this code, sample figures, not live market results.

![Fixture memo](screenshots/fixture-memo.svg)
![Traceability and missing data](screenshots/traceability.svg)
![Tests and read-only safety](screenshots/read-only-safety.svg)

## AI assistance disclosure

Built with AI coding assistance, consistent with the hackathon's AI-tool guidance. Memo figures are grounded in labelled data responses, never in model memory; fixture figures are sample data and are labelled as such everywhere they appear.

## Limitations

- Holder/security/comparable fields are not yet sourced by the live adapter and render as missing — by design, not filled with estimates.
- Fixture output is illustrative sample data, not a real token assessment.
- This tool is research support, not financial advice and not a buy/sell recommendation.

## License

MIT — see `LICENSE`.
