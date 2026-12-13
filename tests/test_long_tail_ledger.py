import json
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import long_tail_ledger as ledger  # noqa: E402

WSOL = "So11111111111111111111111111111111111111112"
FAKE_PRICE = {
    WSOL: {
        "usd": 60.95,
        "usd_market_cap": 33000000000,
        "usd_24h_vol": 1200000000,
        "usd_24h_change": 1.5,
    }
}
FAKE_TOKEN = {
    "data": {
        "id": "solana_" + WSOL,
        "type": "token",
        "attributes": {
            "address": WSOL,
            "name": "Wrapped SOL",
            "symbol": "SOL",
            "decimals": 9,
        },
    }
}
FAKE_POOLS = {
    "data": [
        {
            "id": "solana_pool_a",
            "type": "pool",
            "attributes": {"name": "Raydium SOL / USDC", "reserve_in_usd": "45000000"},
        },
        {
            "id": "solana_pool_b",
            "type": "pool",
            "attributes": {"name": "Orca SOL / USDC", "reserve_in_usd": "12000000"},
        },
    ]
}


def fake_transport_factory(fail_paths=None):
    """Fake CoinGecko transport: records calls, returns canned payloads, no network."""
    fail_paths = fail_paths or {}
    calls = []

    def transport(method, url, headers):
        calls.append((method, url, dict(headers)))
        if "/simple/token_price/solana" in url:
            if fail_paths.get("price"):
                return 404, {"error": "not found"}
            return 200, FAKE_PRICE
        if "/pools?" in url or url.rstrip("/").endswith("/pools"):
            if fail_paths.get("pools"):
                return 404, {"error": "not found"}
            return 200, FAKE_POOLS
        if "/onchain/networks/solana/tokens/" in url:
            if fail_paths.get("token"):
                return 404, {"error": "not found"}
            return 200, FAKE_TOKEN
        return 404, {"error": "unknown path in fake transport"}

    transport.calls = calls
    return transport


FAKE_RPC_RESULTS = {
    "getAccountInfo": {"value": {"data": {"parsed": {"info": {
        "mintAuthority": None, "freezeAuthority": None, "decimals": 9}}}}},
    "getTokenSupply": {"value": {"uiAmount": 1000.0, "decimals": 9}},
    "getTokenLargestAccounts": {"value": [
        {"address": "A", "uiAmount": 300.0}, {"address": "B", "uiAmount": 200.0}]},
}


def fake_rpc_adapter(fail=False):
    def transport(url, payload):
        if fail:
            return 500, {"error": "boom"}
        return 200, {"jsonrpc": "2.0", "id": 1, "result": FAKE_RPC_RESULTS[payload["method"]]}
    return ledger.SolanaRpcAdapter("https://rpc.example", transport=transport)


