#!/usr/bin/env python3
"""Long-Tail Ledger: read-only Solana token due-diligence memo CLI.

Fixture mode uses clearly labelled sample data. Live mode performs read-only
GET requests against the CoinGecko Pro API (key from the COINGECKO_API_KEY
environment variable, sent only in the x-cg-pro-api-key header, never in a
URL or in output) and renders the same memo shape with live source labels.
Unsourced fields render as missing instead of invented. No trading, custody,
signing, or fund movement exists in any mode.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

DEFAULT_FIXTURE = Path(__file__).with_name("fixtures") / "sample_token.json"
DEFAULT_ATTRIBUTION = (
    "Data provided by CoinGecko (https://www.coingecko.com) — Powered by CoinGecko API (https://www.coingecko.com/en/api/)"
)
GECKOTERMINAL_ATTRIBUTION = (
    "On-chain data provided by GeckoTerminal (https://www.geckoterminal.com)"
)
LIVE_ATTRIBUTION = DEFAULT_ATTRIBUTION + " — " + GECKOTERMINAL_ATTRIBUTION
COINGECKO_PRO_BASE = "https://pro-api.coingecko.com/api/v3"
DEFAULT_SOLANA_RPC_URL = "https://api.mainnet-beta.solana.com"
USER_AGENT = "Long-Tail-Ledger/0.1 (read-only memo CLI)"
REQUEST_TIMEOUT_S = 15


class ConfigError(RuntimeError):
    """Raised when live mode is not configured."""


class LiveFetchError(RuntimeError):
    """Raised when a live read-only fetch fails; carries no secret values."""


@dataclass(frozen=True)
class LiveConfig:
    coingecko_api_key: str
    solana_rpc_url: str | None = None
    attribution: str = DEFAULT_ATTRIBUTION

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "LiveConfig":
        values = os.environ if env is None else env
        missing = []
        api_key = (values.get("COINGECKO_API_KEY") or "").strip()
        if not api_key or api_key == "replace-with-your-key":
            missing.append("COINGECKO_API_KEY")
        if missing:
            raise ConfigError(
                "Live mode is not configured. Missing environment variable(s): "
                + ", ".join(missing)
                + ". Copy .env.example to .env locally and fill it outside git; "
                "never commit real keys."
            )
        return cls(
            coingecko_api_key=api_key,
            solana_rpc_url=(values.get("SOLANA_RPC_URL") or "").strip() or None,
            attribution=(values.get("LONG_TAIL_LEDGER_DATA_ATTRIBUTION") or "").strip()
            or DEFAULT_ATTRIBUTION,
        )


# Transport: (method, url, headers) -> (http_status, parsed_json).
# The default transport uses urllib; tests inject a fake transport, so the
# suite makes no network calls. The API key travels only in the header.
Transport = Callable[[str, str, dict[str, str]], tuple[int, Any]]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("redirect refused, verify the endpoint")


def _default_transport(method: str, url: str, headers: dict[str, str]) -> tuple[int, Any]:
    request = urllib.request.Request(url, method=method)
    for key, value in headers.items():
        request.add_header(key, value)
    try:
        with urllib.request.build_opener(_NoRedirect()).open(request, timeout=REQUEST_TIMEOUT_S) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read().decode("utf-8", "replace")
            parsed: Any = json.loads(body) if body else {}
        except (ValueError, UnicodeDecodeError):
            parsed = {}
        return exc.code, parsed
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise LiveFetchError(f"Network error calling CoinGecko: {exc}") from exc


# RPC transport: (url, payload_dict) -> (http_status, parsed_json).
RpcTransport = Callable[[str, dict[str, Any]], tuple[int, Any]]


def _default_rpc_transport(url: str, payload: dict[str, Any]) -> tuple[int, Any]:
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=body, method="POST")
    request.add_header("Content-Type", "application/json")
    request.add_header("User-Agent", USER_AGENT)
    try:
        with urllib.request.build_opener(_NoRedirect()).open(request, timeout=REQUEST_TIMEOUT_S) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            raw = exc.read().decode("utf-8", "replace")
            parsed: Any = json.loads(raw) if raw else {}
        except (ValueError, UnicodeDecodeError):
            parsed = {}
        return exc.code, parsed
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise LiveFetchError(f"Network error calling Solana RPC: {exc}") from exc


class SolanaRpcAdapter:
    """Read-only Solana JSON-RPC checks: mint/freeze authority and the
    largest token accounts' share of supply. No signing, no keys."""

    def __init__(self, rpc_url: str | None = None, transport: RpcTransport | None = None):
        self.rpc_url = rpc_url or DEFAULT_SOLANA_RPC_URL
        self.transport = transport or _default_rpc_transport

    def _call(self, method: str, params: list[Any]) -> Any:
        # Public RPC endpoints rate-limit expensive calls (notably
        # getTokenLargestAccounts) with HTTP 429; back off and retry.
        for attempt, delay in enumerate((0, 2, 5, 10)):
            if delay:
                time.sleep(delay)
            status, payload = self.transport(
                self.rpc_url, {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
            )
            if status == 429 and attempt < 3:
                continue
            if status != 200 or not isinstance(payload, dict) or payload.get("error"):
                raise LiveFetchError(f"Solana RPC {method} failed: HTTP {status}")
            return payload.get("result")
        raise LiveFetchError(f"Solana RPC {method} failed: HTTP 429")

    def fetch_checks(self, token: str, now: str) -> tuple[dict[str, Any], dict[str, Any]]:
        """Return (holders, security) metric dicts sourced from RPC."""
        src = "live: Solana JSON-RPC (read-only)"
        holders: dict[str, Any] = {}
        security: dict[str, Any] = {}

        info = self._call("getAccountInfo", [token, {"encoding": "jsonParsed"}]) or {}
        parsed = (((info.get("value") or {}).get("data") or {}).get("parsed") or {}).get("info") or {}
        if parsed:
            security["mint_authority"] = {
                "value": parsed.get("mintAuthority") or "none (revoked)",
                "source": f"{src} getAccountInfo", "as_of": now,
            }
            security["freeze_authority"] = {
                "value": parsed.get("freezeAuthority") or "none (revoked)",
                "source": f"{src} getAccountInfo", "as_of": now,
            }
            if parsed.get("decimals") is not None:
                security["decimals"] = {
                    "value": parsed["decimals"],
                    "source": f"{src} getAccountInfo", "as_of": now,
                }

        # Holder concentration is best-effort: if supply/largest-account
        # calls fail (e.g. public RPC 429), keep the security checks
        # already sourced above instead of discarding everything.
        try:
            supply = (self._call("getTokenSupply", [token]) or {}).get("value") or {}
            total = supply.get("uiAmount")
            largest = (self._call("getTokenLargestAccounts", [token]) or {}).get("value") or []
        except LiveFetchError:
            if security:
                return holders, security
            raise
        amounts = [a.get("uiAmount") for a in largest if isinstance(a, dict) and isinstance(a.get("uiAmount"), (int, float))]
        if amounts:
            holders["largest_accounts_considered"] = {
                "value": len(amounts), "source": f"{src} getTokenLargestAccounts", "as_of": now,
            }
            if isinstance(total, (int, float)) and total > 0:
                holders["top_10_holder_share_pct"] = {
                    "value": round(100.0 * sum(amounts[:10]) / total, 2), "unit": "%",
                    "source": f"{src} getTokenLargestAccounts / getTokenSupply", "as_of": now,
                }
                holders["total_supply_ui"] = {
                    "value": total, "source": f"{src} getTokenSupply", "as_of": now,
                }
        return holders, security



class LiveDataAdapter:
    """Read-only live-data adapter over the CoinGecko Pro API.

    Endpoints used (all GET, key in the x-cg-pro-api-key header only):
    - /simple/token_price/solana — price, market cap, 24h volume/change.
    - /onchain/networks/solana/tokens/{address} — token name/symbol
      (GeckoTerminal on-chain data; best-effort, degrades to missing).
    - /onchain/networks/solana/tokens/{address}/pools — top pool by
      reserve (GeckoTerminal on-chain data; best-effort, degrades to missing).
    Holder concentration and mint/freeze authority come from read-only
    Solana JSON-RPC (see SolanaRpcAdapter); holder count and comparables
    are not sourced and render as missing.
    """

    def __init__(self, config: LiveConfig, transport: Transport | None = None, rpc_adapter: SolanaRpcAdapter | None = None):
        self.config = config
        self.transport = transport or _default_transport
        self.rpc_adapter = rpc_adapter or SolanaRpcAdapter(config.solana_rpc_url)

    def _get(self, path: str, params: dict[str, str] | None = None) -> Any:
        url = COINGECKO_PRO_BASE + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        headers = {
            "x-cg-pro-api-key": self.config.coingecko_api_key,
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        }
        status, payload = self.transport("GET", url, headers)
        if status != 200:
            raise LiveFetchError(f"CoinGecko GET {path} failed: HTTP {status}")
        return payload

    def fetch_token_data(self, token: str) -> dict[str, Any]:
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        missing = ["holder count", "comparable median liquidity"]
        name = "Missing — not sourced"
        symbol = "Missing"
        used_onchain = False

        price_payload = self._get(
            "/simple/token_price/solana",
            {
                "contract_addresses": token,
                "vs_currencies": "usd",
                "include_market_cap": "true",
                "include_24hr_vol": "true",
                "include_24hr_change": "true",
            },
        )
        price_entry: dict[str, Any] = {}
        if isinstance(price_payload, dict):
            price_entry = price_payload.get(token) or next(
                (v for k, v in price_payload.items() if k.lower() == token.lower() and isinstance(v, dict)),
                {},
            )
        if not isinstance(price_entry, dict) or price_entry.get("usd") is None:
            raise LiveFetchError(
                f"CoinGecko returned no USD price for token {token!r}; refusing to render a memo without a sourced price."
            )

        try:
            token_payload = self._get(f"/onchain/networks/solana/tokens/{token}")
            attrs = ((token_payload or {}).get("data") or {}).get("attributes") or {}
            if attrs.get("name"):
                name = str(attrs["name"])
            if attrs.get("symbol"):
                symbol = str(attrs["symbol"])
            used_onchain = True
        except LiveFetchError:
            missing.append("token name/symbol (live on-chain lookup failed)")

        market: dict[str, Any] = {
            "price_usd": {
                "value": price_entry.get("usd"),
                "unit": "USD",
                "source": "live: CoinGecko Pro /simple/token_price (solana)",
                "as_of": now,
            },
        }
        if price_entry.get("usd_market_cap") is not None:
            market["market_cap_usd"] = {
                "value": price_entry["usd_market_cap"],
                "unit": "USD",
                "source": "live: CoinGecko Pro /simple/token_price (solana)",
                "as_of": now,
            }
        if price_entry.get("usd_24h_vol") is not None:
            market["volume_24h_usd"] = {
                "value": price_entry["usd_24h_vol"],
                "unit": "USD",
                "source": "live: CoinGecko Pro /simple/token_price (solana)",
                "as_of": now,
            }
        if price_entry.get("usd_24h_change") is not None:
            market["price_change_24h_pct"] = {
                "value": price_entry["usd_24h_change"],
                "unit": "%",
                "source": "live: CoinGecko Pro /simple/token_price (solana)",
                "as_of": now,
            }

        liquidity: dict[str, Any] = {}
        try:
            pools_payload = self._get(f"/onchain/networks/solana/tokens/{token}/pools", {"page": "1"})
            pools = (pools_payload or {}).get("data") or []
            ranked = sorted(
                (p for p in pools if isinstance(p, dict)),
                key=lambda p: float(((p.get("attributes") or {}).get("reserve_in_usd") or 0)),
                reverse=True,
            )
            if ranked:
                top = (ranked[0].get("attributes") or {})
                liquidity["top_pool_liquidity_usd"] = {
                    "value": float(top.get("reserve_in_usd") or 0),
                    "unit": "USD",
                    "source": "live: GeckoTerminal on-chain pools (top pool by reserve)",
                    "as_of": now,
                }
                if top.get("name"):
                    liquidity["top_pool_name"] = {
                        "value": str(top["name"]),
                        "source": "live: GeckoTerminal on-chain pools (top pool by reserve)",
                        "as_of": now,
                    }
                liquidity["pools_considered"] = {
                    "value": len(pools),
                    "source": "live: GeckoTerminal on-chain pools (page 1)",
                    "as_of": now,
                }
                used_onchain = True
            else:
                missing.append("pool liquidity (no pools returned)")
        except LiveFetchError:
            missing.append("pool liquidity (live on-chain lookup failed)")

        holders: dict[str, Any] = {}
        security: dict[str, Any] = {}
        try:
            holders, security = self.rpc_adapter.fetch_checks(token, now)
            if "top_10_holder_share_pct" not in holders:
                missing.append("top-10 holder share (RPC returned no largest-account data)")
            if not security:
                missing.append("mint/freeze authority status (RPC returned no mint account)")
        except LiveFetchError:
            missing.append("holder concentration and mint/freeze authority (Solana RPC lookup failed)")

        return {
            "live": True,
            "token": {"name": name, "symbol": symbol, "network": "solana", "address": token},
            "generated_at": now,
            "sections": {
                "market": market,
                "liquidity": liquidity,
                "holders": holders,
                "security": security,
                "comparables": {},
            },
            "missing": missing,
            "attribution": LIVE_ATTRIBUTION if used_onchain else self.config.attribution,
        }


def load_fixture(path: Path = DEFAULT_FIXTURE) -> dict[str, Any]:
    with path.open(encoding="utf-8") as f:
        data = json.load(f)
    if not data.get("fixture"):
        raise ValueError(f"Refusing to render unlabelled fixture data: {path}")
    return data


def metric_line(label: str, metric: Any) -> str:
    if not isinstance(metric, dict) or metric.get("value") is None:
        source = metric.get("source") if isinstance(metric, dict) else None
        suffix = f" Source label: {source}." if source else ""
        return f"- **{label}:** Missing — not sourced; no figure invented.{suffix}"
    value = metric["value"]
    unit = metric.get("unit")
    rendered = f"{value} {unit}" if unit else str(value)
    source = metric.get("source", "unspecified source")
    as_of = metric.get("as_of", "unspecified time")
    return f"- **{label}:** {rendered} _(source: {source}; as of: {as_of})_"


def collect_traceability(data: dict[str, Any]) -> list[tuple[str, str, str]]:
    rows: list[tuple[str, str, str]] = []
    for section_name, section in (data.get("sections") or {}).items():
        if not isinstance(section, dict):
            continue
        for key, metric in section.items():
            if isinstance(metric, dict) and "value" in metric:
                rows.append(
                    (
                        f"{section_name}.{key}",
                        str(metric.get("source", "unspecified source")),
                        str(metric.get("as_of", "unspecified time")),
                    )
                )
    return rows


def observations(data: dict[str, Any]) -> list[str]:
    sections = data.get("sections") or {}
    liquidity = ((sections.get("liquidity") or {}).get("total_liquidity_usd") or {}).get("value")
    if liquidity is None:
        liquidity = ((sections.get("liquidity") or {}).get("top_pool_liquidity_usd") or {}).get("value")
    concentration = ((sections.get("holders") or {}).get("top_10_holder_share_pct") or {}).get("value")
    notes: list[str] = []
    if isinstance(liquidity, (int, float)) and liquidity < 50000:
        notes.append("Liquidity is below the local $50,000 review threshold; treat exit depth as a diligence question, not a verdict.")
    if isinstance(concentration, (int, float)) and concentration >= 50:
        notes.append("Top-10 holder concentration is at least 50%; holder distribution needs manual review.")
    if not notes:
        notes.append("No threshold observation triggered from the available sourced fields.")
    return notes


def render_memo(data: dict[str, Any]) -> str:
    token = data.get("token") or {}
    sections = data.get("sections") or {}
    is_fixture = bool(data.get("fixture"))
    lines: list[str] = []
    lines.append("# Long-Tail Ledger memo")
    lines.append("")
    if is_fixture:
        lines.append("> **SAMPLE DATA — fixture mode.** Figures below are illustrative sample data, not live market results and not a real token assessment.")
        lines.append("")
    elif data.get("live"):
        lines.append("> **LIVE DATA — sourced from the CoinGecko Pro API (see Traceability); not a recommendation.**")
        lines.append("")
    lines.append(f"- **Token:** {token.get('name', 'Missing — not sourced')} ({token.get('symbol', 'Missing')})")
    lines.append(f"- **Network:** {token.get('network', 'Missing — not sourced')}")
    lines.append(f"- **Address:** `{token.get('address', 'Missing — not sourced')}`")
    lines.append(f"- **Generated:** {data.get('generated_at', 'Missing — not sourced')}")
    lines.append("")

    section_titles = [
        ("market", "Market snapshot"),
        ("liquidity", "Liquidity and pools"),
        ("holders", "Holder concentration"),
        ("security", "Security flags"),
        ("comparables", "Same-category comparables"),
    ]
    for key, title in section_titles:
        lines.append(f"## {title}")
        section = sections.get(key)
        if not isinstance(section, dict) or not section:
            lines.append("- Missing — not sourced; no figure invented.")
        else:
            for metric_key, metric in section.items():
                label = metric_key.replace("_", " ").title()
                lines.append(metric_line(label, metric))
        lines.append("")

    lines.append("## Observations (not a recommendation)")
    for note in observations(data):
        lines.append(f"- {note}")
    lines.append("")

    missing = data.get("missing") or []
    lines.append("## Missing data")
    if missing:
        for item in missing:
            lines.append(f"- {item}: Missing — not sourced; no figure invented.")
    else:
        lines.append("- None declared by the data source.")
    lines.append("")

    lines.append("## Traceability")
    rows = collect_traceability(data)
    if rows:
        lines.append("| Field | Source label | As of |")
        lines.append("|---|---|---|")
        for field, source, as_of in rows:
            lines.append(f"| `{field}` | {source} | {as_of} |")
    else:
        lines.append("No sourced metrics were available.")
    lines.append("")

    lines.append("## Safety and attribution")
    lines.append("- Read-only by design: no trading, no custody, no private keys, no signing, no fund movement.")
    lines.append("- This memo is research support, not financial advice and not a buy/sell recommendation.")
    lines.append(f"- {data.get('attribution') or DEFAULT_ATTRIBUTION}")
    lines.append("")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Long-Tail Ledger read-only memo CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    fixture = sub.add_parser("fixture", help="render the labelled sample-data memo")
    fixture.add_argument("--fixture", type=Path, default=DEFAULT_FIXTURE)
    fixture.add_argument("--format", choices=["markdown", "json"], default="markdown")
    fixture.add_argument("--output", type=Path)

    live = sub.add_parser("live", help="fetch read-only live data from CoinGecko Pro and render the memo (key from COINGECKO_API_KEY env only)")
    live.add_argument("--token", required=True, help="Solana token mint address to look up")
    live.add_argument("--format", choices=["markdown", "json"], default="markdown")
    live.add_argument("--output", type=Path)

    sub.add_parser("check-config", help="validate live-mode env names without printing secret values")
    return parser


def _emit(data: dict[str, Any], args: argparse.Namespace) -> int:
    output = json.dumps(data, indent=2, ensure_ascii=False) if args.format == "json" else render_memo(data)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output + "\n", encoding="utf-8")
        print(f"Wrote {args.output}")
    else:
        print(output)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "fixture":
            return _emit(load_fixture(args.fixture), args)
        if args.command == "check-config":
            LiveConfig.from_env()
            print("Live configuration names are present. Secret values were not printed. Live fetching is enabled (read-only GET; key stays in the environment, never printed).")
            return 0
        if args.command == "live":
            adapter = LiveDataAdapter(LiveConfig.from_env())
            return _emit(adapter.fetch_token_data(args.token), args)
    except (ConfigError, LiveFetchError, ValueError, OSError, json.JSONDecodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
