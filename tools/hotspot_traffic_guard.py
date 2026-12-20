#!/usr/bin/env python3
"""Reference policy evaluator for STD-032 §1.3.2 HOTSPOT_TRAFFIC_GUARD & 3-2-1 Encrypted Backup.

Architectural Boundary Statement (STD-032 §1.3.2 Invariant 12):
- This module (`tools/hotspot_traffic_guard.py`) in `AI-Engineering-Standards` is a
  deterministic **reference policy evaluator and budget/reservation state machine**
  (`EVALUATOR_ROLE = "REFERENCE_POLICY_EVALUATOR"`).
- It is NOT an OS kernel packet filter, NIC driver shaper, or physical radio byte interceptor.
- Downstream runtime metering executors (such as `hub-worker-agent` and sync wrappers) are
  responsible for binding live OS/socket byte counters, enforcing chunked mid-stream transfer
  checkpoints, and persisting state snapshots across process restarts.
- Stopping new task claims at `HOTSPOT_DAILY_CAP_BYTES` (`500,000,000` decimal bytes) bounds
  controlled worker business traffic and MUST NEVER be misrepresented as guaranteeing
  "zero physical link overshoot", because TCP retransmissions, TLS/WireGuard framing overhead,
  minimal circuit-open lease-release control heartbeats, and non-worker OS processes share the
  physical link.

Candidate Unit Alignment Note (`524288000 -> 500000000`):
- Early unreleased `Std-032` candidate drafts used binary `500 * 1024 * 1024` (`524,288,000`
  bytes, 500 MiB) and `400 * 1024 * 1024` (`419,430,400` bytes, 400 MiB).
- Per `v3.3.0` candidate consolidation, `HOTSPOT_DAILY_CAP_BYTES` is standardized to decimal
  SI `500,000,000` bytes (`500 MB/天`) and the 80% warning threshold to `400,000,000` bytes
  (`400 MB/天`) to match telecom carrier decimal billing units with a stricter safety margin.
  No historical released records (`v3.2.0`–`v3.2.2`) are altered.
"""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import ipaddress
import json
import os
import re
import threading
import time
import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Mapping, Optional, Sequence, Set, Tuple

EVALUATOR_ROLE = "REFERENCE_POLICY_EVALUATOR"

# Decimal SI thresholds (500 MB/day = 500,000,000 bytes; 80% warning = 400,000,000 bytes).
HOTSPOT_DAILY_CAP_BYTES = 500_000_000
HOTSPOT_WARN_80PCT_BYTES = 400_000_000
LEGACY_CANDIDATE_DRAFT_MIB_CAP_BYTES = 524_288_000  # Traceability constant only; never enforced.

HOTSPOT_MAX_TASK_PAYLOAD_BYTES = 256 * 1024  # 262,144 bytes (256 KiB) hotspot attachment/payload cap
HOTSPOT_CIRCUIT_OPEN_CONTROL_HEARTBEAT_MAX_BYTES = 4_096  # Minimal lease/status control traffic cap
HOTSPOT_VETO_OVERRIDES_SSID = True

BEIJING_TZ = timezone(timedelta(hours=8), name="Asia/Shanghai")

TETHER_GATEWAY_NETWORKS = (
    ipaddress.ip_network("172.20.10.0/28"),    # Apple iOS Personal Hotspot
    ipaddress.ip_network("192.168.43.0/24"),   # Android Wi-Fi Hotspot
    ipaddress.ip_network("192.168.42.0/24"),   # Android USB Tethering
    ipaddress.ip_network("192.168.137.0/24"),  # Windows Mobile Hotspot / ICS
)

SUBSTRING_ALLOWLIST = ("xiefeifeihu", "zhoupa1188", "sxhz", "sxhzjf", "圣翔")
EXACT_ALLOWLIST = ("301", "301-5g")
TETHER_ADAPTER_KEYWORDS = (
    "rndis",
    "remote ndis",
    "bluetooth",
    "bthpan",
    "wwan",
    "cellular",
    "mobile broadband",
    "iphone",
    "android",
    "tether",
)
METERED_OS_COST_TYPES = {
    "fixed",
    "variable",
    "metered",
    "roaming",
    "approachingdatalimit",
    "approaching_data_limit",
    "overdatalimit",
    "over_data_limit",
    "restricted",
}

HEX_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
HEX_COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
ALLOWED_PUBLIC_KEY_ENCRYPTION_ALGORITHMS = {
    "AGE_X25519_CHACHA20POLY1305",
    "RSA_OAEP_AES_256_GCM",
    "ECIES_AES_256_GCM",
    "X25519_AES_256_GCM",
}

LOGICAL_STORAGE_TIER_LABELS = frozenset(
    (
        "hot",
        "warm",
        "cold",
        "archive",
        "archived",
        "live",
        "primary",
        "primary_live",
        "secondary",
        "backup",
        "snapshot",
        "offline",
        "offline_isolated",
        "online",
        "nearline",
        "standard",
        "infrequent_access",
        "glacier",
        "tier1",
        "tier2",
        "tier3",
        "tier_1",
        "tier_2",
        "tier_3",
        "tier-1",
        "tier-2",
        "tier-3",
        "local_dir",
        "backup_dir",
        "archive_dir",
        "snapshot_dir",
        "subdir",
        "dir1",
        "dir2",
        "folder1",
        "folder2",
    )
)
ALLOWED_PHYSICAL_MEDIUM_TYPES = frozenset(
    (
        "NVME_SSD",
        "SATA_SSD",
        "SAS_SSD",
        "HDD",
        "CLOUD_BLOCK_VOLUME",
        "OBJECT_STORAGE",
        "NAS_ARRAY",
        "SAN_LUN",
        "TAPE",
        "REMOVABLE_COLD_DRIVE",
    )
)


@dataclass(frozen=True)
class NetworkProbeSnapshot:
    is_wired_ethernet: bool = False
    adapter_description: Optional[str] = ""
    ssid: Optional[str] = ""
    bssid: Optional[str] = ""
    gateway_ip: Optional[str] = ""
    os_cost_type: Optional[str] = "Unknown"  # Unrestricted | Fixed | Variable | Unknown | Roaming
    risk_telemetry_complete: bool = True
    has_active_veto: bool = False
    coexisting_adapter_descriptions: Tuple[str, ...] = ()
    coexisting_gateway_ips: Tuple[str, ...] = ()
    coexisting_os_cost_types: Tuple[str, ...] = ()
    coexisting_probes: Tuple["NetworkProbeSnapshot", ...] = ()


@dataclass(frozen=True)
class HotspotGuardDecision:
    network_cost_mode: str  # UNMETERED | METERED_HOTSPOT
    reason: str
    veto_triggered: bool
    background_sync_budget_bytes: int
    circuit_state: str  # CLOSED | HOTSPOT_WARN_80PCT | HOTSPOT_DAILY_CAP_CIRCUIT_OPEN
    can_claim_tasks: bool
    used_bytes: int = 0
    reserved_in_flight_bytes: int = 0
    effective_committed_bytes: int = 0
    remaining_budget_bytes: int = HOTSPOT_DAILY_CAP_BYTES
    accounting_subject_id: str = "default-stateless-worker"
    anomaly_detected: bool = False
    control_traffic_cap_bytes: int = HOTSPOT_CIRCUIT_OPEN_CONTROL_HEARTBEAT_MAX_BYTES
    evaluator_role: str = EVALUATOR_ROLE


@dataclass(frozen=True)
class TaskBudgetReservation:
    task_run_id: str
    reserved_bytes: int
    consumed_midstream_tx_bytes: int = 0
    consumed_midstream_rx_bytes: int = 0
    claimed_at_utc: str = ""
    network_cost_mode_at_claim: str = "METERED_HOTSPOT"
    requires_hotspot_recheck: bool = False
    hotspot_reserved_bytes: Optional[int] = None
    hotspot_consumed_tx_bytes: Optional[int] = None
    hotspot_consumed_rx_bytes: Optional[int] = None
    prior_days_hotspot_tx_bytes: int = 0
    prior_days_hotspot_rx_bytes: int = 0
    nic_epoch_base_hotspot_tx_bytes: int = 0
    nic_epoch_base_hotspot_rx_bytes: int = 0
    hotspot_in_flight_chunk_bytes: int = 0
    chunk_base_observed_total_bytes: Optional[int] = None
    last_stream_mode: str = ""
    touched_hotspot_since_last_checkpoint: bool = False
    nic_attributed_ceiling_tx_bytes: int = 0
    nic_attributed_ceiling_rx_bytes: int = 0

    @property
    def resolved_hotspot_reserved_bytes(self) -> int:
        if self.hotspot_reserved_bytes is not None:
            return self.hotspot_reserved_bytes
        return self.reserved_bytes if self.network_cost_mode_at_claim == "METERED_HOTSPOT" else 0

    @property
    def resolved_hotspot_consumed_tx_bytes(self) -> int:
        if self.hotspot_consumed_tx_bytes is not None:
            return self.hotspot_consumed_tx_bytes
        return self.consumed_midstream_tx_bytes if self.network_cost_mode_at_claim == "METERED_HOTSPOT" else 0

    @property
    def resolved_hotspot_consumed_rx_bytes(self) -> int:
        if self.hotspot_consumed_rx_bytes is not None:
            return self.hotspot_consumed_rx_bytes
        return self.consumed_midstream_rx_bytes if self.network_cost_mode_at_claim == "METERED_HOTSPOT" else 0

    @property
    def resolved_last_stream_mode(self) -> str:
        return self.last_stream_mode or self.network_cost_mode_at_claim

    @property
    def consumed_midstream_total_bytes(self) -> int:
        return self.consumed_midstream_tx_bytes + self.consumed_midstream_rx_bytes

    @property
    def hotspot_consumed_total_bytes(self) -> int:
        return self.resolved_hotspot_consumed_tx_bytes + self.resolved_hotspot_consumed_rx_bytes

    @property
    def prior_days_hotspot_total_bytes(self) -> int:
        return self.prior_days_hotspot_tx_bytes + self.prior_days_hotspot_rx_bytes

    @property
    def current_day_hotspot_consumed_tx_bytes(self) -> int:
        return max(0, self.resolved_hotspot_consumed_tx_bytes - self.prior_days_hotspot_tx_bytes)

    @property
    def current_day_hotspot_consumed_rx_bytes(self) -> int:
        return max(0, self.resolved_hotspot_consumed_rx_bytes - self.prior_days_hotspot_rx_bytes)

    @property
    def current_day_hotspot_consumed_bytes(self) -> int:
        return self.current_day_hotspot_consumed_tx_bytes + self.current_day_hotspot_consumed_rx_bytes

    @property
    def current_day_hotspot_reserved_bytes(self) -> int:
        return max(0, self.resolved_hotspot_reserved_bytes - self.prior_days_hotspot_total_bytes)

    @property
    def current_nic_epoch_hotspot_consumed_tx_bytes(self) -> int:
        return max(0, self.resolved_hotspot_consumed_tx_bytes - self.nic_epoch_base_hotspot_tx_bytes)

    @property
    def current_nic_epoch_hotspot_consumed_rx_bytes(self) -> int:
        return max(0, self.resolved_hotspot_consumed_rx_bytes - self.nic_epoch_base_hotspot_rx_bytes)

    @property
    def hotspot_effective_footprint_bytes(self) -> int:
        return max(
            self.current_day_hotspot_reserved_bytes,
            self.current_day_hotspot_consumed_bytes + self.hotspot_in_flight_chunk_bytes,
        )

    @property
    def effective_footprint_bytes(self) -> int:
        if (
            self.network_cost_mode_at_claim == "METERED_HOTSPOT"
            or self.resolved_hotspot_reserved_bytes > 0
            or self.hotspot_consumed_total_bytes > 0
            or self.hotspot_in_flight_chunk_bytes > 0
        ):
            return self.hotspot_effective_footprint_bytes
        return max(self.reserved_bytes, self.consumed_midstream_total_bytes)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_run_id": self.task_run_id,
            "reserved_bytes": self.reserved_bytes,
            "consumed_midstream_tx_bytes": self.consumed_midstream_tx_bytes,
            "consumed_midstream_rx_bytes": self.consumed_midstream_rx_bytes,
            "claimed_at_utc": self.claimed_at_utc,
            "network_cost_mode_at_claim": self.network_cost_mode_at_claim,
            "requires_hotspot_recheck": self.requires_hotspot_recheck,
            "hotspot_reserved_bytes": self.resolved_hotspot_reserved_bytes,
            "hotspot_consumed_tx_bytes": self.resolved_hotspot_consumed_tx_bytes,
            "hotspot_consumed_rx_bytes": self.resolved_hotspot_consumed_rx_bytes,
            "prior_days_hotspot_tx_bytes": self.prior_days_hotspot_tx_bytes,
            "prior_days_hotspot_rx_bytes": self.prior_days_hotspot_rx_bytes,
            "nic_epoch_base_hotspot_tx_bytes": self.nic_epoch_base_hotspot_tx_bytes,
            "nic_epoch_base_hotspot_rx_bytes": self.nic_epoch_base_hotspot_rx_bytes,
            "hotspot_in_flight_chunk_bytes": self.hotspot_in_flight_chunk_bytes,
            "chunk_base_observed_total_bytes": self.chunk_base_observed_total_bytes,
            "last_stream_mode": self.resolved_last_stream_mode,
            "touched_hotspot_since_last_checkpoint": self.touched_hotspot_since_last_checkpoint,
            "nic_attributed_ceiling_tx_bytes": self.nic_attributed_ceiling_tx_bytes,
            "nic_attributed_ceiling_rx_bytes": self.nic_attributed_ceiling_rx_bytes,
        }


@dataclass(frozen=True)
class TaskClaimDecision:
    accepted: bool
    reason: str
    task_run_id: str
    reserved_bytes: int
    guard_decision: HotspotGuardDecision
    state_revision: int


