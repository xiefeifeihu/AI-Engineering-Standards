import unittest
from pathlib import Path

from tools.hotspot_traffic_guard import (
    HOTSPOT_DAILY_CAP_BYTES,
    HOTSPOT_MAX_TASK_PAYLOAD_BYTES,
    NetworkProbeSnapshot,
    evaluate_hotspot_guard,
    matches_ssid_allowlist,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


class TestStd032DistributedCloudAnchorAndHotspotContract(unittest.TestCase):
    def test_normative_clauses_present_in_std002_and_std032(self) -> None:
        std002 = (REPO_ROOT / "standards/00-governance/STD-002-resource-ownership.md").read_text(encoding="utf-8")
        std032 = (REPO_ROOT / "standards/13-git-release/STD-032-release-engineering-contract.md").read_text(encoding="utf-8")
        self.assertIn("CLOUD_CONTROL_ANCHOR", std002)
        self.assertIn("STATELESS_COMPUTE_WORKER", std002)
        self.assertIn("127.0.0.1:8443", std002)
        self.assertIn("HOTSPOT_TRAFFIC_GUARD", std032)
        self.assertIn("HOTSPOT_VETO_OVERRIDES_SSID", std032)
        self.assertIn("524,288,000", std032)

    def test_ssid_allowlist_rules_case_insensitive_and_exact_301(self) -> None:
        for allowed in (
            "xiefeifeihu_5G",
            "HOME-XIEFEIFEIHU",
            "zhoupa1188",
            "ZhouPa1188-WiFi",
            "301",
            "301-5G",
            "301-5g",
            "SXHZ-Office",
            "sxhzjf_guest",
            "圣翔智联-5G",
        ):
            self.assertTrue(matches_ssid_allowlist(allowed), f"Expected allowlisted: {allowed}")

        # Exact match rule: 301_guest or 1301 must NOT match exact 301/301-5G!
        for rejected in ("", "301_guest", "1301", "Starbucks_WiFi", "ChinaMobile-5G"):
            self.assertFalse(matches_ssid_allowlist(rejected), f"Expected rejected: {rejected}")

    def test_same_name_phone_hotspot_veto_overrides_ssid_allowlist(self) -> None:
        # Personal iPhone hotspot named "xiefeifeihu的iPhone" with iOS gateway 172.20.10.1
        d_ios = evaluate_hotspot_guard(
            NetworkProbeSnapshot(
                is_wired_ethernet=False,
                adapter_description="Intel(R) Wi-Fi 6E AX211",
                ssid="xiefeifeihu的iPhone",
                gateway_ip="172.20.10.1",
                os_cost_type="Unrestricted",
            )
        )
        self.assertEqual(d_ios.network_cost_mode, "METERED_HOTSPOT")
        self.assertTrue(d_ios.veto_triggered)
        self.assertEqual(d_ios.background_sync_budget_bytes, 0)
        self.assertIn("172.20.10.0/28", d_ios.reason)

        # Android hotspot named "zhoupa1188" with gateway 192.168.43.1
        d_android = evaluate_hotspot_guard(
            NetworkProbeSnapshot(ssid="zhoupa1188", gateway_ip="192.168.43.1")
        )
        self.assertEqual(d_android.network_cost_mode, "METERED_HOTSPOT")
        self.assertTrue(d_android.veto_triggered)

        # USB RNDIS tethering pretending to be wired Ethernet
        d_rndis = evaluate_hotspot_guard(
            NetworkProbeSnapshot(
                is_wired_ethernet=True,
                adapter_description="Remote NDIS based Internet Sharing Device",
                gateway_ip="192.168.42.129",
            )
        )
        self.assertEqual(d_rndis.network_cost_mode, "METERED_HOTSPOT")
        self.assertTrue(d_rndis.veto_triggered)

        # OS Metered flag set on an allowlisted SSID
        d_os_metered = evaluate_hotspot_guard(
            NetworkProbeSnapshot(ssid="SXHZ", gateway_ip="192.168.10.1", os_cost_type="Fixed")
        )
        self.assertEqual(d_os_metered.network_cost_mode, "METERED_HOTSPOT")
        self.assertTrue(d_os_metered.veto_triggered)

    def test_legitimate_unmetered_broadband_and_500mb_circuit_breaker(self) -> None:
        self.assertEqual(HOTSPOT_DAILY_CAP_BYTES, 524_288_000)
        self.assertEqual(HOTSPOT_MAX_TASK_PAYLOAD_BYTES, 262_144)

        d_office = evaluate_hotspot_guard(
            NetworkProbeSnapshot(ssid="SXHZJF-5G", gateway_ip="192.168.10.1", os_cost_type="Unrestricted"),
            daily_tx_rx_bytes=900_000_000,
        )
        self.assertEqual(d_office.network_cost_mode, "UNMETERED")
        self.assertTrue(d_office.can_claim_tasks)

        probe_hotspot = NetworkProbeSnapshot(ssid="My5GHotspot", gateway_ip="172.20.10.1")
        d_warn = evaluate_hotspot_guard(probe_hotspot, daily_tx_rx_bytes=420 * 1024 * 1024)
        self.assertEqual(d_warn.circuit_state, "HOTSPOT_WARN_80PCT")
        self.assertTrue(d_warn.can_claim_tasks)

        d_open = evaluate_hotspot_guard(probe_hotspot, daily_tx_rx_bytes=500 * 1024 * 1024)
        self.assertEqual(d_open.circuit_state, "HOTSPOT_DAILY_CAP_CIRCUIT_OPEN")
        self.assertFalse(d_open.can_claim_tasks)
        self.assertEqual(d_open.background_sync_budget_bytes, 0)


if __name__ == "__main__":
    unittest.main()
