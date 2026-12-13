# Long-Tail Ledger memo

> **SAMPLE DATA — fixture mode.** Figures below are illustrative sample data, not live market results and not a real token assessment.

- **Token:** Sample Long-Tail Token (SLTT)
- **Network:** solana
- **Address:** `SAMPLE_NOT_A_REAL_SOLANA_MINT`
- **Generated:** sample timestamp (fixture)

## Market snapshot
- **Market Cap Usd:** 1234567 USD _(source: fixture: CoinGecko-like market snapshot (sample); as of: sample time)_
- **Price Usd:** 0.0123 USD _(source: fixture: CoinGecko-like market snapshot (sample); as of: sample time)_
- **Volume 24H Usd:** Missing — not sourced; no figure invented. Source label: fixture: volume field intentionally missing.

## Liquidity and pools
- **Largest Pool Share Pct:** 68 % _(source: fixture: Solana pool snapshot (sample); as of: sample time)_
- **Total Liquidity Usd:** 42000 USD _(source: fixture: Solana pool snapshot (sample); as of: sample time)_

## Holder concentration
- **Holder Count:** Missing — not sourced; no figure invented. Source label: fixture: holder count intentionally missing.
- **Top 10 Holder Share Pct:** 57 % _(source: fixture: top-holder snapshot (sample); as of: sample time)_

## Security flags
- **Freeze Authority Status:** Missing — not sourced; no figure invented. Source label: fixture: freeze authority intentionally missing.
- **Mint Authority Status:** sample: unknown _(source: fixture: security-flag snapshot (sample); as of: sample time)_

## Same-category comparables
- **Category:** sample category _(source: fixture: category snapshot (sample); as of: sample time)_
- **Comparable Median Liquidity Usd:** Missing — not sourced; no figure invented. Source label: fixture: comparable median intentionally missing.

## Observations (not a recommendation)
- Sample liquidity is below the local $50,000 review threshold; treat exit depth as a diligence question, not a verdict.
- Sample top-10 holder concentration is at least 50%; holder distribution needs manual review.

## Missing data
- 24h volume: Missing — not sourced; no figure invented.
- holder count: Missing — not sourced; no figure invented.
- freeze authority status: Missing — not sourced; no figure invented.
- comparable median liquidity: Missing — not sourced; no figure invented.

## Traceability
| Field | Source label | As of |
|---|---|---|
| `comparables.category` | fixture: category snapshot (sample) | sample time |
| `comparables.comparable_median_liquidity_usd` | fixture: comparable median intentionally missing | sample time |
| `holders.holder_count` | fixture: holder count intentionally missing | sample time |
| `holders.top_10_holder_share_pct` | fixture: top-holder snapshot (sample) | sample time |
| `liquidity.largest_pool_share_pct` | fixture: Solana pool snapshot (sample) | sample time |
| `liquidity.total_liquidity_usd` | fixture: Solana pool snapshot (sample) | sample time |
| `market.market_cap_usd` | fixture: CoinGecko-like market snapshot (sample) | sample time |
| `market.price_usd` | fixture: CoinGecko-like market snapshot (sample) | sample time |
| `market.volume_24h_usd` | fixture: volume field intentionally missing | sample time |
| `security.freeze_authority_status` | fixture: freeze authority intentionally missing | sample time |
| `security.mint_authority_status` | fixture: security-flag snapshot (sample) | sample time |

## Safety and attribution
- Read-only by design: no trading, no custody, no private keys, no signing, no fund movement.
- This memo is research support, not financial advice and not a buy/sell recommendation.
- Data provided by CoinGecko (https://www.coingecko.com) — Powered by CoinGecko API (https://www.coingecko.com/en/api/)