@dataclass(frozen=True)
class MidstreamRecheckDecision:
    allow_continue: bool
    action: str  # CONTINUE | PAUSE_AND_CHECKPOINT_OUTBOX | ABORT_BACKGROUND_SYNC_ON_HOTSPOT | FAIL_CLOSED_ABORT
    reason: str
    guard_decision: HotspotGuardDecision
    stream_consumed_bytes: int
    projected_committed_bytes: int


@dataclass(frozen=True)
class BackupContractEvaluation:
    valid: bool
    backup_generation_status: str
    restore_verification_status: str
    overall_ready: bool
    violations: Tuple[str, ...] = ()


def beijing_accounting_day(ts: datetime) -> str:
    """Return canonical YYYY-MM-DD in Beijing natural day (UTC+08:00). Rejects naive datetimes."""
    if not isinstance(ts, datetime) or ts.tzinfo is None or ts.utcoffset() is None:
        raise ValueError("TIMEZONE_AWARE_DATETIME_REQUIRED")
    return ts.astimezone(BEIJING_TZ).strftime("%Y-%m-%d")


def _format_utc_iso(ts: datetime) -> str:
    if not isinstance(ts, datetime) or ts.tzinfo is None or ts.utcoffset() is None:
        raise ValueError("TIMEZONE_AWARE_DATETIME_REQUIRED")
    return ts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _parse_utc_iso(raw: str) -> datetime:
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("INVALID_UTC_TIMESTAMP")
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("NAIVE_TIMESTAMP_FORBIDDEN")
    return dt.astimezone(timezone.utc)


def _validate_non_negative_int(value: Any, field_name: str) -> Tuple[bool, int, Optional[str]]:
    """Validate integer byte counter strictly without clamping negative values to zero."""
    if value is None:
        return False, 0, f"FAIL_CLOSED_TELEMETRY_UNAVAILABLE:{field_name}"
    if isinstance(value, bool) or not isinstance(value, int):
        return False, 0, f"FAIL_CLOSED_INVALID_BYTE_TYPE:{field_name}"
    if value < 0:
        return False, 0, f"FAIL_CLOSED_NEGATIVE_BYTES:{field_name}={value}"
    return True, value, None


def matches_ssid_allowlist(ssid: Optional[str]) -> bool:
    norm = (ssid or "").strip().lower()
    if not norm:
        return False
    if norm in EXACT_ALLOWLIST:
        return True
    return any(tok in norm for tok in SUBSTRING_ALLOWLIST)


def _parse_ip(gateway_ip: Optional[str]) -> Optional[ipaddress._BaseAddress]:
    raw = (gateway_ip or "").strip()
    if not raw:
        return None
    try:
        return ipaddress.ip_address(raw)
    except ValueError:
        return None


def _is_tether_gateway(gateway_ip: Optional[str]) -> Optional[str]:
    ip_obj = _parse_ip(gateway_ip)
    if ip_obj is None:
        return None
    for net in TETHER_GATEWAY_NETWORKS:
        if ip_obj in net:
            return str(net)
    return None


def _contains_tether_adapter_keyword(adapter_description: Optional[str]) -> bool:
    adapter_norm = (adapter_description or "").strip().lower()
    if not adapter_norm:
        return False
    return any(k in adapter_norm for k in TETHER_ADAPTER_KEYWORDS)


def _classify_network_probe(
    probe: Optional[NetworkProbeSnapshot],
    trusted_bssids: Set[str],
) -> Tuple[str, str, bool]:
    """Evaluate 4 hotspot detection rules with HOTSPOT_VETO_OVERRIDES_SSID=True & fail-closed telemetry."""
    if probe is None:
        return "METERED_HOTSPOT", "FAIL_CLOSED_MISSING_NETWORK_PROBE", False

    bssid_norm = (probe.bssid or "").strip().lower()
    bssid_trusted = bool(not probe.is_wired_ethernet and bssid_norm and bssid_norm in trusted_bssids)

    cost_raw = "" if probe.os_cost_type is None else probe.os_cost_type.strip()
    cost_norm = cost_raw.lower()
    tether_subnet = _is_tether_gateway(probe.gateway_ip)

    # 1. Unconditional Veto Evaluation (HOTSPOT_VETO_OVERRIDES_SSID = True)
    if probe.has_active_veto:
        return "METERED_HOTSPOT", "VETO_EXPLICIT_ACTIVE_SIGNAL", True
    if cost_norm in METERED_OS_COST_TYPES:
        return "METERED_HOTSPOT", f"VETO_OS_METERED_COST:{cost_raw}", True
    if _contains_tether_adapter_keyword(probe.adapter_description):
        return "METERED_HOTSPOT", f"VETO_TETHER_ADAPTER:{probe.adapter_description}", True
    if tether_subnet and not bssid_trusted:
        return "METERED_HOTSPOT", f"VETO_TETHER_GATEWAY_SUBNET:{tether_subnet}", True

    # Coexisting multi-interface / secondary adapter veto evaluation
    for co_cost in probe.coexisting_os_cost_types or ():
        if (co_cost or "").strip().lower() in METERED_OS_COST_TYPES:
            return "METERED_HOTSPOT", f"VETO_COEXISTING_OS_METERED_COST:{co_cost}", True
    for co_adapter in probe.coexisting_adapter_descriptions or ():
        if _contains_tether_adapter_keyword(co_adapter):
            return "METERED_HOTSPOT", f"VETO_COEXISTING_TETHER_ADAPTER:{co_adapter}", True
    for co_gw in probe.coexisting_gateway_ips or ():
        co_subnet = _is_tether_gateway(co_gw)
        if co_subnet:
            return "METERED_HOTSPOT", f"VETO_COEXISTING_TETHER_GATEWAY:{co_subnet}", True
    for co_probe in probe.coexisting_probes or ():
        co_mode, co_reason, co_veto = _classify_network_probe(co_probe, trusted_bssids)
        if co_veto or co_mode != "UNMETERED":
            return (
                "METERED_HOTSPOT",
                f"VETO_COEXISTING_INTERFACE_RISK:{co_reason}",
                True,
            )

    # 2. Missing Risk Telemetry Fail-Closed Check (never upgrade unknown/incomplete telemetry to UNMETERED)
    if not probe.risk_telemetry_complete:
        return "METERED_HOTSPOT", "FAIL_CLOSED_INCOMPLETE_RISK_TELEMETRY", False
    if probe.adapter_description is None or not probe.adapter_description.strip():
        if probe.adapter_description is not None and probe.is_wired_ethernet:
            return "METERED_HOTSPOT", "FAIL_CLOSED_MISSING_RISK_TELEMETRY:wired_adapter_description", False
        return "METERED_HOTSPOT", "FAIL_CLOSED_MISSING_RISK_TELEMETRY:adapter_description", False
    if _parse_ip(probe.gateway_ip) is None:
        return "METERED_HOTSPOT", "FAIL_CLOSED_MISSING_RISK_TELEMETRY:gateway_ip", False
    if cost_norm != "unrestricted":
        return "METERED_HOTSPOT", f"FAIL_CLOSED_UNKNOWN_OS_COST_TYPE:{cost_raw or 'EMPTY'}", False

    # 3. Allowlist Check (only reached when ALL risk telemetry is verified and ZERO vetoes fired)
    if probe.is_wired_ethernet:
        return "UNMETERED", "ALLOW_WIRED_ETHERNET", False
    if matches_ssid_allowlist(probe.ssid):
        return "UNMETERED", f"ALLOW_SSID_WHITELIST:{(probe.ssid or '').strip()}", False

    return "METERED_HOTSPOT", "DEFAULT_FAIL_CLOSED_UNKNOWN_NETWORK", False


def evaluate_hotspot_guard(
    probe: Optional[NetworkProbeSnapshot],
    daily_tx_rx_bytes: Optional[int] = 0,
    trusted_router_bssids: Optional[Iterable[str]] = None,
    *,
    tx_bytes: Optional[int] = None,
    rx_bytes: Optional[int] = None,
    reserved_in_flight_bytes: int = 0,
    estimated_task_bytes: int = 0,
    attachment_sync_bytes: int = 0,
    is_background_high_traffic_job: bool = False,
    accounting_subject_id: str = "default-stateless-worker",
    telemetry_available: bool = True,
) -> HotspotGuardDecision:
    """Evaluate network cost mode, circuit-breaker state, and task claim eligibility."""
    subject = (accounting_subject_id or "").strip()
    trusted_bssids: Set[str] = {
        b.strip().lower() for b in (trusted_router_bssids or ()) if b and b.strip()
    }
    mode, reason, veto = _classify_network_probe(probe, trusted_bssids)

    # Validate explicit accounting subject & telemetry availability
    anomaly_error: Optional[str] = None
    if not subject:
        anomaly_error = "FAIL_CLOSED_MISSING_ACCOUNTING_SUBJECT"
    elif not telemetry_available or probe is None:
        anomaly_error = "FAIL_CLOSED_TELEMETRY_UNAVAILABLE"

    # Validate bidirectional tx_bytes + rx_bytes or aggregate daily_tx_rx_bytes (NEVER clamp negatives!)
    used_bytes = 0
    if anomaly_error is None:
        if tx_bytes is not None or rx_bytes is not None:
            if tx_bytes is None or rx_bytes is None:
                anomaly_error = "FAIL_CLOSED_INCOMPLETE_BIDIRECTIONAL_BYTES"
            else:
                ok_tx, v_tx, err_tx = _validate_non_negative_int(tx_bytes, "tx_bytes")
                ok_rx, v_rx, err_rx = _validate_non_negative_int(rx_bytes, "rx_bytes")
                if not ok_tx:
                    anomaly_error = err_tx
                elif not ok_rx:
                    anomaly_error = err_rx
                else:
                    used_bytes = v_tx + v_rx
                    if daily_tx_rx_bytes not in (0, None, used_bytes):
                        anomaly_error = "FAIL_CLOSED_CONFLICTING_BYTE_COUNTERS"
        else:
            ok_total, v_total, err_total = _validate_non_negative_int(
                daily_tx_rx_bytes, "daily_tx_rx_bytes"
            )
            if not ok_total:
                anomaly_error = err_total
            else:
                used_bytes = v_total

    ok_res, v_res, err_res = _validate_non_negative_int(
        reserved_in_flight_bytes, "reserved_in_flight_bytes"
    )
    if anomaly_error is None and not ok_res:
        anomaly_error = err_res

    ok_est, v_est, err_est = _validate_non_negative_int(
        estimated_task_bytes, "estimated_task_bytes"
    )
    if anomaly_error is None and not ok_est:
        anomaly_error = err_est

    ok_att, v_att, err_att = _validate_non_negative_int(
        attachment_sync_bytes, "attachment_sync_bytes"
    )
    if anomaly_error is None and not ok_att:
        anomaly_error = err_att

    if anomaly_error is not None:
        return HotspotGuardDecision(
            network_cost_mode="METERED_HOTSPOT",
            reason=f"{reason}|{anomaly_error}",
            veto_triggered=veto,
            background_sync_budget_bytes=0,
            circuit_state="HOTSPOT_DAILY_CAP_CIRCUIT_OPEN",
            can_claim_tasks=False,
            used_bytes=0,
            reserved_in_flight_bytes=0,
            effective_committed_bytes=0,
            remaining_budget_bytes=0,
            accounting_subject_id=subject or "UNKNOWN_SUBJECT",
            anomaly_detected=True,
        )

    effective_committed = used_bytes + v_res

    if mode == "UNMETERED":
        return HotspotGuardDecision(
            network_cost_mode="UNMETERED",
            reason=reason,
            veto_triggered=False,
            background_sync_budget_bytes=-1,
            circuit_state="CLOSED",
            can_claim_tasks=True,
            used_bytes=used_bytes,
            reserved_in_flight_bytes=v_res,
            effective_committed_bytes=effective_committed,
            remaining_budget_bytes=-1,
            accounting_subject_id=subject,
            anomaly_detected=False,
        )

    remaining = max(0, HOTSPOT_DAILY_CAP_BYTES - effective_committed)
    if effective_committed >= HOTSPOT_DAILY_CAP_BYTES:
        c_state = "HOTSPOT_DAILY_CAP_CIRCUIT_OPEN"
        can_claim = False
        final_reason = f"{reason}|HOTSPOT_DAILY_CAP_REACHED:{effective_committed}>={HOTSPOT_DAILY_CAP_BYTES}"
    elif effective_committed >= HOTSPOT_WARN_80PCT_BYTES:
        c_state = "HOTSPOT_WARN_80PCT"
        can_claim = True
        final_reason = reason
    else:
        c_state = "CLOSED"
        can_claim = True
        final_reason = reason

    if can_claim:
        if is_background_high_traffic_job:
            can_claim = False
            final_reason = f"{final_reason}|REJECT_HOTSPOT_BACKGROUND_HIGH_TRAFFIC_BANNED"
        elif v_att > HOTSPOT_MAX_TASK_PAYLOAD_BYTES:
            can_claim = False
            final_reason = (
                f"{final_reason}|REJECT_HOTSPOT_ATTACHMENT_OVER_THRESHOLD:"
                f"{v_att}>{HOTSPOT_MAX_TASK_PAYLOAD_BYTES}"
            )
        elif v_est > 0 and (effective_committed + v_est) > HOTSPOT_DAILY_CAP_BYTES:
            can_claim = False
            final_reason = (
                f"{final_reason}|REJECT_ESTIMATED_TASK_OVER_REMAINING_BUDGET:"
                f"{v_est}>{remaining}"
            )

    return HotspotGuardDecision(
        network_cost_mode="METERED_HOTSPOT",
        reason=final_reason,
        veto_triggered=veto,
        background_sync_budget_bytes=0,
        circuit_state=c_state,
        can_claim_tasks=can_claim,
        used_bytes=used_bytes,
        reserved_in_flight_bytes=v_res,
        effective_committed_bytes=effective_committed,
        remaining_budget_bytes=remaining,
        accounting_subject_id=subject,
        anomaly_detected=False,
    )


def _canonical_json_sha256(payload: Mapping[str, Any]) -> str:
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


_SNAPSHOT_LOCK_REGISTRY_GUARD = threading.Lock()
_SNAPSHOT_THREAD_RLOCKS: Dict[str, threading.RLock] = {}
_SNAPSHOT_OS_LOCK_DEPTH = threading.local()


