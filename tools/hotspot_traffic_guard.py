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

import hashlib
import ipaddress
import json
import os
import re
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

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

    @property
    def consumed_midstream_total_bytes(self) -> int:
        return self.consumed_midstream_tx_bytes + self.consumed_midstream_rx_bytes

    @property
    def effective_footprint_bytes(self) -> int:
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
    bssid_trusted = bool(bssid_norm and bssid_norm in trusted_bssids)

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
    if probe.adapter_description is None:
        return "METERED_HOTSPOT", "FAIL_CLOSED_MISSING_RISK_TELEMETRY:adapter_description", False
    if probe.is_wired_ethernet and not probe.adapter_description.strip():
        return "METERED_HOTSPOT", "FAIL_CLOSED_MISSING_RISK_TELEMETRY:wired_adapter_description", False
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

        self._lock = threading.Lock()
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
        self.anomaly_lock_reason: Optional[str] = None
        self.state_revision: int = 1
        self.trusted_router_bssids: Set[str] = {
            b.strip().lower() for b in (trusted_router_bssids or ()) if b and b.strip()
        }

    @property
    def used_total_bytes(self) -> int:
        return self.used_tx_bytes + self.used_rx_bytes

    @property
    def reserved_in_flight_bytes(self) -> int:
        return sum(r.effective_footprint_bytes for r in self.active_reservations.values())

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
            # settled daily hotspot counter resets for the new day, while active in-flight
            # reservations remain accounted for until settled or reclaimed.
            self.accounting_day_beijing = new_day
            self.used_tx_bytes = 0
            self.used_rx_bytes = 0
            self.state_revision += 1
        return self.anomaly_lock_reason

    def _apply_mode_transition_locked(self, new_mode: str) -> None:
        prev_mode = self.last_network_cost_mode
        if prev_mode == "UNMETERED" and new_mode == "METERED_HOTSPOT":
            # Any reservation claimed under UNMETERED without an explicit hotspot reservation cap
            # must be flagged for fail-closed mid-stream pause/recheck upon switching to hotspot.
            updated: Dict[str, TaskBudgetReservation] = {}
            for run_id, res in self.active_reservations.items():
                if res.network_cost_mode_at_claim == "UNMETERED" and res.reserved_bytes <= 0:
                    updated[run_id] = TaskBudgetReservation(
                        task_run_id=res.task_run_id,
                        reserved_bytes=res.reserved_bytes,
                        consumed_midstream_tx_bytes=res.consumed_midstream_tx_bytes,
                        consumed_midstream_rx_bytes=res.consumed_midstream_rx_bytes,
                        claimed_at_utc=res.claimed_at_utc,
                        network_cost_mode_at_claim=res.network_cost_mode_at_claim,
                        requires_hotspot_recheck=True,
                    )
                else:
                    updated[run_id] = res
            self.active_reservations = updated
            self.state_revision += 1
        self.last_network_cost_mode = new_mode

    def _build_locked_anomaly_decision(
        self,
        probe: Optional[NetworkProbeSnapshot],
        lock_reason: str,
    ) -> HotspotGuardDecision:
        _, base_reason, veto = _classify_network_probe(probe, self.trusted_router_bssids)
        return HotspotGuardDecision(
            network_cost_mode="METERED_HOTSPOT",
            reason=f"{base_reason}|{lock_reason}",
            veto_triggered=veto,
            background_sync_budget_bytes=0,
            circuit_state="HOTSPOT_DAILY_CAP_CIRCUIT_OPEN",
            can_claim_tasks=False,
            used_bytes=self.used_total_bytes,
            reserved_in_flight_bytes=self.reserved_in_flight_bytes,
            effective_committed_bytes=self.used_total_bytes + self.reserved_in_flight_bytes,
            remaining_budget_bytes=0,
            accounting_subject_id=self.accounting_subject_id,
            anomaly_detected=True,
        )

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

            hotspot_reservations = sum(
                r.effective_footprint_bytes
                for r in self.active_reservations.values()
                if r.network_cost_mode_at_claim == "METERED_HOTSPOT"
                or self.last_network_cost_mode == "METERED_HOTSPOT"
                or _classify_network_probe(probe, self.trusted_router_bssids)[0] == "METERED_HOTSPOT"
            )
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

    def record_nic_counter_sample(
        self,
        now: datetime,
        nic_tx_bytes: Optional[int],
        nic_rx_bytes: Optional[int],
        probe: Optional[NetworkProbeSnapshot],
        *,
        nic_boot_epoch: str = "epoch-0",
    ) -> HotspotGuardDecision:
        """Ingest cumulative OS NIC byte counters with fail-closed counter rollback detection."""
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
                self.last_nic_counter_tx = v_tx
                self.last_nic_counter_rx = v_rx
                self.last_nic_boot_epoch = nic_boot_epoch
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
                    self.used_tx_bytes += delta_tx
                    self.used_rx_bytes += delta_rx
                self.state_revision += 1

        return self.evaluate(now, probe)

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
            current_reserved = self.reserved_in_flight_bytes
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

            reserved_for_mode = est_total if decision.network_cost_mode == "METERED_HOTSPOT" else est_total
            self.active_reservations[run_id] = TaskBudgetReservation(
                task_run_id=run_id,
                reserved_bytes=reserved_for_mode,
                claimed_at_utc=_format_utc_iso(now),
                network_cost_mode_at_claim=decision.network_cost_mode,
                requires_hotspot_recheck=False,
            )
            self.state_revision += 1

            post_reserved = self.reserved_in_flight_bytes
            post_decision = evaluate_hotspot_guard(
                probe,
                tx_bytes=self.used_tx_bytes,
                rx_bytes=self.used_rx_bytes,
                reserved_in_flight_bytes=post_reserved,
                accounting_subject_id=self.accounting_subject_id,
                trusted_router_bssids=self.trusted_router_bssids,
            )
            return TaskClaimDecision(
                accepted=True,
                reason="CLAIM_RESERVED",
                task_run_id=run_id,
                reserved_bytes=reserved_for_mode,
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
        """Periodic mid-stream checkpoint for long-lived connections and chunked transfers."""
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

            res = self.active_reservations.get(run_id)
            if res is None:
                if mode == "METERED_HOTSPOT":
                    dec = evaluate_hotspot_guard(
                        probe,
                        tx_bytes=self.used_tx_bytes,
                        rx_bytes=self.used_rx_bytes,
                        reserved_in_flight_bytes=self.reserved_in_flight_bytes,
                        accounting_subject_id=self.accounting_subject_id,
                        trusted_router_bssids=self.trusted_router_bssids,
                    )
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
                        stream_consumed_bytes=observed_stream_tx_bytes + observed_stream_rx_bytes,
                        projected_committed_bytes=dec.effective_committed_bytes + next_chunk_bytes,
                    )
                dec = evaluate_hotspot_guard(
                    probe,
                    tx_bytes=self.used_tx_bytes,
                    rx_bytes=self.used_rx_bytes,
                    accounting_subject_id=self.accounting_subject_id,
                    trusted_router_bssids=self.trusted_router_bssids,
                )
                return MidstreamRecheckDecision(
                    True,
                    "CONTINUE",
                    "UNMETERED_STREAM_OK",
                    dec,
                    observed_stream_tx_bytes + observed_stream_rx_bytes,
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
                    observed_stream_tx_bytes + observed_stream_rx_bytes,
                    dec.effective_committed_bytes,
                )

            updated_res = TaskBudgetReservation(
                task_run_id=res.task_run_id,
                reserved_bytes=res.reserved_bytes,
                consumed_midstream_tx_bytes=observed_stream_tx_bytes,
                consumed_midstream_rx_bytes=observed_stream_rx_bytes,
                claimed_at_utc=res.claimed_at_utc,
                network_cost_mode_at_claim=res.network_cost_mode_at_claim,
                requires_hotspot_recheck=res.requires_hotspot_recheck,
            )
            self.active_reservations[run_id] = updated_res
            self.state_revision += 1

            stream_total = updated_res.consumed_midstream_total_bytes
            other_reserved = sum(
                r.effective_footprint_bytes
                for k, r in self.active_reservations.items()
                if k != run_id
            )
            projected = self.used_total_bytes + other_reserved + stream_total + next_chunk_bytes

            dec = evaluate_hotspot_guard(
                probe,
                tx_bytes=self.used_tx_bytes,
                rx_bytes=self.used_rx_bytes,
                reserved_in_flight_bytes=self.reserved_in_flight_bytes,
                accounting_subject_id=self.accounting_subject_id,
                trusted_router_bssids=self.trusted_router_bssids,
            )

            if mode == "METERED_HOTSPOT":
                if is_background_high_traffic_job:
                    return MidstreamRecheckDecision(
                        False,
                        "ABORT_BACKGROUND_SYNC_ON_HOTSPOT",
                        "HOTSPOT_MODE_BACKGROUND_SYNC_ZERO_BUDGET",
                        dec,
                        stream_total,
                        projected,
                    )
                if updated_res.requires_hotspot_recheck:
                    return MidstreamRecheckDecision(
                        False,
                        "PAUSE_AND_CHECKPOINT_OUTBOX",
                        "MODE_SWITCH_UNBOUNDED_TASK_REQUIRES_HOTSPOT_PAUSE",
                        dec,
                        stream_total,
                        projected,
                    )
                if projected > HOTSPOT_DAILY_CAP_BYTES or (
                    next_chunk_bytes == 0 and projected >= HOTSPOT_DAILY_CAP_BYTES
                ):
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
                        "PAUSE_AND_CHECKPOINT_OUTBOX",
                        paused_dec.reason,
                        paused_dec,
                        stream_total,
                        projected,
                    )

            return MidstreamRecheckDecision(
                True,
                "CONTINUE",
                "MIDSTREAM_WITHIN_BUDGET",
                dec,
                stream_total,
                projected,
            )

    def settle_task(
        self,
        task_run_id: str,
        actual_tx_bytes: int,
        actual_rx_bytes: int,
        now: datetime,
        probe: Optional[NetworkProbeSnapshot],
    ) -> HotspotGuardDecision:
        """Settle a completed/paused task reservation into confirmed daily used_tx/rx_bytes."""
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
            del self.active_reservations[run_id]
            if mode == "METERED_HOTSPOT" or res.network_cost_mode_at_claim == "METERED_HOTSPOT":
                self.used_tx_bytes += v_tx
                self.used_rx_bytes += v_rx
            self.state_revision += 1

        return self.evaluate(now, probe)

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
        payload = self.to_snapshot_dict()
        tmp_path = target.with_suffix(target.suffix + ".tmp")
        tmp_path.write_text(
            json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        os.replace(tmp_path, target)
        return target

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
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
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
                ok_r, v_r, _ = _validate_non_negative_int(item.get("reserved_bytes"), "reserved_bytes")
                ok_mtx, v_mtx, _ = _validate_non_negative_int(
                    item.get("consumed_midstream_tx_bytes", 0), "consumed_midstream_tx_bytes"
                )
                ok_mrx, v_mrx, _ = _validate_non_negative_int(
                    item.get("consumed_midstream_rx_bytes", 0), "consumed_midstream_rx_bytes"
                )
                if not (ok_r and ok_mtx and ok_mrx):
                    return _locked_corrupt_tracker("INVALID_RESERVATION_BYTES")
                tracker.active_reservations[k] = TaskBudgetReservation(
                    task_run_id=k,
                    reserved_bytes=v_r,
                    consumed_midstream_tx_bytes=v_mtx,
                    consumed_midstream_rx_bytes=v_mrx,
                    claimed_at_utc=str(item.get("claimed_at_utc") or ""),
                    network_cost_mode_at_claim=str(
                        item.get("network_cost_mode_at_claim") or "METERED_HOTSPOT"
                    ),
                    requires_hotspot_recheck=bool(item.get("requires_hotspot_recheck", False)),
                )

            mode = body.get("last_network_cost_mode")
            if mode not in ("METERED_HOTSPOT", "UNMETERED"):
                return _locked_corrupt_tracker("INVALID_PERSISTED_NETWORK_MODE")
            tracker.last_network_cost_mode = mode
            tracker.last_nic_counter_tx = body.get("last_nic_counter_tx")
            tracker.last_nic_counter_rx = body.get("last_nic_counter_rx")
            tracker.last_nic_boot_epoch = body.get("last_nic_boot_epoch")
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

    # 1, 2, 3: >= 3 distinct copies, >= 2 independent fault domains/media, >= 1 offsite copy
    primary_host = str(record.get("primary_anchor_host_id") or "").strip()
    if not primary_host:
        violations.append("MISSING_PRIMARY_ANCHOR_HOST_ID")

    copies = record.get("copies")
    distinct_copy_ids: Set[str] = set()
    fault_domains: Set[str] = set()
    offsite_count = 0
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
            media_kind = str(cp.get("media_or_tier") or "").strip()
            if not cid or not host_id or not fdomain or not media_kind:
                violations.append(f"COPY_{idx}_INCOMPLETE_METADATA")
                continue
            if cid in distinct_copy_ids:
                violations.append(f"DUPLICATE_COPY_ID:{cid}")
            distinct_copy_ids.add(cid)
            fault_domains.add(f"{fdomain}::{media_kind}")
            if cp.get("is_offsite") is True and primary_host and host_id != primary_host:
                offsite_count += 1

    if len(distinct_copy_ids) < 3:
        violations.append(f"INSUFFICIENT_TOTAL_COPIES:{len(distinct_copy_ids)}<3")
    if len(fault_domains) < 2:
        violations.append(f"INSUFFICIENT_INDEPENDENT_FAULT_DOMAINS:{len(fault_domains)}<2")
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

    if claimed_overall_ready is True and (gen_status != "PASS" or restore_status != "PASS" or not drill_verified):
        violations.append("BACKUP_GENERATION_CONFLATED_WITH_RESTORE_PASS")

    # 11: Hotspot traffic guard obeyed & no vendor free-tier hardcoded
    if record.get("hardcoded_vendor_free_tier_assumed") is True:
        violations.append("HARDCODED_VENDOR_FREE_TIER_ASSUMPTION_FORBIDDEN")

    cold_pull = record.get("pc_cold_mirror_pull")
    if isinstance(cold_pull, Mapping):
        effective_mode = str(cold_pull.get("network_cost_mode") or "")
        if current_hotspot_decision is not None:
            effective_mode = current_hotspot_decision.network_cost_mode
        pull_attempted = cold_pull.get("attempted") is True
        pull_bytes = cold_pull.get("transferred_bytes", 0)
        ok_pb, v_pb, _ = _validate_non_negative_int(pull_bytes, "transferred_bytes")
        if not ok_pb:
            violations.append("INVALID_COLD_PULL_BYTES")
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