class LongTailLedgerTests(unittest.TestCase):
    def test_fixture_memo_labels_sample_traceability_missing_and_safety(self):
        memo = ledger.render_memo(ledger.load_fixture())
        self.assertIn("SAMPLE DATA", memo)
        self.assertIn("not live market results", memo)
        self.assertIn("Traceability", memo)
        self.assertIn("fixture: CoinGecko-like market snapshot (sample)", memo)
        self.assertIn("Missing — not sourced; no figure invented", memo)
        self.assertIn("Read-only by design", memo)
        self.assertIn("not financial advice", memo)
        self.assertIn("Data provided by CoinGecko (https://www.coingecko.com) — Powered by CoinGecko API (https://www.coingecko.com/en/api/)", memo)

    def test_missing_metric_is_not_invented(self):
        data = {
            "fixture": True,
            "token": {"name": "T", "symbol": "T", "network": "solana", "address": "SAMPLE"},
            "sections": {"market": {"price_usd": {"value": None, "source": "fixture: missing"}}},
            "missing": ["price"],
        }
        memo = ledger.render_memo(data)
        self.assertIn("Price Usd:** Missing", memo)
        self.assertNotIn("Price Usd:** 0", memo)

    def test_live_config_missing_fails_clearly_without_secret_values(self):
        with self.assertRaises(ledger.ConfigError) as ctx:
            ledger.LiveConfig.from_env({})
        message = str(ctx.exception)
        self.assertIn("COINGECKO_API_KEY", message)
        self.assertIn("never commit real keys", message)

    def test_live_fetch_with_fake_transport_builds_live_memo_data(self):
        transport = fake_transport_factory()
        config = ledger.LiveConfig.from_env({"COINGECKO_API_KEY": "test-key-value"})
        adapter = ledger.LiveDataAdapter(config, transport=transport, rpc_adapter=fake_rpc_adapter())
        data = adapter.fetch_token_data(WSOL)
        self.assertTrue(data["live"])
        self.assertEqual(data["token"]["name"], "Wrapped SOL")
        self.assertEqual(data["token"]["symbol"], "SOL")
        market = data["sections"]["market"]
        self.assertEqual(market["price_usd"]["value"], 60.95)
        self.assertEqual(market["market_cap_usd"]["value"], 33000000000)
        self.assertIn("live: CoinGecko Pro", market["price_usd"]["source"])
        liquidity = data["sections"]["liquidity"]
        self.assertEqual(liquidity["top_pool_liquidity_usd"]["value"], 45000000)
        self.assertEqual(liquidity["top_pool_name"]["value"], "Raydium SOL / USDC")
        self.assertIn("holder count", data["missing"])
        self.assertEqual(data["sections"]["holders"]["top_10_holder_share_pct"]["value"], 50.0)
        self.assertEqual(data["sections"]["security"]["mint_authority"]["value"], "none (revoked)")
        self.assertEqual(data["sections"]["security"]["freeze_authority"]["value"], "none (revoked)")
        self.assertIn("On-chain data provided by GeckoTerminal", data["attribution"])
        memo = ledger.render_memo(data)
        self.assertIn("LIVE DATA", memo)
        self.assertNotIn("SAMPLE DATA", memo)
        self.assertIn("GeckoTerminal", memo)
        # Three read-only GETs, key in header only, never in the URL.
        self.assertEqual(len(transport.calls), 3)
        for method, url, headers in transport.calls:
            self.assertEqual(method, "GET")
            self.assertNotIn("test-key-value", url)
            self.assertNotIn("CG-", url)
            self.assertEqual(headers["x-cg-pro-api-key"], "test-key-value")

    def test_live_fetch_price_failure_fails_clearly(self):
        transport = fake_transport_factory(fail_paths={"price": True})
        config = ledger.LiveConfig.from_env({"COINGECKO_API_KEY": "test-key-value"})
        adapter = ledger.LiveDataAdapter(config, transport=transport, rpc_adapter=fake_rpc_adapter())
        with self.assertRaises(ledger.LiveFetchError) as ctx:
            adapter.fetch_token_data(WSOL)
        message = str(ctx.exception)
        self.assertIn("/simple/token_price/solana", message)
        self.assertNotIn("test-key-value", message)

    def test_live_fetch_degrades_when_onchain_fails(self):
        transport = fake_transport_factory(fail_paths={"token": True, "pools": True})
        config = ledger.LiveConfig.from_env({"COINGECKO_API_KEY": "test-key-value"})
        adapter = ledger.LiveDataAdapter(config, transport=transport, rpc_adapter=fake_rpc_adapter())
        data = adapter.fetch_token_data(WSOL)
        self.assertEqual(data["sections"]["market"]["price_usd"]["value"], 60.95)
        self.assertEqual(data["token"]["name"], "Missing — not sourced")
        self.assertEqual(data["sections"]["liquidity"], {})
        self.assertTrue(any("on-chain lookup failed" in item for item in data["missing"]))
        # Without on-chain data the GeckoTerminal line is not claimed.
        self.assertNotIn("GeckoTerminal", data["attribution"])

    def test_live_fetch_degrades_when_rpc_fails(self):
        transport = fake_transport_factory()
        config = ledger.LiveConfig.from_env({"COINGECKO_API_KEY": "test-key-value"})
        adapter = ledger.LiveDataAdapter(config, transport=transport, rpc_adapter=fake_rpc_adapter(fail=True))
        data = adapter.fetch_token_data(WSOL)
        self.assertEqual(data["sections"]["holders"], {})
        self.assertTrue(any("Solana RPC lookup failed" in item for item in data["missing"]))

    def test_cli_fixture_smoke(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "long_tail_ledger.py"), "fixture"],
            check=True,
            capture_output=True,
            text=True,
        )
        self.assertIn("# Long-Tail Ledger memo", proc.stdout)
        self.assertIn("SAMPLE DATA", proc.stdout)

    def test_cli_live_without_config_exits_2(self):
        env = {k: v for k, v in os.environ.items() if k != "COINGECKO_API_KEY"}
        proc = subprocess.run(
            [sys.executable, str(ROOT / "long_tail_ledger.py"), "live", "--token", "SAMPLE"],
            capture_output=True,
            text=True,
            env=env,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("COINGECKO_API_KEY", proc.stderr)

    def test_env_example_has_placeholders_only(self):
        text = (ROOT / ".env.example").read_text(encoding="utf-8")
        self.assertIn("COINGECKO_API_KEY=replace-with-your-key", text)
        self.assertIn("SOLANA_RPC_URL=https://your-read-only-rpc.example", text)
        self.assertIn("LONG_TAIL_LEDGER_DATA_ATTRIBUTION=Data provided by CoinGecko (https://www.coingecko.com)", text)
        self.assertNotIn("CG-", text)

    def test_sample_memo_file_matches_current_render_byte_for_byte(self):
        import tempfile

        data = ledger.load_fixture()
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "memo.md"
            proc = subprocess.run(
                [sys.executable, str(ROOT / "long_tail_ledger.py"), "fixture", "--output", str(out_path)],
                check=True,
                capture_output=True,
                text=True,
            )
            self.assertIn("Wrote", proc.stdout)
            written = out_path.read_bytes()
        # --output writes render_memo() plus one trailing newline.
        self.assertEqual(written, (ledger.render_memo(data) + "\n").encode("utf-8"))
        # The archived sample is the current render, not a stale copy.
        self.assertEqual(written, (ROOT / "samples" / "sample_memo.md").read_bytes())


    def test_no_secret_patterns_anywhere_in_package(self):
        key_like = re.compile(r"CG-[A-Za-z0-9]{10,}")
        assigned_secret = re.compile(
            r"""(?i)(api[_-]?key|secret|token)\s*[:=]\s*['"]?([A-Za-z0-9_\-./]{16,})['"]?"""
        )
        placeholders = ("replace-with-your-key", "your-read-only-rpc.example", "example")
        checked = 0
        for path in sorted(ROOT.rglob("*")):
            if path.is_dir() or "__pycache__" in path.parts or path.suffix == ".pyc":
                continue
            if path.name in {".gitignore"}:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            checked += 1
            self.assertIsNone(key_like.search(text), f"key-like CG- pattern in {path}")
            for match in assigned_secret.finditer(text):
                value = match.group(2)
                self.assertTrue(
                    any(p in value for p in placeholders),
                    f"possible assigned secret in {path}: {match.group(0)[:80]}",
                )
        self.assertGreater(checked, 5, "secret scan should cover the package files")


if __name__ == "__main__":
    unittest.main()