@contextmanager
def _reentrant_snapshot_file_lock(snapshot_path: Path, timeout: float = 15.0) -> Iterator[None]:
    """Acquire reentrant in-process RLock + cross-process OS file lock for a persisted hotspot snapshot."""
    target = Path(snapshot_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    lock_file = target.with_name(target.name + ".lock")
    key = os.path.normcase(os.path.abspath(str(lock_file)))

    with _SNAPSHOT_LOCK_REGISTRY_GUARD:
        t_lock = _SNAPSHOT_THREAD_RLOCKS.get(key)
        if t_lock is None:
            t_lock = threading.RLock()
            _SNAPSHOT_THREAD_RLOCKS[key] = t_lock

    depth_map: Dict[str, int] = getattr(_SNAPSHOT_OS_LOCK_DEPTH, "depths", None)  # type: ignore[assignment]
    if depth_map is None:
        depth_map = {}
        _SNAPSHOT_OS_LOCK_DEPTH.depths = depth_map

    with t_lock:
        cur_depth = depth_map.get(key, 0)
        if cur_depth > 0:
            depth_map[key] = cur_depth + 1
            try:
                yield
            finally:
                depth_map[key] = cur_depth
            return

        fd: Optional[int] = None
        deadline = time.monotonic() + timeout
        while True:
            try:
                fd = os.open(str(lock_file), os.O_CREAT | os.O_RDWR, 0o644)
                if os.name == "nt":
                    import msvcrt

                    if os.fstat(fd).st_size == 0:
                        os.write(fd, b" ")
                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as exc:
                if fd is not None:
                    try:
                        os.close(fd)
                    except OSError:
                        pass
                    fd = None
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"HOTSPOT_SNAPSHOT_LOCK_TIMEOUT:{lock_file}:{exc}") from exc
                time.sleep(0.01)

        depth_map[key] = 1
        try:
            yield
        finally:
            depth_map[key] = 0
            if fd is not None:
                try:
                    if os.name == "nt":
                        import msvcrt

                        os.lseek(fd, 0, os.SEEK_SET)
                        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                    else:
                        import fcntl

                        fcntl.flock(fd, fcntl.LOCK_UN)
                except OSError:
                    pass
                try:
                    os.close(fd)
                except OSError:
                    pass


