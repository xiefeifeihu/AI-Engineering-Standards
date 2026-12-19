#!/usr/bin/env python3
"""Reference evaluator for STD-032 §1.3.2 HOTSPOT_TRAFFIC_GUARD contract."""
from __future__ import annotations

import ipaddress
from dataclasses import dataclass
from typing import Iterable, Optional, Set

HOTSPOT_DAILY_CAP_BYTES = 500 * 1024 * 1024  # 524,288,000 bytes (500 MiB)
HOTSPOT_WARN_80PCT_BYTES = 400 * 1024 * 1024  # 419,430,400 bytes (400 MiB)
HOTSPOT_MAX_TASK_PAYLOAD_BYTES = 256 * 1024  # 256 KiB plain-text JSON cap

TETHER_GATEWAY_NETWORKS = (
    ipaddress.ip_network("172.20.10.0/28"),    # Apple iOS Personal Hotspot
    ipaddress.ip_network("192.168.43.0/24"),   # Android Wi-Fi Hotspot
    ipaddress.ip_network("192.168.42.0/24"),   # Android USB Tethering
    ipaddress.ip_network("192.168.137.0/24"),  # Windows Mobile Hotspot / ICS
)

SUBSTRING_ALLOWLIST = ("xiefeifeihu", "zhoupa1188", "sxhz", "sxhzjf", "圣翔")
EXACT_ALLOWLIST = ("301", "301-5g")
TETHER_ADAPTER_KEYWORDS = ("rndis", "remote ndis", "bluetooth", "wwan", "cellular", "iphone", "android")


@dataclass(frozen=True)
class NetworkProbeSnapshot:
    is_wired_ethernet: bool = False
    adapter_description: str = ""
    ssid: str = ""
    bssid: str = ""
    gateway_ip: str = ""
    os_cost_type: str = "Unknown"  # Unrestricted | Fixed | Variable | Unknown


@dataclass(frozen=True)
class HotspotGuardDecision:
    network_cost_mode: str  # UNMETERED | METERED_HOTSPOT
    reason: str
    veto_triggered: bool
    background_sync_budget_bytes: int
    circuit_state: str  # CLOSED | HOTSPOT_WARN_80PCT | HOTSPOT_DAILY_CAP_CIRCUIT_OPEN
    can_claim_tasks: bool


def matches_ssid_allowlist(ssid: str) -> bool:
    norm = (ssid or "").strip().lower()
    if not norm:
        return False
    if norm in EXACT_ALLOWLIST:
        return True
    return any(tok in norm for tok in SUBSTRING_ALLOWLIST)


def _is_tether_gateway(gateway_ip: str) -> Optional[str]:
    raw = (gateway_ip or "").strip()
    if not raw:
        return None
    try:
        ip_obj = ipaddress.ip_address(raw)
    except ValueError:
        return None
    for net in TETHER_GATEWAY_NETWORKS:
        if ip_obj in net:
            return str(net)
    return None


def evaluate_hotspot_guard(
    probe: NetworkProbeSnapshot,
    daily_tx_rx_bytes: int = 0,
    trusted_router_bssids: Optional[Iterable[str]] = None,
) -> HotspotGuardDecision:
    trusted_bssids: Set[str] = {b.strip().lower() for b in (trusted_router_bssids or ()) if b and b.strip()}
    bssid_norm = (probe.bssid or "").strip().lower()
    bssid_trusted = bool(bssid_norm and bssid_norm in trusted_bssids)

    cost_norm = (probe.os_cost_type or "Unknown").strip().lower()
    adapter_norm = (probe.adapter_description or "").strip().lower()
    tether_subnet = _is_tether_gateway(probe.gateway_ip)

    # 1. HOTSPOT_VETO_OVERRIDES_SSID = True (Unconditional hardware/OS/gateway veto)
    mode = "METERED_HOTSPOT"
    reason = "DEFAULT_FAIL_CLOSED_UNKNOWN_NETWORK"
    veto = False

    if cost_norm in {"fixed", "variable", "metered"}:
        veto = True
        reason = f"VETO_OS_METERED_COST:{probe.os_cost_type}"
    elif any(k in adapter_norm for k in TETHER_ADAPTER_KEYWORDS):
        veto = True
        reason = f"VETO_TETHER_ADAPTER:{probe.adapter_description}"
    elif tether_subnet and not bssid_trusted:
        veto = True
        reason = f"VETO_TETHER_GATEWAY_SUBNET:{tether_subnet}"
    else:
        # 2. Allowlist check only when zero vetoes triggered
        if probe.is_wired_ethernet:
            mode = "UNMETERED"
            reason = "ALLOW_WIRED_ETHERNET"
        elif matches_ssid_allowlist(probe.ssid):
            mode = "UNMETERED"
            reason = f"ALLOW_SSID_WHITELIST:{probe.ssid.strip()}"

    if mode == "UNMETERED":
        return HotspotGuardDecision(
            network_cost_mode="UNMETERED",
            reason=reason,
            veto_triggered=False,
            background_sync_budget_bytes=-1,
            circuit_state="CLOSED",
            can_claim_tasks=True,
        )

    used = max(0, int(daily_tx_rx_bytes))
    if used >= HOTSPOT_DAILY_CAP_BYTES:
        c_state = "HOTSPOT_DAILY_CAP_CIRCUIT_OPEN"
        can_claim = False
    elif used >= HOTSPOT_WARN_80PCT_BYTES:
        c_state = "HOTSPOT_WARN_80PCT"
        can_claim = True
    else:
        c_state = "CLOSED"
        can_claim = True

    return HotspotGuardDecision(
        network_cost_mode="METERED_HOTSPOT",
        reason=reason,
        veto_triggered=veto,
        background_sync_budget_bytes=0,
        circuit_state=c_state,
        can_claim_tasks=can_claim,
    )