class HotspotBudgetTracker:
    """Thread-safe daily (`UTC+8`) hotspot traffic & concurrent reservation state machine."""

    SNAPSHOT_SCHEMA_VERSION = "1.0.0"

    def __init__(
        self,
        accounting_subject_id: str,
        now: datetime,
        *,
        used_tx_bytes: int = 0,
        used_rx_bytes: int = 0,
        trusted_router_bssids: Optional[Iterable[str]] = None,
    ) -> None:
        subject = (accounting_subject_id or "").strip()
        if not subject:
            raise ValueError("ACCOUNTING_SUBJECT_ID_REQUIRED")
        ok_tx, v_tx, err_tx = _validate_non_negative_int(used_tx_bytes, "used_tx_bytes")
        ok_rx, v_rx, err_rx = _validate_non_negative_int(used_rx_bytes, "used_rx_bytes")
        if not ok_tx or not ok_rx:
            raise ValueError(err_tx or err_rx or "INVALID_INITIAL_BYTES")

        self._lock = threading.RLock()
        self.accounting_subject_id: str = subject
        self.accounting_day_beijing: str = beijing_accounting_day(now)
        self.used_tx_bytes: int = v_tx
        self.used_rx_bytes: int = v_rx
        self.active_reservations: Dict[str, TaskBudgetReservation] = {}
        self.last_observed_at_utc: datetime = now.astimezone(timezone.utc)
        self.last_network_cost_mode: str = "METERED_HOTSPOT"
        self.last_nic_counter_tx: Optional[int] = None
        self.last_nic_counter_rx: Optional[int] = None
        self.last_nic_boot_epoch: Optional[str] = None
        self.inflight_nic_attributed_tx_bytes: int = 0
        self.inflight_nic_attributed_rx_bytes: int = 0
        self.pending_settled_nic_credit_tx_bytes: int = 0
        self.pending_settled_nic_credit_rx_bytes: int = 0
        self.nic_rebaseline_required_on_hotspot: bool = False
        self.anomaly_lock_reason: Optional[str] = None
        self.state_revision: int = 1
        self.trusted_router_bssids: Set[str] = {
            b.strip().lower() for b in (trusted_router_bssids or ()) if b and b.strip()
        }

    @property
    def used_total_bytes(self) -> int:
        with self._lock:
            return self.used_tx_bytes + self.used_rx_bytes

    def _compute_nic_overlap_locked(
        self,
        override_run_id: Optional[str] = None,
        override_res: Optional[TaskBudgetReservation] = None,
    ) -> Tuple[int, int]:
        obs_tx = 0
        obs_rx = 0
        for run_id, res in self.active_reservations.items():
            eff = override_res if (override_run_id == run_id and override_res is not None) else res
            obs_tx += min(
                eff.current_nic_epoch_hotspot_consumed_tx_bytes,
                eff.nic_attributed_ceiling_tx_bytes,
            )
            obs_rx += min(
                eff.current_nic_epoch_hotspot_consumed_rx_bytes,
                eff.nic_attributed_ceiling_rx_bytes,
            )
        if override_run_id is not None and override_run_id not in self.active_reservations and override_res is not None:
            obs_tx += min(
                override_res.current_nic_epoch_hotspot_consumed_tx_bytes,
                override_res.nic_attributed_ceiling_tx_bytes,
            )
            obs_rx += min(
                override_res.current_nic_epoch_hotspot_consumed_rx_bytes,
                override_res.nic_attributed_ceiling_rx_bytes,
            )
        return (
            min(self.inflight_nic_attributed_tx_bytes, obs_tx),
            min(self.inflight_nic_attributed_rx_bytes, obs_rx),
        )

    def _compute_hotspot_in_flight_locked(self) -> int:
        raw_total = sum(r.hotspot_effective_footprint_bytes for r in self.active_reservations.values())
        ov_tx, ov_rx = self._compute_nic_overlap_locked()
        return max(0, raw_total - (ov_tx + ov_rx))

    @property
    def reserved_in_flight_bytes(self) -> int:
        with self._lock:
            return self._compute_hotspot_in_flight_locked()

    def _reanchor_active_nic_epoch_locked(self) -> None:
        self.inflight_nic_attributed_tx_bytes = 0
        self.inflight_nic_attributed_rx_bytes = 0
        self.pending_settled_nic_credit_tx_bytes = 0
        self.pending_settled_nic_credit_rx_bytes = 0
        if self.active_reservations:
            updated: Dict[str, TaskBudgetReservation] = {}
            for run_id, res in self.active_reservations.items():
                updated[run_id] = TaskBudgetReservation(
                    task_run_id=res.task_run_id,
                    reserved_bytes=res.reserved_bytes,
                    consumed_midstream_tx_bytes=res.consumed_midstream_tx_bytes,
                    consumed_midstream_rx_bytes=res.consumed_midstream_rx_bytes,
                    claimed_at_utc=res.claimed_at_utc,
                    network_cost_mode_at_claim=res.network_cost_mode_at_claim,
                    requires_hotspot_recheck=res.requires_hotspot_recheck,
                    hotspot_reserved_bytes=res.resolved_hotspot_reserved_bytes,
                    hotspot_consumed_tx_bytes=res.resolved_hotspot_consumed_tx_bytes,
                    hotspot_consumed_rx_bytes=res.resolved_hotspot_consumed_rx_bytes,
                    prior_days_hotspot_tx_bytes=res.prior_days_hotspot_tx_bytes,
                    prior_days_hotspot_rx_bytes=res.prior_days_hotspot_rx_bytes,
                    nic_epoch_base_hotspot_tx_bytes=res.resolved_hotspot_consumed_tx_bytes,
                    nic_epoch_base_hotspot_rx_bytes=res.resolved_hotspot_consumed_rx_bytes,
                    hotspot_in_flight_chunk_bytes=res.hotspot_in_flight_chunk_bytes,
                    chunk_base_observed_total_bytes=res.chunk_base_observed_total_bytes,
                    last_stream_mode=res.resolved_last_stream_mode,
                    touched_hotspot_since_last_checkpoint=res.touched_hotspot_since_last_checkpoint,
                    nic_attributed_ceiling_tx_bytes=0,
                    nic_attributed_ceiling_rx_bytes=0,
                )
            self.active_reservations = updated

    def _advance_clock_locked(self, now: datetime) -> Optional[str]:
        try:
            new_day = beijing_accounting_day(now)
            now_utc = now.astimezone(timezone.utc)
        except ValueError as exc:
            self.anomaly_lock_reason = f"FAIL_CLOSED_INVALID_CLOCK:{exc}"
            self.state_revision += 1
            return self.anomaly_lock_reason

        if now_utc < self.last_observed_at_utc:
            self.anomaly_lock_reason = (
                f"FAIL_CLOSED_CLOCK_ROLLBACK_DETECTED:"
                f"{_format_utc_iso(now_utc)}<{_format_utc_iso(self.last_observed_at_utc)}"
            )
            self.state_revision += 1
            return self.anomaly_lock_reason

        if new_day < self.accounting_day_beijing:
            self.anomaly_lock_reason = (
                f"FAIL_CLOSED_BEIJING_DAY_ROLLBACK:{new_day}<{self.accounting_day_beijing}"
            )
            self.state_revision += 1
            return self.anomaly_lock_reason

        self.last_observed_at_utc = now_utc
        if new_day > self.accounting_day_beijing:
            # Forward Beijing midnight (UTC+8) rollover:
            # Reset daily settled ledger; carry only the unsent remainder of active reservations into Day 2,
            # and credit any Day-1 observed task bytes not yet polled by NIC so post-midnight NIC polls never double-charge Day 1 bytes.
            active_epoch_tx = sum(
                r.current_nic_epoch_hotspot_consumed_tx_bytes for r in self.active_reservations.values()
            )
            active_epoch_rx = sum(
                r.current_nic_epoch_hotspot_consumed_rx_bytes for r in self.active_reservations.values()
            )
            ov_day1_tx, ov_day1_rx = self._compute_nic_overlap_locked()
            unpolled_day1_tx = max(0, active_epoch_tx - ov_day1_tx)
            unpolled_day1_rx = max(0, active_epoch_rx - ov_day1_rx)
            if self.last_nic_counter_tx is not None and not self.nic_rebaseline_required_on_hotspot:
                self.pending_settled_nic_credit_tx_bytes += unpolled_day1_tx
                self.pending_settled_nic_credit_rx_bytes += unpolled_day1_rx
            else:
                self.pending_settled_nic_credit_tx_bytes = 0
                self.pending_settled_nic_credit_rx_bytes = 0
            self.inflight_nic_attributed_tx_bytes = 0
            self.inflight_nic_attributed_rx_bytes = 0

            self.accounting_day_beijing = new_day
            self.used_tx_bytes = 0
            self.used_rx_bytes = 0
            if self.active_reservations:
                rolled: Dict[str, TaskBudgetReservation] = {}
                for run_id, res in self.active_reservations.items():
                    h_tx = res.resolved_hotspot_consumed_tx_bytes
                    h_rx = res.resolved_hotspot_consumed_rx_bytes
                    rolled[run_id] = TaskBudgetReservation(
                        task_run_id=res.task_run_id,
                        reserved_bytes=res.reserved_bytes,
                        consumed_midstream_tx_bytes=res.consumed_midstream_tx_bytes,
                        consumed_midstream_rx_bytes=res.consumed_midstream_rx_bytes,
                        claimed_at_utc=res.claimed_at_utc,
                        network_cost_mode_at_claim=res.network_cost_mode_at_claim,
                        requires_hotspot_recheck=res.requires_hotspot_recheck,
                        hotspot_reserved_bytes=res.resolved_hotspot_reserved_bytes,
                        hotspot_consumed_tx_bytes=h_tx,
                        hotspot_consumed_rx_bytes=h_rx,
                        prior_days_hotspot_tx_bytes=h_tx,
                        prior_days_hotspot_rx_bytes=h_rx,
                        nic_epoch_base_hotspot_tx_bytes=h_tx,
                        nic_epoch_base_hotspot_rx_bytes=h_rx,
                        hotspot_in_flight_chunk_bytes=res.hotspot_in_flight_chunk_bytes,
                        chunk_base_observed_total_bytes=res.chunk_base_observed_total_bytes,
                        last_stream_mode=res.resolved_last_stream_mode,
                        touched_hotspot_since_last_checkpoint=res.touched_hotspot_since_last_checkpoint,
                        nic_attributed_ceiling_tx_bytes=0,
                        nic_attributed_ceiling_rx_bytes=0,
                    )
                self.active_reservations = rolled
            self.state_revision += 1
        return self.anomaly_lock_reason

    def _apply_mode_transition_locked(self, new_mode: str) -> None:
        prev_mode = self.last_network_cost_mode
        if new_mode == "UNMETERED" and prev_mode != "UNMETERED":
            if self.last_nic_counter_tx is not None:
                self.nic_rebaseline_required_on_hotspot = True
            self._reanchor_active_nic_epoch_locked()
            self.state_revision += 1
        elif prev_mode == "UNMETERED" and new_mode == "METERED_HOTSPOT":
            if self.last_nic_counter_tx is not None:
                self.nic_rebaseline_required_on_hotspot = True
            self._reanchor_active_nic_epoch_locked()
            updated: Dict[str, TaskBudgetReservation] = {}
            for run_id, res in self.active_reservations.items():
                needs_recheck = res.requires_hotspot_recheck or (
                    res.network_cost_mode_at_claim == "UNMETERED" and res.resolved_hotspot_reserved_bytes <= 0
                )
                updated[run_id] = TaskBudgetReservation(
                    task_run_id=res.task_run_id,
                    reserved_bytes=res.reserved_bytes,
                    consumed_midstream_tx_bytes=res.consumed_midstream_tx_bytes,
                    consumed_midstream_rx_bytes=res.consumed_midstream_rx_bytes,
                    claimed_at_utc=res.claimed_at_utc,
                    network_cost_mode_at_claim=res.network_cost_mode_at_claim,
                    requires_hotspot_recheck=needs_recheck,
                    hotspot_reserved_bytes=res.resolved_hotspot_reserved_bytes,
                    hotspot_consumed_tx_bytes=res.resolved_hotspot_consumed_tx_bytes,
                    hotspot_consumed_rx_bytes=res.resolved_hotspot_consumed_rx_bytes,
                    prior_days_hotspot_tx_bytes=res.prior_days_hotspot_tx_bytes,
                    prior_days_hotspot_rx_bytes=res.prior_days_hotspot_rx_bytes,
                    nic_epoch_base_hotspot_tx_bytes=res.nic_epoch_base_hotspot_tx_bytes,
                    nic_epoch_base_hotspot_rx_bytes=res.nic_epoch_base_hotspot_rx_bytes,
                    hotspot_in_flight_chunk_bytes=res.hotspot_in_flight_chunk_bytes,
                    chunk_base_observed_total_bytes=res.chunk_base_observed_total_bytes,
                    last_stream_mode=res.resolved_last_stream_mode,
                    touched_hotspot_since_last_checkpoint=True,
                    nic_attributed_ceiling_tx_bytes=res.nic_attributed_ceiling_tx_bytes,
                    nic_attributed_ceiling_rx_bytes=res.nic_attributed_ceiling_rx_bytes,
                )
            self.active_reservations = updated
            self.state_revision += 1
        self.last_network_cost_mode = new_mode

    def _build_locked_anomaly_decision(
        self,
        probe: Optional[NetworkProbeSnapshot],
        lock_reason: str,
    ) -> HotspotGuardDecision:
        _, base_reason, veto = _classify_network_probe(probe, self.trusted_router_bssids)
        in_flight = self._compute_hotspot_in_flight_locked()
        used = self.used_tx_bytes + self.used_rx_bytes
        return HotspotGuardDecision(
            network_cost_mode="METERED_HOTSPOT",
            reason=f"{base_reason}|{lock_reason}",
            veto_triggered=veto,
            background_sync_budget_bytes=0,
            circuit_state="HOTSPOT_DAILY_CAP_CIRCUIT_OPEN",
            can_claim_tasks=False,
            used_bytes=used,
            reserved_in_flight_bytes=in_flight,
            effective_committed_bytes=used + in_flight,
            remaining_budget_bytes=0,
            accounting_subject_id=self.accounting_subject_id,
            anomaly_detected=True,
        )

    def _evaluate_current_state_locked(
        self,
        probe: Optional[NetworkProbeSnapshot],
        *,
        estimated_task_bytes: int = 0,
        attachment_sync_bytes: int = 0,
        is_background_high_traffic_job: bool = False,
        telemetry_available: bool = True,
    ) -> HotspotGuardDecision:
        if self.anomaly_lock_reason is not None:
            return self._build_locked_anomaly_decision(probe, self.anomaly_lock_reason)
        hotspot_reservations = self._compute_hotspot_in_flight_locked()
        decision = evaluate_hotspot_guard(
            probe,
            tx_bytes=self.used_tx_bytes,
            rx_bytes=self.used_rx_bytes,
            reserved_in_flight_bytes=hotspot_reservations,
            estimated_task_bytes=estimated_task_bytes,
            attachment_sync_bytes=attachment_sync_bytes,
            is_background_high_traffic_job=is_background_high_traffic_job,
            accounting_subject_id=self.accounting_subject_id,
            telemetry_available=telemetry_available,
            trusted_router_bssids=self.trusted_router_bssids,
        )
        self._apply_mode_transition_locked(decision.network_cost_mode)
        return decision

    def evaluate(
        self,
        now: datetime,
        probe: Optional[NetworkProbeSnapshot],
        *,
        estimated_task_bytes: int = 0,
        attachment_sync_bytes: int = 0,
        is_background_high_traffic_job: bool = False,
        telemetry_available: bool = True,
    ) -> HotspotGuardDecision:
        with self._lock:
            lock_err = self._advance_clock_locked(now)
            if lock_err is not None:
                return self._build_locked_anomaly_decision(probe, lock_err)
            return self._evaluate_current_state_locked(
                probe,
                estimated_task_bytes=estimated_task_bytes,
                attachment_sync_bytes=attachment_sync_bytes,
                is_background_high_traffic_job=is_background_high_traffic_job,
                telemetry_available=telemetry_available,
            )

    def record_nic_counter_sample(
        self,
        now: datetime,
        nic_tx_bytes: Optional[int],
        nic_rx_bytes: Optional[int],
        probe: Optional[NetworkProbeSnapshot],
        *,
        nic_boot_epoch: str = "epoch-0",
    ) -> HotspotGuardDecision:
        """Ingest cumulative OS NIC byte counters with fail-closed rollback detection and zero settlement double-billing."""
        with self._lock:
            lock_err = self._advance_clock_locked(now)
            if lock_err is not None:
                return self._build_locked_anomaly_decision(probe, lock_err)

            ok_tx, v_tx, err_tx = _validate_non_negative_int(nic_tx_bytes, "nic_tx_bytes")
            ok_rx, v_rx, err_rx = _validate_non_negative_int(nic_rx_bytes, "nic_rx_bytes")
            if not ok_tx or not ok_rx:
                self.anomaly_lock_reason = err_tx or err_rx or "FAIL_CLOSED_NIC_TELEMETRY_INVALID"
                self.state_revision += 1
                return self._build_locked_anomaly_decision(probe, self.anomaly_lock_reason)

            mode, _, _ = _classify_network_probe(probe, self.trusted_router_bssids)
            self._apply_mode_transition_locked(mode)

            if self.last_nic_counter_tx is None or self.last_nic_counter_rx is None:
                if not (nic_boot_epoch or "").strip():
                    self.anomaly_lock_reason = "FAIL_CLOSED_EMPTY_NIC_BOOT_EPOCH"
                    self.state_revision += 1
                    return self._build_locked_anomaly_decision(probe, self.anomaly_lock_reason)
                self.last_nic_counter_tx = v_tx
                self.last_nic_counter_rx = v_rx
                self.last_nic_boot_epoch = nic_boot_epoch
                self.nic_rebaseline_required_on_hotspot = mode != "METERED_HOTSPOT"
                self._reanchor_active_nic_epoch_locked()
                self.state_revision += 1
            elif nic_boot_epoch != self.last_nic_boot_epoch:
                if not (nic_boot_epoch or "").strip():
                    self.anomaly_lock_reason = "FAIL_CLOSED_EMPTY_NIC_BOOT_EPOCH"
                    self.state_revision += 1
                    return self._build_locked_anomaly_decision(probe, self.anomaly_lock_reason)
                # Verified new adapter boot epoch: preserve today's accumulated used_*_bytes
                # and rebase future deltas from the new counter baseline.
                self.last_nic_counter_tx = v_tx
                self.last_nic_counter_rx = v_rx
                self.last_nic_boot_epoch = nic_boot_epoch
                self.nic_rebaseline_required_on_hotspot = mode != "METERED_HOTSPOT"
                self._reanchor_active_nic_epoch_locked()
                self.state_revision += 1
            else:
                if v_tx < self.last_nic_counter_tx or v_rx < self.last_nic_counter_rx:
                    self.anomaly_lock_reason = (
                        f"FAIL_CLOSED_COUNTER_ROLLBACK_ANOMALY:"
                        f"({v_tx},{v_rx})<({self.last_nic_counter_tx},{self.last_nic_counter_rx})"
                    )
                    self.state_revision += 1
                    return self._build_locked_anomaly_decision(probe, self.anomaly_lock_reason)

                delta_tx = v_tx - self.last_nic_counter_tx
                delta_rx = v_rx - self.last_nic_counter_rx
                self.last_nic_counter_tx = v_tx
                self.last_nic_counter_rx = v_rx

                if mode == "METERED_HOTSPOT":
                    if self.nic_rebaseline_required_on_hotspot:
                        # First hotspot NIC sample after an UNMETERED interval: re-anchor baseline so UNMETERED traffic is never billed to hotspot.
                        self.nic_rebaseline_required_on_hotspot = False
                        self._reanchor_active_nic_epoch_locked()
                    else:
                        absorb_tx = min(delta_tx, self.pending_settled_nic_credit_tx_bytes)
                        absorb_rx = min(delta_rx, self.pending_settled_nic_credit_rx_bytes)
                        self.pending_settled_nic_credit_tx_bytes -= absorb_tx
                        self.pending_settled_nic_credit_rx_bytes -= absorb_rx
                        net_tx = delta_tx - absorb_tx
                        net_rx = delta_rx - absorb_rx
                        self.used_tx_bytes += net_tx
                        self.used_rx_bytes += net_rx
                        if self.active_reservations:
                            self.inflight_nic_attributed_tx_bytes += net_tx
                            self.inflight_nic_attributed_rx_bytes += net_rx
                            if net_tx > 0 or net_rx > 0:
                                self.active_reservations = {
                                    k: replace(
                                        r,
                                        nic_attributed_ceiling_tx_bytes=r.nic_attributed_ceiling_tx_bytes + net_tx,
                                        nic_attributed_ceiling_rx_bytes=r.nic_attributed_ceiling_rx_bytes + net_rx,
                                    )
                                    for k, r in self.active_reservations.items()
                                }
                else:
                    self.nic_rebaseline_required_on_hotspot = True
                    self._reanchor_active_nic_epoch_locked()
                self.state_revision += 1

            return self._evaluate_current_state_locked(probe)

    def try_claim_task(
        self,
        task_run_id: str,
        estimated_tx_bytes: int,
        estimated_rx_bytes: int,
        now: datetime,
        probe: Optional[NetworkProbeSnapshot],
        *,
        attachment_sync_bytes: int = 0,
        is_background_high_traffic_job: bool = False,
    ) -> TaskClaimDecision:
        """Atomically check remaining budget and reserve in-flight task quota (prevents double-spend)."""
        run_id = (task_run_id or "").strip()
        with self._lock:
            lock_err = self._advance_clock_locked(now)
            if not run_id:
                decision = self._build_locked_anomaly_decision(probe, "FAIL_CLOSED_EMPTY_TASK_RUN_ID")
                return TaskClaimDecision(False, decision.reason, "", 0, decision, self.state_revision)
            if lock_err is not None:
                decision = self._build_locked_anomaly_decision(probe, lock_err)
                return TaskClaimDecision(False, decision.reason, run_id, 0, decision, self.state_revision)
            if run_id in self.active_reservations:
                decision = self._build_locked_anomaly_decision(
                    probe, f"REJECT_DUPLICATE_ACTIVE_TASK_RUN_ID:{run_id}"
                )
                return TaskClaimDecision(False, decision.reason, run_id, 0, decision, self.state_revision)

            ok_tx, v_tx, err_tx = _validate_non_negative_int(estimated_tx_bytes, "estimated_tx_bytes")
            ok_rx, v_rx, err_rx = _validate_non_negative_int(estimated_rx_bytes, "estimated_rx_bytes")
            if not ok_tx or not ok_rx:
                self.anomaly_lock_reason = err_tx or err_rx or "FAIL_CLOSED_INVALID_TASK_ESTIMATE"
                self.state_revision += 1
                decision = self._build_locked_anomaly_decision(probe, self.anomaly_lock_reason)
                return TaskClaimDecision(False, decision.reason, run_id, 0, decision, self.state_revision)

            est_total = v_tx + v_rx
            current_reserved = self._compute_hotspot_in_flight_locked()
            decision = evaluate_hotspot_guard(
                probe,
                tx_bytes=self.used_tx_bytes,
                rx_bytes=self.used_rx_bytes,
                reserved_in_flight_bytes=current_reserved,
                estimated_task_bytes=est_total,
                attachment_sync_bytes=attachment_sync_bytes,
                is_background_high_traffic_job=is_background_high_traffic_job,
                accounting_subject_id=self.accounting_subject_id,
                trusted_router_bssids=self.trusted_router_bssids,
            )
            self._apply_mode_transition_locked(decision.network_cost_mode)

            if not decision.can_claim_tasks:
                return TaskClaimDecision(
                    accepted=False,
                    reason=decision.reason,
                    task_run_id=run_id,
                    reserved_bytes=0,
                    guard_decision=decision,
                    state_revision=self.state_revision,
                )

            if decision.network_cost_mode == "METERED_HOTSPOT" and est_total <= 0:
                reject_reason = f"{decision.reason}|REJECT_ZERO_ESTIMATE_ON_METERED_HOTSPOT"
                rejected_decision = HotspotGuardDecision(
                    network_cost_mode=decision.network_cost_mode,
                    reason=reject_reason,
                    veto_triggered=decision.veto_triggered,
                    background_sync_budget_bytes=0,
                    circuit_state=decision.circuit_state,
                    can_claim_tasks=False,
                    used_bytes=decision.used_bytes,
                    reserved_in_flight_bytes=decision.reserved_in_flight_bytes,
                    effective_committed_bytes=decision.effective_committed_bytes,
                    remaining_budget_bytes=decision.remaining_budget_bytes,
                    accounting_subject_id=self.accounting_subject_id,
                )
                return TaskClaimDecision(
                    accepted=False,
                    reason=reject_reason,
                    task_run_id=run_id,
                    reserved_bytes=0,
                    guard_decision=rejected_decision,
                    state_revision=self.state_revision,
                )

            hotspot_res_bytes = est_total if decision.network_cost_mode == "METERED_HOTSPOT" else 0
            self.active_reservations[run_id] = TaskBudgetReservation(
                task_run_id=run_id,
                reserved_bytes=est_total,
                claimed_at_utc=_format_utc_iso(now),
                network_cost_mode_at_claim=decision.network_cost_mode,
                requires_hotspot_recheck=False,
                hotspot_reserved_bytes=hotspot_res_bytes,
                hotspot_consumed_tx_bytes=0,
                hotspot_consumed_rx_bytes=0,
                prior_days_hotspot_tx_bytes=0,
                prior_days_hotspot_rx_bytes=0,
                nic_epoch_base_hotspot_tx_bytes=0,
                nic_epoch_base_hotspot_rx_bytes=0,
                hotspot_in_flight_chunk_bytes=0,
                chunk_base_observed_total_bytes=None,
                last_stream_mode=decision.network_cost_mode,
                touched_hotspot_since_last_checkpoint=(decision.network_cost_mode == "METERED_HOTSPOT"),
                nic_attributed_ceiling_tx_bytes=0,
                nic_attributed_ceiling_rx_bytes=0,
            )
            self.state_revision += 1

            post_decision = self._evaluate_current_state_locked(probe)
            return TaskClaimDecision(
                accepted=True,
                reason="CLAIM_RESERVED",
                task_run_id=run_id,
                reserved_bytes=est_total,
                guard_decision=post_decision,
                state_revision=self.state_revision,
            )

    def recheck_midstream_transfer(
        self,
        task_run_id: str,
        observed_stream_tx_bytes: int,
        observed_stream_rx_bytes: int,
        next_chunk_bytes: int,
        now: datetime,
        probe: Optional[NetworkProbeSnapshot],
        *,
        is_background_high_traffic_job: bool = False,
    ) -> MidstreamRecheckDecision:
        """Atomically verify remaining budget and occupy next_chunk_bytes in a single critical section (D2-F03)."""
        run_id = (task_run_id or "").strip()
        with self._lock:
            lock_err = self._advance_clock_locked(now)
            if lock_err is not None:
                dec = self._build_locked_anomaly_decision(probe, lock_err)
                return MidstreamRecheckDecision(False, "FAIL_CLOSED_ABORT", dec.reason, dec, 0, 0)

            for fname, fval in (
                ("observed_stream_tx_bytes", observed_stream_tx_bytes),
                ("observed_stream_rx_bytes", observed_stream_rx_bytes),
                ("next_chunk_bytes", next_chunk_bytes),
            ):
                ok_v, _, err_v = _validate_non_negative_int(fval, fname)
                if not ok_v:
                    self.anomaly_lock_reason = err_v
                    self.state_revision += 1
                    dec = self._build_locked_anomaly_decision(probe, err_v or "INVALID_MIDSTREAM_BYTES")
                    return MidstreamRecheckDecision(False, "FAIL_CLOSED_ABORT", dec.reason, dec, 0, 0)

            mode, _, _ = _classify_network_probe(probe, self.trusted_router_bssids)
            self._apply_mode_transition_locked(mode)

            obs_total = observed_stream_tx_bytes + observed_stream_rx_bytes
            res = self.active_reservations.get(run_id)
            if res is None:
                dec = self._evaluate_current_state_locked(probe)
                if mode == "METERED_HOTSPOT":
                    action = (
                        "ABORT_BACKGROUND_SYNC_ON_HOTSPOT"
                        if is_background_high_traffic_job
                        else "PAUSE_AND_CHECKPOINT_OUTBOX"
                    )
                    return MidstreamRecheckDecision(
                        allow_continue=False,
                        action=action,
                        reason="FAIL_CLOSED_UNRESERVED_INFLIGHT_STREAM_ON_HOTSPOT",
                        guard_decision=dec,
                        stream_consumed_bytes=obs_total,
                        projected_committed_bytes=dec.effective_committed_bytes + next_chunk_bytes,
                    )
                return MidstreamRecheckDecision(
                    True,
                    "CONTINUE",
                    "UNMETERED_STREAM_OK",
                    dec,
                    obs_total,
                    0,
                )

            if (
                observed_stream_tx_bytes < res.consumed_midstream_tx_bytes
                or observed_stream_rx_bytes < res.consumed_midstream_rx_bytes
            ):
                self.anomaly_lock_reason = "FAIL_CLOSED_MIDSTREAM_COUNTER_ROLLBACK"
                self.state_revision += 1
                dec = self._build_locked_anomaly_decision(probe, self.anomaly_lock_reason)
                return MidstreamRecheckDecision(
                    False,
                    "FAIL_CLOSED_ABORT",
                    dec.reason,
                    dec,
                    obs_total,
                    dec.effective_committed_bytes,
                )

            # Block duplicate chunk authorization on the same run_id when zero progress was made on an active chunk
            if (
                mode == "METERED_HOTSPOT"
                and next_chunk_bytes > 0
                and res.hotspot_in_flight_chunk_bytes > 0
                and res.chunk_base_observed_total_bytes is not None
                and obs_total == res.chunk_base_observed_total_bytes
            ):
                dec = self._evaluate_current_state_locked(probe)
                dup_projected = dec.effective_committed_bytes + next_chunk_bytes
                return MidstreamRecheckDecision(
                    allow_continue=False,
                    action="PAUSE_AND_CHECKPOINT_OUTBOX",
                    reason=(
                        f"{dec.reason}|REJECT_DUPLICATE_INFLIGHT_CHUNK_AUTHORIZATION:"
                        f"{run_id}:obs={obs_total}:active_chunk={res.hotspot_in_flight_chunk_bytes}"
                    ),
                    guard_decision=dec,
                    stream_consumed_bytes=obs_total,
                    projected_committed_bytes=dup_projected,
                )

            step_tx = observed_stream_tx_bytes - res.consumed_midstream_tx_bytes
            step_rx = observed_stream_rx_bytes - res.consumed_midstream_rx_bytes
            pure_unmetered_step = (
                mode == "UNMETERED"
                and res.resolved_last_stream_mode == "UNMETERED"
                and not res.touched_hotspot_since_last_checkpoint
            )
            new_h_tx = res.resolved_hotspot_consumed_tx_bytes + (0 if pure_unmetered_step else step_tx)
            new_h_rx = res.resolved_hotspot_consumed_rx_bytes + (0 if pure_unmetered_step else step_rx)

            # Preserve active chunk reservation ONLY on a pure status poll (next_chunk_bytes == 0) at unchanged obs_total
            keep_existing_chunk = (
                mode == "METERED_HOTSPOT"
                and next_chunk_bytes == 0
                and res.hotspot_in_flight_chunk_bytes > 0
                and res.chunk_base_observed_total_bytes is not None
                and obs_total == res.chunk_base_observed_total_bytes
            )
            candidate_chunk = (
                next_chunk_bytes
                if (mode == "METERED_HOTSPOT" and next_chunk_bytes > 0)
                else (res.hotspot_in_flight_chunk_bytes if keep_existing_chunk else 0)
            )
            candidate_chunk_base = (
                obs_total
                if (mode == "METERED_HOTSPOT" and next_chunk_bytes > 0)
                else (res.chunk_base_observed_total_bytes if keep_existing_chunk else None)
            )

            clamped_ceil_tx = min(
                res.nic_attributed_ceiling_tx_bytes,
                max(0, new_h_tx - res.nic_epoch_base_hotspot_tx_bytes),
            )
            clamped_ceil_rx = min(
                res.nic_attributed_ceiling_rx_bytes,
                max(0, new_h_rx - res.nic_epoch_base_hotspot_rx_bytes),
            )
            observed_res = TaskBudgetReservation(
                task_run_id=res.task_run_id,
                reserved_bytes=res.reserved_bytes,
                consumed_midstream_tx_bytes=observed_stream_tx_bytes,
                consumed_midstream_rx_bytes=observed_stream_rx_bytes,
                claimed_at_utc=res.claimed_at_utc,
                network_cost_mode_at_claim=res.network_cost_mode_at_claim,
                requires_hotspot_recheck=res.requires_hotspot_recheck,
                hotspot_reserved_bytes=res.resolved_hotspot_reserved_bytes,
                hotspot_consumed_tx_bytes=new_h_tx,
                hotspot_consumed_rx_bytes=new_h_rx,
                prior_days_hotspot_tx_bytes=res.prior_days_hotspot_tx_bytes,
                prior_days_hotspot_rx_bytes=res.prior_days_hotspot_rx_bytes,
                nic_epoch_base_hotspot_tx_bytes=res.nic_epoch_base_hotspot_tx_bytes,
                nic_epoch_base_hotspot_rx_bytes=res.nic_epoch_base_hotspot_rx_bytes,
                hotspot_in_flight_chunk_bytes=0,
                chunk_base_observed_total_bytes=None,
                last_stream_mode=mode,
                touched_hotspot_since_last_checkpoint=(mode == "METERED_HOTSPOT"),
                nic_attributed_ceiling_tx_bytes=clamped_ceil_tx,
                nic_attributed_ceiling_rx_bytes=clamped_ceil_rx,
            )

            ov_tx, ov_rx = self._compute_nic_overlap_locked(run_id, observed_res)
            other_raw = sum(
                r.hotspot_effective_footprint_bytes for k, r in self.active_reservations.items() if k != run_id
            )
            stream_needed_today = observed_res.current_day_hotspot_consumed_bytes + (
                candidate_chunk if mode == "METERED_HOTSPOT" else 0
            )
            used_now = self.used_tx_bytes + self.used_rx_bytes
            projected = used_now + max(0, other_raw + stream_needed_today - (ov_tx + ov_rx))

            if mode == "METERED_HOTSPOT":
                reject_action: Optional[str] = None
                reject_reason_kind: Optional[str] = None
                if is_background_high_traffic_job:
                    reject_action = "ABORT_BACKGROUND_SYNC_ON_HOTSPOT"
                    reject_reason_kind = "HOTSPOT_MODE_BACKGROUND_SYNC_ZERO_BUDGET"
                elif observed_res.requires_hotspot_recheck:
                    reject_action = "PAUSE_AND_CHECKPOINT_OUTBOX"
                    reject_reason_kind = "MODE_SWITCH_UNBOUNDED_TASK_REQUIRES_HOTSPOT_PAUSE"
                elif projected > HOTSPOT_DAILY_CAP_BYTES or (
                    next_chunk_bytes == 0 and projected >= HOTSPOT_DAILY_CAP_BYTES
                ):
                    reject_action = "PAUSE_AND_CHECKPOINT_OUTBOX"
                    reject_reason_kind = "MIDSTREAM_CAP_PAUSE"

                if reject_action is not None:
                    # Shrink reservation down to actual hotspot consumed bytes so zero unsent reservation leaks!
                    paused_res = TaskBudgetReservation(
                        task_run_id=observed_res.task_run_id,
                        reserved_bytes=observed_res.reserved_bytes,
                        consumed_midstream_tx_bytes=observed_res.consumed_midstream_tx_bytes,
                        consumed_midstream_rx_bytes=observed_res.consumed_midstream_rx_bytes,
                        claimed_at_utc=observed_res.claimed_at_utc,
                        network_cost_mode_at_claim=observed_res.network_cost_mode_at_claim,
                        requires_hotspot_recheck=observed_res.requires_hotspot_recheck,
                        hotspot_reserved_bytes=observed_res.hotspot_consumed_total_bytes,
                        hotspot_consumed_tx_bytes=observed_res.resolved_hotspot_consumed_tx_bytes,
                        hotspot_consumed_rx_bytes=observed_res.resolved_hotspot_consumed_rx_bytes,
                        prior_days_hotspot_tx_bytes=observed_res.prior_days_hotspot_tx_bytes,
                        prior_days_hotspot_rx_bytes=observed_res.prior_days_hotspot_rx_bytes,
                        nic_epoch_base_hotspot_tx_bytes=observed_res.nic_epoch_base_hotspot_tx_bytes,
                        nic_epoch_base_hotspot_rx_bytes=observed_res.nic_epoch_base_hotspot_rx_bytes,
                        hotspot_in_flight_chunk_bytes=0,
                        chunk_base_observed_total_bytes=None,
                        last_stream_mode=mode,
                        touched_hotspot_since_last_checkpoint=True,
                        nic_attributed_ceiling_tx_bytes=observed_res.nic_attributed_ceiling_tx_bytes,
                        nic_attributed_ceiling_rx_bytes=observed_res.nic_attributed_ceiling_rx_bytes,
                    )
                    self.active_reservations[run_id] = paused_res
                    self.inflight_nic_attributed_tx_bytes = min(
                        self.inflight_nic_attributed_tx_bytes,
                        sum(r.nic_attributed_ceiling_tx_bytes for r in self.active_reservations.values()),
                    )
                    self.inflight_nic_attributed_rx_bytes = min(
                        self.inflight_nic_attributed_rx_bytes,
                        sum(r.nic_attributed_ceiling_rx_bytes for r in self.active_reservations.values()),
                    )
                    self.state_revision += 1
                    dec = self._evaluate_current_state_locked(probe)
                    if reject_reason_kind == "MIDSTREAM_CAP_PAUSE":
                        paused_dec = HotspotGuardDecision(
                            network_cost_mode="METERED_HOTSPOT",
                            reason=f"{dec.reason}|MIDSTREAM_CAP_PAUSE:{projected}>={HOTSPOT_DAILY_CAP_BYTES}",
                            veto_triggered=dec.veto_triggered,
                            background_sync_budget_bytes=0,
                            circuit_state="HOTSPOT_DAILY_CAP_CIRCUIT_OPEN",
                            can_claim_tasks=False,
                            used_bytes=dec.used_bytes,
                            reserved_in_flight_bytes=dec.reserved_in_flight_bytes,
                            effective_committed_bytes=dec.effective_committed_bytes,
                            remaining_budget_bytes=0,
                            accounting_subject_id=self.accounting_subject_id,
                        )
                        return MidstreamRecheckDecision(
                            False,
                            reject_action,
                            paused_dec.reason,
                            paused_dec,
                            obs_total,
                            projected,
                        )
                    return MidstreamRecheckDecision(
                        False,
                        reject_action,
                        reject_reason_kind or dec.reason,
                        dec,
                        obs_total,
                        projected,
                    )

                # Approved on METERED_HOTSPOT: occupy candidate_chunk atomically inside the same critical section!
                max_today_envelope = max(
                    stream_needed_today,
                    HOTSPOT_DAILY_CAP_BYTES - used_now + (ov_tx + ov_rx) - other_raw,
                )
                clamped_hotspot_res = min(
                    observed_res.resolved_hotspot_reserved_bytes,
                    observed_res.prior_days_hotspot_total_bytes + max_today_envelope,
                )
                approved_res = TaskBudgetReservation(
                    task_run_id=observed_res.task_run_id,
                    reserved_bytes=observed_res.reserved_bytes,
                    consumed_midstream_tx_bytes=observed_res.consumed_midstream_tx_bytes,
                    consumed_midstream_rx_bytes=observed_res.consumed_midstream_rx_bytes,
                    claimed_at_utc=observed_res.claimed_at_utc,
                    network_cost_mode_at_claim=observed_res.network_cost_mode_at_claim,
                    requires_hotspot_recheck=observed_res.requires_hotspot_recheck,
                    hotspot_reserved_bytes=clamped_hotspot_res,
                    hotspot_consumed_tx_bytes=observed_res.resolved_hotspot_consumed_tx_bytes,
                    hotspot_consumed_rx_bytes=observed_res.resolved_hotspot_consumed_rx_bytes,
                    prior_days_hotspot_tx_bytes=observed_res.prior_days_hotspot_tx_bytes,
                    prior_days_hotspot_rx_bytes=observed_res.prior_days_hotspot_rx_bytes,
                    nic_epoch_base_hotspot_tx_bytes=observed_res.nic_epoch_base_hotspot_tx_bytes,
                    nic_epoch_base_hotspot_rx_bytes=observed_res.nic_epoch_base_hotspot_rx_bytes,
                    hotspot_in_flight_chunk_bytes=candidate_chunk,
                    chunk_base_observed_total_bytes=candidate_chunk_base,
                    last_stream_mode=mode,
                    touched_hotspot_since_last_checkpoint=True,
                    nic_attributed_ceiling_tx_bytes=observed_res.nic_attributed_ceiling_tx_bytes,
                    nic_attributed_ceiling_rx_bytes=observed_res.nic_attributed_ceiling_rx_bytes,
                )
                self.active_reservations[run_id] = approved_res
                self.inflight_nic_attributed_tx_bytes = min(
                    self.inflight_nic_attributed_tx_bytes,
                    sum(r.nic_attributed_ceiling_tx_bytes for r in self.active_reservations.values()),
                )
                self.inflight_nic_attributed_rx_bytes = min(
                    self.inflight_nic_attributed_rx_bytes,
                    sum(r.nic_attributed_ceiling_rx_bytes for r in self.active_reservations.values()),
                )
                self.state_revision += 1
                post_dec = self._evaluate_current_state_locked(probe)
                return MidstreamRecheckDecision(
                    True,
                    "CONTINUE",
                    "MIDSTREAM_WITHIN_BUDGET",
                    post_dec,
                    obs_total,
                    post_dec.effective_committed_bytes,
                )

            # UNMETERED stream checkpoint
            self.active_reservations[run_id] = observed_res
            self.inflight_nic_attributed_tx_bytes = min(
                self.inflight_nic_attributed_tx_bytes,
                sum(r.nic_attributed_ceiling_tx_bytes for r in self.active_reservations.values()),
            )
            self.inflight_nic_attributed_rx_bytes = min(
                self.inflight_nic_attributed_rx_bytes,
                sum(r.nic_attributed_ceiling_rx_bytes for r in self.active_reservations.values()),
            )
            self.state_revision += 1
            post_dec = self._evaluate_current_state_locked(probe)
            return MidstreamRecheckDecision(
                True,
                "CONTINUE",
                "UNMETERED_STREAM_OK",
                post_dec,
                obs_total,
                0,
            )

    def settle_task(
        self,
        task_run_id: str,
        actual_tx_bytes: int,
        actual_rx_bytes: int,
        now: datetime,
        probe: Optional[NetworkProbeSnapshot],
    ) -> HotspotGuardDecision:
        """Settle a completed/paused task reservation into confirmed daily used_tx/rx_bytes without NIC double-billing."""
        run_id = (task_run_id or "").strip()
        with self._lock:
            lock_err = self._advance_clock_locked(now)
            if lock_err is not None:
                return self._build_locked_anomaly_decision(probe, lock_err)

            ok_tx, v_tx, err_tx = _validate_non_negative_int(actual_tx_bytes, "actual_tx_bytes")
            ok_rx, v_rx, err_rx = _validate_non_negative_int(actual_rx_bytes, "actual_rx_bytes")
            if not ok_tx or not ok_rx:
                self.anomaly_lock_reason = err_tx or err_rx or "FAIL_CLOSED_NEGATIVE_SETTLEMENT"
                self.state_revision += 1
                return self._build_locked_anomaly_decision(probe, self.anomaly_lock_reason)

            res = self.active_reservations.get(run_id)
            if res is None:
                self.anomaly_lock_reason = f"FAIL_CLOSED_UNKNOWN_RESERVATION_SETTLEMENT:{run_id}"
                self.state_revision += 1
                return self._build_locked_anomaly_decision(probe, self.anomaly_lock_reason)

            if v_tx < res.consumed_midstream_tx_bytes or v_rx < res.consumed_midstream_rx_bytes:
                self.anomaly_lock_reason = "FAIL_CLOSED_SETTLEMENT_BELOW_MIDSTREAM_OBSERVED"
                self.state_revision += 1
                return self._build_locked_anomaly_decision(probe, self.anomaly_lock_reason)

            mode, _, _ = _classify_network_probe(probe, self.trusted_router_bssids)
            self._apply_mode_transition_locked(mode)
            res = self.active_reservations[run_id]

            tail_tx = v_tx - res.consumed_midstream_tx_bytes
            tail_rx = v_rx - res.consumed_midstream_rx_bytes
            pure_unmetered_tail = (
                mode == "UNMETERED"
                and res.resolved_last_stream_mode == "UNMETERED"
                and not res.touched_hotspot_since_last_checkpoint
            )
            final_h_tx = res.resolved_hotspot_consumed_tx_bytes + (0 if pure_unmetered_tail else tail_tx)
            final_h_rx = res.resolved_hotspot_consumed_rx_bytes + (0 if pure_unmetered_tail else tail_rx)

            day_h_tx = max(0, final_h_tx - res.prior_days_hotspot_tx_bytes)
            day_h_rx = max(0, final_h_rx - res.prior_days_hotspot_rx_bytes)
            epoch_h_tx = max(0, final_h_tx - res.nic_epoch_base_hotspot_tx_bytes)
            epoch_h_rx = max(0, final_h_rx - res.nic_epoch_base_hotspot_rx_bytes)

            nic_active = self.last_nic_counter_tx is not None and not self.nic_rebaseline_required_on_hotspot
            if nic_active:
                other_obs_tx = sum(
                    min(r.current_nic_epoch_hotspot_consumed_tx_bytes, r.nic_attributed_ceiling_tx_bytes)
                    for k, r in self.active_reservations.items()
                    if k != run_id
                )
                other_obs_rx = sum(
                    min(r.current_nic_epoch_hotspot_consumed_rx_bytes, r.nic_attributed_ceiling_rx_bytes)
                    for k, r in self.active_reservations.items()
                    if k != run_id
                )
                avail_nic_tx = max(0, self.inflight_nic_attributed_tx_bytes - other_obs_tx)
                avail_nic_rx = max(0, self.inflight_nic_attributed_rx_bytes - other_obs_rx)
                nic_absorbed_tx = min(day_h_tx, epoch_h_tx, res.nic_attributed_ceiling_tx_bytes, avail_nic_tx)
                nic_absorbed_rx = min(day_h_rx, epoch_h_rx, res.nic_attributed_ceiling_rx_bytes, avail_nic_rx)
                self.inflight_nic_attributed_tx_bytes -= nic_absorbed_tx
                self.inflight_nic_attributed_rx_bytes -= nic_absorbed_rx
                unpolled_tx = max(0, min(day_h_tx, epoch_h_tx) - nic_absorbed_tx)
                unpolled_rx = max(0, min(day_h_rx, epoch_h_rx) - nic_absorbed_rx)
                self.pending_settled_nic_credit_tx_bytes += unpolled_tx
                self.pending_settled_nic_credit_rx_bytes += unpolled_rx
            else:
                nic_absorbed_tx = 0
                nic_absorbed_rx = 0

            del self.active_reservations[run_id]
            max_rem_tx = sum(r.nic_attributed_ceiling_tx_bytes for r in self.active_reservations.values())
            max_rem_rx = sum(r.nic_attributed_ceiling_rx_bytes for r in self.active_reservations.values())
            self.inflight_nic_attributed_tx_bytes = min(self.inflight_nic_attributed_tx_bytes, max_rem_tx)
            self.inflight_nic_attributed_rx_bytes = min(self.inflight_nic_attributed_rx_bytes, max_rem_rx)

            self.used_tx_bytes += day_h_tx - nic_absorbed_tx
            self.used_rx_bytes += day_h_rx - nic_absorbed_rx
            self.state_revision += 1
            return self._evaluate_current_state_locked(probe)

    def abort_or_release_task(
        self,
        task_run_id: str,
        now: datetime,
        probe: Optional[NetworkProbeSnapshot],
        *,
        actual_tx_bytes: Optional[int] = None,
        actual_rx_bytes: Optional[int] = None,
    ) -> HotspotGuardDecision:
        """Release an aborted/paused task reservation, settling only confirmed transmitted bytes without unsent leaks."""
        run_id = (task_run_id or "").strip()
        with self._lock:
            res = self.active_reservations.get(run_id)
            tx_to_settle = (
                res.consumed_midstream_tx_bytes
                if (actual_tx_bytes is None and res is not None)
                else (0 if actual_tx_bytes is None else actual_tx_bytes)
            )
            rx_to_settle = (
                res.consumed_midstream_rx_bytes
                if (actual_rx_bytes is None and res is not None)
                else (0 if actual_rx_bytes is None else actual_rx_bytes)
            )
            return self.settle_task(run_id, tx_to_settle, rx_to_settle, now, probe)

    def to_snapshot_dict(self) -> Dict[str, Any]:
        with self._lock:
            body: Dict[str, Any] = {
                "schema_version": self.SNAPSHOT_SCHEMA_VERSION,
                "accounting_subject_id": self.accounting_subject_id,
                "accounting_day_beijing": self.accounting_day_beijing,
                "used_tx_bytes": self.used_tx_bytes,
                "used_rx_bytes": self.used_rx_bytes,
                "active_reservations": {
                    k: v.to_dict() for k, v in sorted(self.active_reservations.items())
                },
                "last_observed_at_utc": _format_utc_iso(self.last_observed_at_utc),
                "last_network_cost_mode": self.last_network_cost_mode,
                "last_nic_counter_tx": self.last_nic_counter_tx,
                "last_nic_counter_rx": self.last_nic_counter_rx,
                "last_nic_boot_epoch": self.last_nic_boot_epoch,
                "inflight_nic_attributed_tx_bytes": self.inflight_nic_attributed_tx_bytes,
                "inflight_nic_attributed_rx_bytes": self.inflight_nic_attributed_rx_bytes,
                "pending_settled_nic_credit_tx_bytes": self.pending_settled_nic_credit_tx_bytes,
                "pending_settled_nic_credit_rx_bytes": self.pending_settled_nic_credit_rx_bytes,
                "nic_rebaseline_required_on_hotspot": self.nic_rebaseline_required_on_hotspot,
                "anomaly_lock_reason": self.anomaly_lock_reason,
                "state_revision": self.state_revision,
            }
            digest = _canonical_json_sha256(body)
            full = dict(body)
            full["snapshot_integrity_sha256"] = digest
            return full

    def save_snapshot(self, path: Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with _reentrant_snapshot_file_lock(target):
            with self._lock:
                payload = self.to_snapshot_dict()
                tmp_path = target.with_name(f".{target.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
                try:
                    tmp_path.write_text(
                        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
                        encoding="utf-8",
                    )
                    os.replace(tmp_path, target)
                finally:
                    if tmp_path.exists():
                        try:
                            tmp_path.unlink()
                        except OSError:
                            pass
        return target

    @classmethod
    @contextmanager
    def locked_snapshot_transaction(
        cls,
        path: Path,
        *,
        expected_subject_id: Optional[str] = None,
        fallback_now: Optional[datetime] = None,
        trusted_router_bssids: Optional[Iterable[str]] = None,
    ) -> Iterator["HotspotBudgetTracker"]:
        """Execute an atomic file-locked reload -> mutate -> save critical section across threads/processes."""
        target = Path(path)
        with _reentrant_snapshot_file_lock(target):
            tracker = cls.load_snapshot(
                target,
                expected_subject_id=expected_subject_id,
                fallback_now=fallback_now,
                trusted_router_bssids=trusted_router_bssids,
            )
            yield tracker
            tracker.save_snapshot(target)

    @classmethod
    def load_snapshot(
        cls,
        path: Path,
        *,
        expected_subject_id: Optional[str] = None,
        fallback_now: Optional[datetime] = None,
        trusted_router_bssids: Optional[Iterable[str]] = None,
    ) -> "HotspotBudgetTracker":
        """Restore persisted daily hotspot state; fail-closed if file is corrupt or tampered."""
        safe_now = fallback_now or datetime.now(timezone.utc)
        safe_subject = (expected_subject_id or "corrupt-snapshot-subject").strip()

        def _locked_corrupt_tracker(reason: str) -> "HotspotBudgetTracker":
            tracker = cls(
                safe_subject,
                safe_now,
                trusted_router_bssids=trusted_router_bssids,
            )
            tracker.anomaly_lock_reason = f"FAIL_CLOSED_STATE_PERSISTENCE_ERROR:{reason}"
            return tracker

        try:
            with _reentrant_snapshot_file_lock(Path(path)):
                raw_text = Path(path).read_text(encoding="utf-8")
            raw = json.loads(raw_text)
            if not isinstance(raw, dict):
                return _locked_corrupt_tracker("SNAPSHOT_NOT_JSON_OBJECT")
            recorded_digest = raw.get("snapshot_integrity_sha256")
            if not isinstance(recorded_digest, str) or not HEX_SHA256_RE.fullmatch(recorded_digest):
                return _locked_corrupt_tracker("MISSING_OR_INVALID_INTEGRITY_SHA256")

            body = {k: v for k, v in raw.items() if k != "snapshot_integrity_sha256"}
            if _canonical_json_sha256(body) != recorded_digest:
                return _locked_corrupt_tracker("SNAPSHOT_INTEGRITY_DIGEST_MISMATCH")

            if body.get("schema_version") != cls.SNAPSHOT_SCHEMA_VERSION:
                return _locked_corrupt_tracker("UNSUPPORTED_SNAPSHOT_SCHEMA_VERSION")

            subject = str(body.get("accounting_subject_id") or "").strip()
            if not subject:
                return _locked_corrupt_tracker("EMPTY_ACCOUNTING_SUBJECT")
            if expected_subject_id and subject != expected_subject_id.strip():
                return _locked_corrupt_tracker("ACCOUNTING_SUBJECT_MISMATCH")

            last_dt = _parse_utc_iso(body["last_observed_at_utc"])
            day_str = body.get("accounting_day_beijing")
            if day_str != beijing_accounting_day(last_dt):
                return _locked_corrupt_tracker("BEIJING_DAY_TIMESTAMP_MISMATCH")

            ok_tx, v_tx, _ = _validate_non_negative_int(body.get("used_tx_bytes"), "used_tx_bytes")
            ok_rx, v_rx, _ = _validate_non_negative_int(body.get("used_rx_bytes"), "used_rx_bytes")
            if not ok_tx or not ok_rx:
                return _locked_corrupt_tracker("NEGATIVE_OR_INVALID_PERSISTED_BYTES")

            tracker = cls(
                subject,
                last_dt,
                used_tx_bytes=v_tx,
                used_rx_bytes=v_rx,
                trusted_router_bssids=trusted_router_bssids,
            )
            reservations_raw = body.get("active_reservations")
            if not isinstance(reservations_raw, dict):
                return _locked_corrupt_tracker("INVALID_ACTIVE_RESERVATIONS_MAP")
            for k, item in reservations_raw.items():
                if not isinstance(item, dict) or item.get("task_run_id") != k:
                    return _locked_corrupt_tracker("RESERVATION_KEY_MISMATCH")
                claim_mode = str(item.get("network_cost_mode_at_claim") or "METERED_HOTSPOT")
                if claim_mode not in ("METERED_HOTSPOT", "UNMETERED"):
                    return _locked_corrupt_tracker("INVALID_RESERVATION_CLAIM_MODE")
                ok_r, v_r, _ = _validate_non_negative_int(item.get("reserved_bytes"), "reserved_bytes")
                ok_mtx, v_mtx, _ = _validate_non_negative_int(
                    item.get("consumed_midstream_tx_bytes", 0), "consumed_midstream_tx_bytes"
                )
                ok_mrx, v_mrx, _ = _validate_non_negative_int(
                    item.get("consumed_midstream_rx_bytes", 0), "consumed_midstream_rx_bytes"
                )
                default_h_res = v_r if claim_mode == "METERED_HOTSPOT" else 0
                default_h_tx = v_mtx if claim_mode == "METERED_HOTSPOT" else 0
                default_h_rx = v_mrx if claim_mode == "METERED_HOTSPOT" else 0
                ok_hr, v_hr, _ = _validate_non_negative_int(
                    item.get("hotspot_reserved_bytes", default_h_res), "hotspot_reserved_bytes"
                )
                ok_htx, v_htx, _ = _validate_non_negative_int(
                    item.get("hotspot_consumed_tx_bytes", default_h_tx), "hotspot_consumed_tx_bytes"
                )
                ok_hrx, v_hrx, _ = _validate_non_negative_int(
                    item.get("hotspot_consumed_rx_bytes", default_h_rx), "hotspot_consumed_rx_bytes"
                )
                ok_ptx, v_ptx, _ = _validate_non_negative_int(
                    item.get("prior_days_hotspot_tx_bytes", 0), "prior_days_hotspot_tx_bytes"
                )
                ok_prx, v_prx, _ = _validate_non_negative_int(
                    item.get("prior_days_hotspot_rx_bytes", 0), "prior_days_hotspot_rx_bytes"
                )
                ok_ntx, v_ntx, _ = _validate_non_negative_int(
                    item.get("nic_epoch_base_hotspot_tx_bytes", 0), "nic_epoch_base_hotspot_tx_bytes"
                )
                ok_nrx, v_nrx, _ = _validate_non_negative_int(
                    item.get("nic_epoch_base_hotspot_rx_bytes", 0), "nic_epoch_base_hotspot_rx_bytes"
                )
                ok_chk, v_chk, _ = _validate_non_negative_int(
                    item.get("hotspot_in_flight_chunk_bytes", 0), "hotspot_in_flight_chunk_bytes"
                )
                default_ceil_tx = max(0, v_htx - v_ntx) if (ok_htx and ok_ntx) else 0
                default_ceil_rx = max(0, v_hrx - v_nrx) if (ok_hrx and ok_nrx) else 0
                ok_ctx, v_ctx, _ = _validate_non_negative_int(
                    item.get("nic_attributed_ceiling_tx_bytes", default_ceil_tx), "nic_attributed_ceiling_tx_bytes"
                )
                ok_crx, v_crx, _ = _validate_non_negative_int(
                    item.get("nic_attributed_ceiling_rx_bytes", default_ceil_rx), "nic_attributed_ceiling_rx_bytes"
                )
                raw_cbase = item.get("chunk_base_observed_total_bytes")
                if raw_cbase is None:
                    v_cbase: Optional[int] = None
                    ok_cbase = True
                else:
                    ok_cbase, v_cbase_int, _ = _validate_non_negative_int(
                        raw_cbase, "chunk_base_observed_total_bytes"
                    )
                    v_cbase = v_cbase_int if ok_cbase else None

                if not (
                    ok_r
                    and ok_mtx
                    and ok_mrx
                    and ok_hr
                    and ok_htx
                    and ok_hrx
                    and ok_ptx
                    and ok_prx
                    and ok_ntx
                    and ok_nrx
                    and ok_chk
                    and ok_ctx
                    and ok_crx
                    and ok_cbase
                ):
                    return _locked_corrupt_tracker("INVALID_RESERVATION_BYTES")

                last_sm = str(item.get("last_stream_mode") or claim_mode)
                if last_sm not in ("METERED_HOTSPOT", "UNMETERED"):
                    return _locked_corrupt_tracker("INVALID_RESERVATION_LAST_STREAM_MODE")

                tracker.active_reservations[k] = TaskBudgetReservation(
                    task_run_id=k,
                    reserved_bytes=v_r,
                    consumed_midstream_tx_bytes=v_mtx,
                    consumed_midstream_rx_bytes=v_mrx,
                    claimed_at_utc=str(item.get("claimed_at_utc") or ""),
                    network_cost_mode_at_claim=claim_mode,
                    requires_hotspot_recheck=bool(item.get("requires_hotspot_recheck", False)),
                    hotspot_reserved_bytes=v_hr,
                    hotspot_consumed_tx_bytes=v_htx,
                    hotspot_consumed_rx_bytes=v_hrx,
                    prior_days_hotspot_tx_bytes=v_ptx,
                    prior_days_hotspot_rx_bytes=v_prx,
                    nic_epoch_base_hotspot_tx_bytes=v_ntx,
                    nic_epoch_base_hotspot_rx_bytes=v_nrx,
                    hotspot_in_flight_chunk_bytes=v_chk,
                    chunk_base_observed_total_bytes=v_cbase,
                    last_stream_mode=last_sm,
                    touched_hotspot_since_last_checkpoint=bool(
                        item.get("touched_hotspot_since_last_checkpoint", claim_mode == "METERED_HOTSPOT")
                    ),
                    nic_attributed_ceiling_tx_bytes=v_ctx,
                    nic_attributed_ceiling_rx_bytes=v_crx,
                )

            mode = body.get("last_network_cost_mode")
            if mode not in ("METERED_HOTSPOT", "UNMETERED"):
                return _locked_corrupt_tracker("INVALID_PERSISTED_NETWORK_MODE")
            tracker.last_network_cost_mode = mode

            nic_tx_raw = body.get("last_nic_counter_tx")
            nic_rx_raw = body.get("last_nic_counter_rx")
            if (nic_tx_raw is None) != (nic_rx_raw is None):
                return _locked_corrupt_tracker("INCONSISTENT_NIC_COUNTER_PAIR")
            if nic_tx_raw is not None:
                ok_lntx, v_lntx, _ = _validate_non_negative_int(nic_tx_raw, "last_nic_counter_tx")
                ok_lnrx, v_lnrx, _ = _validate_non_negative_int(nic_rx_raw, "last_nic_counter_rx")
                if not (ok_lntx and ok_lnrx):
                    return _locked_corrupt_tracker("INVALID_PERSISTED_NIC_COUNTERS")
                tracker.last_nic_counter_tx = v_lntx
                tracker.last_nic_counter_rx = v_lnrx
            else:
                tracker.last_nic_counter_tx = None
                tracker.last_nic_counter_rx = None
            tracker.last_nic_boot_epoch = body.get("last_nic_boot_epoch")

            ok_iatx, v_iatx, _ = _validate_non_negative_int(
                body.get("inflight_nic_attributed_tx_bytes", 0), "inflight_nic_attributed_tx_bytes"
            )
            ok_iarx, v_iarx, _ = _validate_non_negative_int(
                body.get("inflight_nic_attributed_rx_bytes", 0), "inflight_nic_attributed_rx_bytes"
            )
            ok_pstx, v_pstx, _ = _validate_non_negative_int(
                body.get("pending_settled_nic_credit_tx_bytes", 0), "pending_settled_nic_credit_tx_bytes"
            )
            ok_psrx, v_psrx, _ = _validate_non_negative_int(
                body.get("pending_settled_nic_credit_rx_bytes", 0), "pending_settled_nic_credit_rx_bytes"
            )
            if not (ok_iatx and ok_iarx and ok_pstx and ok_psrx):
                return _locked_corrupt_tracker("INVALID_PERSISTED_NIC_ATTRIBUTION_BYTES")
            tracker.inflight_nic_attributed_tx_bytes = v_iatx
            tracker.inflight_nic_attributed_rx_bytes = v_iarx
            tracker.pending_settled_nic_credit_tx_bytes = v_pstx
            tracker.pending_settled_nic_credit_rx_bytes = v_psrx
            rebase_flag = body.get("nic_rebaseline_required_on_hotspot", False)
            if not isinstance(rebase_flag, bool):
                return _locked_corrupt_tracker("INVALID_NIC_REBASELINE_BOOL")
            tracker.nic_rebaseline_required_on_hotspot = rebase_flag

            tracker.anomaly_lock_reason = body.get("anomaly_lock_reason")
            rev = body.get("state_revision")
            if isinstance(rev, bool) or not isinstance(rev, int) or rev < 1:
                return _locked_corrupt_tracker("INVALID_STATE_REVISION")
            tracker.state_revision = rev
            return tracker
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
            return _locked_corrupt_tracker(type(exc).__name__)


def evaluate_encrypted_backup_321_contract(
    record: Mapping[str, Any],
    *,
    current_hotspot_decision: Optional[HotspotGuardDecision] = None,
) -> BackupContractEvaluation:
    """Validate all 11 invariants of STD-032 §1.3.2 / §6 3-2-1 encrypted backup & recovery."""
    violations: List[str] = []

    if not isinstance(record, Mapping):
        return BackupContractEvaluation(
            False, "FAIL", "FAIL", False, ("RECORD_NOT_MAPPING",)
        )

    # 1, 2, 3 (D2-F05 ①): Strictly separate (a) physical storage medium, (b) independent fault domain,
    # (c) logical storage tier, (d) independent host, and (e) offsite copy isolation.
    primary_host = str(record.get("primary_anchor_host_id") or "").strip()
    primary_site = str(record.get("primary_anchor_site_id") or "").strip()
    if not primary_host:
        violations.append("MISSING_PRIMARY_ANCHOR_HOST_ID")

    copies = record.get("copies")
    distinct_copy_ids: Set[str] = set()
    distinct_physical_media: Set[str] = set()
    distinct_host_medium_placements: Set[Tuple[str, str]] = set()
    independent_fault_domains: Set[str] = set()
    distinct_hosts: Set[str] = set()
    medium_to_fault_domain: Dict[str, str] = {}
    host_fdomain_without_explicit_medium: Set[Tuple[str, str]] = set()
    host_storage_paths: Dict[str, Set[str]] = {}

    parsed_copies: List[Dict[str, Any]] = []
    if not isinstance(copies, Sequence) or isinstance(copies, (str, bytes)):
        violations.append("INVALID_COPIES_LIST")
    else:
        for idx, cp in enumerate(copies):
            if not isinstance(cp, Mapping):
                violations.append(f"COPY_{idx}_NOT_MAPPING")
                continue
            cid = str(cp.get("copy_id") or "").strip()
            host_id = str(cp.get("host_id") or "").strip()
            fdomain = str(cp.get("fault_domain_id") or "").strip()
            explicit_medium_id = str(cp.get("physical_medium_id") or "").strip()
            medium_type = str(cp.get("physical_medium_type") or "").strip()
            storage_tier = str(cp.get("storage_tier") or "").strip()
            legacy_media_or_tier = str(cp.get("media_or_tier") or "").strip()
            site_id = str(cp.get("site_id") or "").strip()
            storage_path = str(cp.get("storage_path") or "").strip()
            is_offsite_raw = cp.get("is_offsite")

            if not cid or not host_id or not fdomain or (not explicit_medium_id and not legacy_media_or_tier):
                violations.append(f"COPY_{idx}_INCOMPLETE_METADATA")
                continue
            if is_offsite_raw is not None and not isinstance(is_offsite_raw, bool):
                violations.append(f"COPY_{idx}_INVALID_IS_OFFSITE_BOOL")
                continue

            if cid in distinct_copy_ids:
                violations.append(f"DUPLICATE_COPY_ID:{cid}")
            distinct_copy_ids.add(cid)

            if fdomain.lower() in LOGICAL_STORAGE_TIER_LABELS:
                violations.append(f"LOGICAL_TIER_CANNOT_BE_FAULT_DOMAIN:{cid}:{fdomain}")

            if medium_type and medium_type.upper() not in ALLOWED_PHYSICAL_MEDIUM_TYPES:
                violations.append(f"INVALID_PHYSICAL_MEDIUM_TYPE:{cid}:{medium_type}")

            # Resolve physical medium strictly WITHOUT allowing logical storage_tier / media_or_tier labels to spoof media or fault domains
            if explicit_medium_id:
                if explicit_medium_id.lower() in LOGICAL_STORAGE_TIER_LABELS:
                    violations.append(f"LOGICAL_TIER_CANNOT_BE_PHYSICAL_MEDIUM:{cid}:{explicit_medium_id}")
                effective_medium_id = explicit_medium_id
            else:
                if legacy_media_or_tier.lower() in LOGICAL_STORAGE_TIER_LABELS:
                    violations.append(f"LOGICAL_TIER_WITHOUT_PHYSICAL_MEDIUM_ID:{cid}:{legacy_media_or_tier}")
                    effective_medium_id = f"{host_id}::{fdomain}"
                elif (host_id, fdomain) in host_fdomain_without_explicit_medium:
                    violations.append(
                        f"SAME_HOST_FAULT_DOMAIN_LOGICAL_LABEL_SPOOFING:{cid}:{host_id}:{fdomain}"
                    )
                    effective_medium_id = f"{host_id}::{fdomain}"
                else:
                    host_fdomain_without_explicit_medium.add((host_id, fdomain))
                    effective_medium_id = f"{host_id}::{legacy_media_or_tier}"

            # A single physical medium CANNOT belong to two different independent fault domains!
            prev_fd = medium_to_fault_domain.get(effective_medium_id)
            if prev_fd is not None and prev_fd != fdomain:
                violations.append(
                    f"SAME_PHYSICAL_MEDIUM_CANNOT_SPAN_FAULT_DOMAINS:{effective_medium_id}:{prev_fd}!={fdomain}"
                )
            else:
                medium_to_fault_domain[effective_medium_id] = fdomain

            # Forbid same-medium / same-host-same-disk multi-directory copy spoofing
            if effective_medium_id in distinct_physical_media:
                violations.append(f"SAME_PHYSICAL_MEDIUM_SHARED_BY_MULTIPLE_COPIES:{effective_medium_id}")
            if (host_id, effective_medium_id) in distinct_host_medium_placements:
                violations.append(f"SAME_HOST_AND_MEDIUM_MULTI_DIR_COPY_FORBIDDEN:{host_id}:{effective_medium_id}")
            if storage_path:
                norm_path = storage_path.replace("\\", "/").rstrip("/") or "/"
                seen_paths = host_storage_paths.setdefault(host_id, set())
                if norm_path in seen_paths:
                    violations.append(f"DUPLICATE_STORAGE_PATH_ON_HOST:{host_id}:{norm_path}")
                seen_paths.add(norm_path)

            distinct_physical_media.add(effective_medium_id)
            distinct_host_medium_placements.add((host_id, effective_medium_id))
            # Fault domain count uses ONLY independent fault_domain_id (never fdomain::storage_tier / fdomain::media_or_tier!)
            independent_fault_domains.add(fdomain)
            distinct_hosts.add(host_id)

            parsed_copies.append(
                {
                    "copy_id": cid,
                    "host_id": host_id,
                    "fault_domain_id": fdomain,
                    "physical_medium_id": effective_medium_id,
                    "storage_tier": storage_tier,
                    "site_id": site_id,
                    "is_offsite": is_offsite_raw is True,
                }
            )

    primary_fault_domains = {c["fault_domain_id"] for c in parsed_copies if c["host_id"] == primary_host}
    primary_physical_media = {c["physical_medium_id"] for c in parsed_copies if c["host_id"] == primary_host}
    primary_sites = ({primary_site} if primary_site else set()) | {
        c["site_id"] for c in parsed_copies if c["host_id"] == primary_host and c["site_id"]
    }

    offsite_count = 0
    for c in parsed_copies:
        if not c["is_offsite"]:
            continue
        if primary_host and c["host_id"] == primary_host:
            violations.append(f"OFFSITE_COPY_CANNOT_RESIDE_ON_PRIMARY_HOST:{c['copy_id']}")
            continue
        if c["fault_domain_id"] in primary_fault_domains:
            violations.append(f"OFFSITE_COPY_SHARES_PRIMARY_FAULT_DOMAIN:{c['copy_id']}:{c['fault_domain_id']}")
            continue
        if c["physical_medium_id"] in primary_physical_media:
            violations.append(f"OFFSITE_COPY_SHARES_PRIMARY_PHYSICAL_MEDIUM:{c['copy_id']}:{c['physical_medium_id']}")
            continue
        if primary_sites and not c["site_id"]:
            violations.append(f"OFFSITE_COPY_MISSING_SITE_ID:{c['copy_id']}")
            continue
        if c["site_id"] and c["site_id"] in primary_sites:
            violations.append(f"OFFSITE_COPY_SHARES_PRIMARY_SITE:{c['copy_id']}:{c['site_id']}")
            continue
        if primary_host:
            offsite_count += 1

    if len(distinct_copy_ids) < 3 or len(distinct_host_medium_placements) < 3:
        violations.append(
            f"INSUFFICIENT_TOTAL_COPIES:{min(len(distinct_copy_ids), len(distinct_host_medium_placements))}<3"
        )
    if len(distinct_physical_media) < 2:
        violations.append(f"INSUFFICIENT_INDEPENDENT_PHYSICAL_MEDIA:{len(distinct_physical_media)}<2")
    if len(independent_fault_domains) < 2:
        violations.append(f"INSUFFICIENT_INDEPENDENT_FAULT_DOMAINS:{len(independent_fault_domains)}<2")
    if len(distinct_hosts) < 2:
        violations.append(f"INSUFFICIENT_INDEPENDENT_HOSTS:{len(distinct_hosts)}<2")
    if offsite_count < 1:
        violations.append("MISSING_OFFSITE_COPY")

    # 4: Offline / isolated copy applicability explicitly declared
    offline_policy = record.get("offline_or_isolated_copy")
    if not isinstance(offline_policy, Mapping):
        violations.append("MISSING_OFFLINE_OR_ISOLATED_COPY_DECLARATION")
    else:
        off_status = offline_policy.get("status")
        if off_status not in (
            "VERIFIED_PRESENT",
            "OPPORTUNISTIC_UNMETERED_PENDING",
            "NOT_APPLICABLE_JUSTIFIED",
        ):
            violations.append(f"INVALID_OFFLINE_COPY_STATUS:{off_status}")
        if off_status == "NOT_APPLICABLE_JUSTIFIED":
            just = str(offline_policy.get("justification") or "").strip()
            if len(just) < 5:
                violations.append("MISSING_OFFLINE_NOT_APPLICABLE_JUSTIFICATION")

    # 5, 6, 7: Controlled public-key encryption, private key never co-located, zero cloud decryption key
    enc = record.get("encryption")
    if not isinstance(enc, Mapping):
        violations.append("MISSING_ENCRYPTION_METADATA")
    else:
        if enc.get("enabled") is not True:
            violations.append("BACKUP_ENCRYPTION_NOT_ENABLED")
        if enc.get("mode") != "PUBLIC_KEY_RECIPIENT":
            violations.append(f"INVALID_ENCRYPTION_MODE:{enc.get('mode')}")
        if enc.get("algorithm") not in ALLOWED_PUBLIC_KEY_ENCRYPTION_ALGORITHMS:
            violations.append(f"UNSUPPORTED_ENCRYPTION_ALGORITHM:{enc.get('algorithm')}")
        fp = str(enc.get("recipient_public_key_fingerprint") or "").strip()
        if len(fp) < 8:
            violations.append("MISSING_RECIPIENT_PUBLIC_KEY_FINGERPRINT")
        if enc.get("private_key_colocated_with_backup") is not False:
            violations.append("PRIVATE_KEY_COLOCATED_WITH_BACKUP_FORBIDDEN")
        if enc.get("unprotected_private_key_on_backup_targets") is not False:
            violations.append("UNPROTECTED_PRIVATE_KEY_ON_BACKUP_TARGET_FORBIDDEN")
        if enc.get("cloud_resident_private_key_required") is not False:
            violations.append("BACKUP_JOB_MUST_NOT_REQUIRE_CLOUD_PRIVATE_KEY")
        if enc.get("cloud_resident_private_key_present") is not False:
            violations.append("CLOUD_RESIDENT_DECRYPTION_PRIVATE_KEY_FORBIDDEN")

    # 8: Integrity digest, timestamp, scope, and recovery identity recorded
    digest = str(record.get("ciphertext_sha256") or "").strip()
    if not HEX_SHA256_RE.fullmatch(digest):
        violations.append("MISSING_OR_INVALID_CIPHERTEXT_SHA256")

    created_dt: Optional[datetime] = None
    try:
        created_dt = _parse_utc_iso(str(record.get("created_at") or ""))
    except ValueError:
        violations.append("MISSING_OR_INVALID_CREATED_AT_UTC")

    scopes = record.get("included_scopes")
    if (
        not isinstance(scopes, Sequence)
        or isinstance(scopes, (str, bytes))
        or len(scopes) == 0
        or any(not isinstance(s, str) or not s.strip() for s in scopes)
    ):
        violations.append("MISSING_OR_EMPTY_INCLUDED_SCOPES")

    rec_id = record.get("recovery_identity")
    if not isinstance(rec_id, Mapping):
        violations.append("MISSING_RECOVERY_IDENTITY")
    else:
        src_commit = str(rec_id.get("source_commit") or "").strip()
        schema_rev = str(rec_id.get("schema_revision") or "").strip()
        if not HEX_COMMIT_RE.fullmatch(src_commit):
            violations.append("INVALID_RECOVERY_SOURCE_COMMIT")
        if not schema_rev:
            violations.append("MISSING_RECOVERY_SCHEMA_REVISION")

    # 9 & 10: Isolated restore drill & backup generation != restore pass
    gen_status = str(record.get("backup_generation_status") or "FAIL")
    restore_status = str(record.get("restore_verification_status") or "NOT_RUN")
    claimed_overall_ready = record.get("overall_backup_restore_ready")

    if gen_status not in ("PASS", "FAIL", "IN_PROGRESS"):
        violations.append(f"INVALID_BACKUP_GENERATION_STATUS:{gen_status}")
    if restore_status not in ("PASS", "FAIL", "NOT_RUN", "PENDING"):
        violations.append(f"INVALID_RESTORE_VERIFICATION_STATUS:{restore_status}")

    drill = record.get("restore_drill")
    drill_verified = False
    if isinstance(drill, Mapping) and drill.get("executed") is True:
        try:
            verified_dt = _parse_utc_iso(str(drill.get("verified_at") or ""))
            time_ok = created_dt is not None and verified_dt >= created_dt
        except ValueError:
            time_ok = False
        drill_verified = (
            time_ok
            and drill.get("isolated_target_used") is True
            and drill.get("live_data_overwritten") is False
            and drill.get("digest_verified") is True
            and drill.get("decryption_verified") is True
            and drill.get("integrity_check_passed") is True
            and drill.get("restored_ciphertext_sha256") == digest
        )
        if not drill_verified and restore_status == "PASS":
            violations.append("RESTORE_DRILL_INVARIANTS_FAILED_FOR_CLAIMED_PASS")
    else:
        if restore_status == "PASS":
            violations.append("FAKE_RESTORE_PASS_WITHOUT_ISOLATED_DRILL")

    if claimed_overall_ready is not None and not isinstance(claimed_overall_ready, bool):
        violations.append("INVALID_OVERALL_BACKUP_RESTORE_READY_TYPE")
    elif claimed_overall_ready is True and (gen_status != "PASS" or restore_status != "PASS" or not drill_verified):
        violations.append("BACKUP_GENERATION_CONFLATED_WITH_RESTORE_PASS")

    # 11: Hotspot traffic guard obeyed & no vendor free-tier hardcoded
    if record.get("hardcoded_vendor_free_tier_assumed") is True:
        violations.append("HARDCODED_VENDOR_FREE_TIER_ASSUMPTION_FORBIDDEN")

    cold_pull = record.get("pc_cold_mirror_pull")
    if cold_pull is not None and not isinstance(cold_pull, Mapping):
        violations.append("INVALID_PC_COLD_MIRROR_PULL_DECLARATION")
    elif isinstance(cold_pull, Mapping):
        raw_mode = str(cold_pull.get("network_cost_mode") or "").strip()
        effective_mode = (
            current_hotspot_decision.network_cost_mode
            if current_hotspot_decision is not None
            else raw_mode
        )
        pull_attempted = cold_pull.get("attempted") is True
        pull_bytes = cold_pull.get("transferred_bytes", 0)
        ok_pb, v_pb, _ = _validate_non_negative_int(pull_bytes, "transferred_bytes")
        if not ok_pb:
            violations.append("INVALID_COLD_PULL_BYTES")
        elif effective_mode not in ("UNMETERED", "METERED_HOTSPOT"):
            violations.append(f"INVALID_OR_MISSING_COLD_PULL_NETWORK_MODE:{effective_mode or 'EMPTY'}")
        elif effective_mode == "METERED_HOTSPOT" and (pull_attempted or v_pb > 0):
            violations.append("COLD_BACKUP_PULL_FORBIDDEN_ON_METERED_HOTSPOT")

    is_valid = len(violations) == 0 and gen_status == "PASS"
    overall_ready = is_valid and restore_status == "PASS" and drill_verified
    return BackupContractEvaluation(
        valid=is_valid,
        backup_generation_status=gen_status if is_valid else "FAIL",
        restore_verification_status=restore_status if (is_valid and (restore_status != "PASS" or drill_verified)) else "FAIL",
        overall_ready=overall_ready,
        violations=tuple(violations),
    )
