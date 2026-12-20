#!/usr/bin/env python3
"""
AI Engineering Standards: Shared Inference Resource Conformance Checker (STD-002 v2.0.0)
Portable diagnostic script to probe shared inference resources from either:
  - Host environment (local loopback 127.0.0.1: 11434, 18117 + Cloud CPA private direct HTTPS https://cpa.in.ecarx.eu.org/v1)
  - Container environment (via host-gateway for local services, e.g. host.docker.internal: 11434, 18117, plus Cloud CPA private direct HTTPS)

STD-002 v2.0.0 Compliance:
  - Cloud CPA official entrypoint is https://cpa.in.ecarx.eu.org/v1 (PRIVATE_DIRECT_HTTPS).
  - Historical 18317/18318 SSH tunnels (cloud-cpa-tunnel.cmd/.sh) are PERMANENTLY_DEPRECATED and rejected.
  - Verified non-SSH Docker bridge (docker-inference-gateway.py on 18318) is distinguished by process, cmdline,
    and actual forwarding target — never blocked by port number alone and never trusted by filename alone.

Zero Secrets Principle:
  - Never logs or exposes API keys.
  - If a token is supplied via environment or --token, it is used only in probe headers and redacted in output.
  - If no token is provided, auth-requiring endpoints report AUTH_NOT_CONFIGURED without network failure.
"""

from __future__ import annotations

import argparse
from datetime import datetime
import ipaddress
import json
import os
from pathlib import Path
import re
import shlex
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

OFFICIAL_CLOUD_CPA_BASE = "https://cpa.in.ecarx.eu.org/v1"
FORBIDDEN_LEGACY_TUNNEL_PORTS = {18317, 18318}
REQUIRED_LEGACY_OBSERVATION_PORTS = frozenset({18317, 18318})
ALLOWED_DOCKER_BRIDGE_TARGETS = {
    ("127.0.0.1", 11434),
    ("127.0.0.1", 18117),
    ("::1", 11434),
    ("::1", 18117),
}
ALLOWED_PYTHON_PROCESS_NAMES = {
    "python",
    "python.exe",
    "python3",
    "python3.exe",
    "pythonw",
    "pythonw.exe",
    "py",
    "py.exe",
}
_PYTHON_VERSIONED_RE = re.compile(r"^python3(?:\.\d+)+(?:\.exe)?$", re.IGNORECASE)
_SSH_PROCESS_NAMES = {
    "ssh",
    "ssh.exe",
    "plink",
    "plink.exe",
    "autossh",
    "autossh.exe",
    "openssh",
}
_PORT_DIGITS_RE = re.compile(r"^[0-9]{1,5}$")
_DOCKER_BRIDGE_SCRIPT_NAME = "docker-inference-gateway.py"
_HUB_CANDIDATE_GATEWAY_SCRIPT_NAME = "hub-docker-inference-gateway.py"

RESOURCES = [
    {
        "id": "ollama-local",
        "default_host": "127.0.0.1",
        "port": 11434,
        "path": "/api/tags",
        "auth_required": False,
    },
    {
        "id": "cpa-local",
        "default_host": "127.0.0.1",
        "port": 18117,
        "path": "/v1/models",
        "ping_path": "/",
        "auth_required": True,
    },
    {
        "id": "cpa-cloud",
        "direct_url": OFFICIAL_CLOUD_CPA_BASE,
        "path": "/models",
        "ping_path": "/models",
        "auth_required": True,
        "optional": True,
    },
]


def _parse_port_value(raw_port: object) -> tuple[int | None, str]:
    """Strictly parse a TCP port number in [1, 65535]; reject booleans, non-digits, 0, and >65535."""
    if isinstance(raw_port, bool):
        return None, "port must be an integer, not boolean"
    if isinstance(raw_port, int):
        port_num = raw_port
    elif isinstance(raw_port, str):
        stripped = raw_port.strip()
        if not stripped or not _PORT_DIGITS_RE.fullmatch(stripped):
            return None, f"invalid port syntax: {raw_port!r}"
        port_num = int(stripped)
    else:
        return None, f"unsupported port type: {type(raw_port).__name__}"
    if port_num < 1 or port_num > 65535:
        return None, f"port {port_num} out of valid range 1..65535"
    return port_num, "OK"


def _is_loopback_host(host: str) -> tuple[bool, str | None]:
    """Return (is_loopback, canonical_host) using strict IP parsing (loopback IP only, no wildcard/public)."""
    h = host.strip().lower()
    if h == "localhost":
        return True, "127.0.0.1"
    try:
        ip = ipaddress.ip_address(h)
    except ValueError:
        return False, None
    if ip.is_loopback:
        return True, str(ip)
    return False, None


def parse_loopback_forwarding_target(
    forwarding_target: str | None,
    *,
    allowed_ports: set[int] | None = None,
) -> tuple[bool, tuple[str, int] | None, str]:
    """Strictly parse a Docker bridge forwarding target (`host:port` or `http://host:port[/path]`).

    Rejects:
      - empty/whitespace or invalid syntax
      - missing, non-numeric, 0, or >65535 ports
      - non-loopback hosts (e.g. 0.0.0.0, public IPs, external domains, Cloud CPA domain)
      - non-http schemes (e.g. ssh://, https://)
      - userinfo (`user@host`), query, fragment, or extra tokens
      - ports outside the allowed local shared-inference target ports (default: 11434, 18117)
    """
    raw = str(forwarding_target or "").strip()
    if not raw or any(ch.isspace() for ch in raw):
        return False, None, "forwarding target is empty or contains whitespace"

    candidate = raw
    has_scheme = "://" in candidate
    if has_scheme:
        parsed = urllib.parse.urlsplit(candidate)
        if parsed.scheme.lower() != "http":
            return False, None, f"forwarding target scheme '{parsed.scheme}' is not allowed for local Docker bridge"
        if parsed.username is not None or parsed.password is not None:
            return False, None, "forwarding target must not contain userinfo"
        if parsed.query or parsed.fragment:
            return False, None, "forwarding target must not contain query or fragment"
        netloc = parsed.netloc
        path_part = parsed.path or ""
        if path_part not in ("", "/", "/v1"):
            return False, None, f"unexpected forwarding target path '{path_part}'"
    else:
        if "/" in candidate or "@" in candidate or "?" in candidate or "#" in candidate:
            return False, None, f"malformed forwarding target '{raw}'"
        netloc = candidate

    if not netloc:
        return False, None, "forwarding target host:port is empty"

    host_str: str
    port_str: str
    if netloc.startswith("["):
        close_idx = netloc.find("]")
        if close_idx == -1 or close_idx + 2 > len(netloc) or netloc[close_idx + 1] != ":":
            return False, None, f"malformed IPv6 forwarding target '{raw}'"
        host_str = netloc[1:close_idx]
        port_str = netloc[close_idx + 2 :]
    else:
        if netloc.count(":") != 1:
            return False, None, f"forwarding target must specify exact host:port, got '{raw}'"
        host_str, port_str = netloc.split(":", 1)

    if not host_str or not port_str:
        return False, None, f"forwarding target missing host or port: '{raw}'"

    port_num, port_msg = _parse_port_value(port_str)
    if port_num is None:
        return False, None, f"forwarding target invalid port ({port_msg})"

    is_lo, canonical_host = _is_loopback_host(host_str)
    if not is_lo or canonical_host is None:
        return False, None, f"forwarding target host '{host_str}' is not a valid loopback address"

    if port_num in FORBIDDEN_LEGACY_TUNNEL_PORTS:
        return (
            False,
            None,
            f"RETIRED_TUNNEL_FORWARDING_TARGET: forwarding target port {port_num} is in forbidden legacy tunnel range (e.g. 18318 -> 18317 retired mapping rejected)",
        )

    valid_ports = allowed_ports if allowed_ports is not None else {11434, 18117}
    if port_num not in valid_ports:
        return False, None, f"forwarding target port {port_num} is not an authorized local shared-inference port ({sorted(valid_ports)})"

    return True, (canonical_host, port_num), "VERIFIED_LOOPBACK_TARGET"


def _tokenize_cmdline(cmdline: str) -> list[str]:
    """Tokenize a command line preserving Windows paths without dropping backslashes."""
    raw = cmdline.strip()
    if not raw:
        return []
    try:
        tokens = shlex.split(raw, posix=False)
    except ValueError:
        return []
    cleaned: list[str] = []
    for tok in tokens:
        if len(tok) >= 2 and ((tok[0] == '"' and tok[-1] == '"') or (tok[0] == "'" and tok[-1] == "'")):
            tok = tok[1:-1]
        if tok:
            cleaned.append(tok)
    return cleaned


def _basename_lower(token: str) -> str:
    norm = token.replace("\\", "/").rstrip("/")
    return norm.rsplit("/", 1)[-1].lower() if norm else ""


def _is_verified_python_executable(name: str) -> bool:
    base = _basename_lower(name)
    return base in ALLOWED_PYTHON_PROCESS_NAMES or bool(_PYTHON_VERSIONED_RE.fullmatch(base))


def _is_ssh_process(name: str) -> bool:
    base = _basename_lower(name)
    return base in _SSH_PROCESS_NAMES


def _has_ssh_tunnel_cmdline_evidence(tokens: list[str], raw_cmd_lower: str) -> bool:
    if not tokens:
        return False
    first_base = _basename_lower(tokens[0])
    if first_base in _SSH_PROCESS_NAMES:
        return True
    for tok in tokens:
        base = _basename_lower(tok)
        if base in ("cloud-cpa-tunnel.cmd", "cloud-cpa-tunnel.sh"):
            return True
    if ("cloud-cpa-tunnel.cmd" in raw_cmd_lower or "cloud-cpa-tunnel.sh" in raw_cmd_lower) and any(
        _basename_lower(t) in ("cmd", "cmd.exe", "bash", "sh", "pwsh", "pwsh.exe", "powershell", "powershell.exe")
        for t in tokens[:2]
    ):
        return True
    return False


def _verify_docker_gateway_cmdline(tokens: list[str], expected_port: int) -> tuple[bool, str]:
    """Verify cmdline actually executes docker-inference-gateway.py via Python, not as a disguised argument."""
    if len(tokens) < 2:
        return False, "command line missing interpreter or script path"

    if not _is_verified_python_executable(tokens[0]):
        return False, f"command line executable '{tokens[0]}' is not a verified Python runtime"

    # Walk Python interpreter flags until the script argument (reject -c / -m arbitrary execution).
    idx = 1
    script_idx: int | None = None
    while idx < len(tokens):
        tok = tokens[idx]
        if tok in ("-c", "-m"):
            return False, f"python inline/module execution flag '{tok}' cannot verify {_DOCKER_BRIDGE_SCRIPT_NAME}"
        if tok in ("-W", "-X"):
            idx += 2
            continue
        if tok.startswith("-"):
            idx += 1
            continue
        script_idx = idx
        break

    if script_idx is None:
        return False, f"command line does not specify {_DOCKER_BRIDGE_SCRIPT_NAME} as the executed script"

    script_token = tokens[script_idx]
    if _basename_lower(script_token) != _DOCKER_BRIDGE_SCRIPT_NAME:
        return False, f"executed script '{script_token}' is not {_DOCKER_BRIDGE_SCRIPT_NAME}"

    # Inspect script arguments for contradictions (e.g. explicit --listen pointing to a different port, or SSH/Cloud CPA flags).
    script_args = tokens[script_idx + 1 :]
    i = 0
    while i < len(script_args):
        arg = script_args[i]
        arg_low = arg.lower()
        if "cloud-cpa-tunnel" in arg_low or "cpa.in.ecarx.eu.org" in arg_low:
            return False, "command line arguments reference deprecated tunnel or Cloud CPA official host"
        if arg_low in ("--listen", "--port", "-p", "--listen-port"):
            if i + 1 >= len(script_args):
                return False, f"missing value for '{arg}'"
            val_port, pmsg = _parse_port_value(script_args[i + 1])
            if val_port is None or val_port != expected_port:
                return False, f"listen port argument '{script_args[i + 1]}' contradicts port {expected_port} ({pmsg})"
            i += 2
            continue
        if arg_low.startswith("--listen=") or arg_low.startswith("--port=") or arg_low.startswith("--listen-port="):
            raw_v = arg.split("=", 1)[1]
            val_port, pmsg = _parse_port_value(raw_v)
            if val_port is None or val_port != expected_port:
                return False, f"listen port argument '{raw_v}' contradicts port {expected_port} ({pmsg})"
        i += 1

    return True, "VERIFIED_GATEWAY_CMDLINE"


def validate_cloud_cpa_endpoint(
    url: str,
    *,
    allow_custom_private_https: bool = False,
) -> tuple[bool, str]:
    """Validate that Cloud CPA endpoint uses official PRIVATE_DIRECT_HTTPS and not legacy 18317/18318 tunnels."""
    raw = str(url or "").strip().rstrip("/")
    try:
        parsed = urllib.parse.urlsplit(raw)
        port = parsed.port
    except ValueError as exc:
        return False, f"INVALID_CLOUD_CPA_URL: {exc}"
    if port in FORBIDDEN_LEGACY_TUNNEL_PORTS:
        return False, f"FORBIDDEN_LEGACY_TUNNEL_PORT: Cloud CPA must not use legacy tunnel port {port}"
    if raw == OFFICIAL_CLOUD_CPA_BASE:
        return True, "OFFICIAL_PRIVATE_DIRECT_HTTPS"
    if allow_custom_private_https:
        host = (parsed.hostname or "").strip().lower()
        if parsed.scheme.lower() != "https" or not host:
            return False, f"CUSTOM_CLOUD_CPA_REQUIRES_HTTPS: got '{raw}'"
        if parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment:
            return False, f"CUSTOM_CLOUD_CPA_INVALID_COMPONENTS: userinfo/query/fragment forbidden in '{raw}'"
        is_lo, _ = _is_loopback_host(host)
        if is_lo or host in ("0.0.0.0", "::", "host.docker.internal") or host.endswith((".localhost", ".localdomain")):
            return False, f"CUSTOM_CLOUD_CPA_FORBIDS_LOOPBACK_OR_LOCAL_HOST: '{host}'"
        return True, "CUSTOM_PRIVATE_DIRECT_HTTPS"
    return False, f"NON_OFFICIAL_CLOUD_CPA_ENDPOINT: expected '{OFFICIAL_CLOUD_CPA_BASE}', got '{raw}'"


def classify_port_18318_binding(
    *,
    port: int | str,
    process_name: str | None,
    cmdline: str | None,
    forwarding_target: str | None,
    is_ssh_tunnel: bool | None,
) -> tuple[str, str]:
    """Classify a port 18317/18318 listener without blocking by port alone or trusting filename alone.

    Returns (classification, reason):
      - ('FORBIDDEN_LEGACY_SSH_TUNNEL', ...) ONLY when SSH tunnel / legacy tunnel script identity is confirmed
      - ('FORBIDDEN_RESERVED_LEGACY_PORT', ...) when port 18317 is occupied by a non-SSH or unconfirmed process
        (port 18317 remains reserved/forbidden without falsely claiming an unconfirmed SSH tunnel)
      - ('VERIFIED_DOCKER_BRIDGE', ...) ONLY when port==18318, process+cmdline+forwarding_target are strictly verified
        as non-SSH docker-inference-gateway.py bridge to an authorized local loopback inference port
      - ('UNVERIFIED_SOURCE', ...) whenever source/process/cmdline/target/port is invalid, contradictory, or unverified
      - ('NOT_APPLICABLE', ...) for valid ports outside {18317, 18318}
    """
    port_num, port_msg = _parse_port_value(port)
    if port_num is None:
        return "UNVERIFIED_SOURCE", f"invalid listener port ({port_msg})"
    if port_num not in FORBIDDEN_LEGACY_TUNNEL_PORTS:
        return "NOT_APPLICABLE", f"port {port_num} outside legacy tunnel range"

    proc_raw = (process_name or "").strip()
    cmd_raw = (cmdline or "").strip()
    target_raw = (forwarding_target or "").strip()
    tokens = _tokenize_cmdline(cmd_raw)
    cmd_lower = cmd_raw.lower()

    ssh_evidence = (
        is_ssh_tunnel is True
        or _is_ssh_process(proc_raw)
        or _has_ssh_tunnel_cmdline_evidence(tokens, cmd_lower)
    )
    if ssh_evidence:
        if is_ssh_tunnel is False:
            return "UNVERIFIED_SOURCE", (
                f"contradictory evidence on port {port_num}: is_ssh_tunnel=False conflicts with SSH/tunnel process or command line"
            )
        return "FORBIDDEN_LEGACY_SSH_TUNNEL", f"port {port_num} is a confirmed permanently deprecated Cloud CPA SSH tunnel"

    if port_num == 18317:
        if not proc_raw and not cmd_raw and not target_raw:
            return "UNVERIFIED_SOURCE", (
                "port 18317 is reserved/deprecated and listener source is unverified (no confirmed SSH tunnel evidence)"
            )
        return "FORBIDDEN_RESERVED_LEGACY_PORT", (
            f"port 18317 is occupied by non-SSH process '{proc_raw or 'unknown'}'; "
            "port 18317 remains reserved/forbidden for legacy Cloud CPA tunnel policy (not confirmed as SSH tunnel)"
        )

    # Port 18318: allow ONLY with complete, strict, non-contradictory Docker bridge evidence.
    if is_ssh_tunnel is not False:
        return "UNVERIFIED_SOURCE", "port 18318 requires explicit is_ssh_tunnel=False confirmation"
    if not proc_raw or not cmd_raw or not target_raw:
        return "UNVERIFIED_SOURCE", "port 18318 lacks verified process, cmdline, or forwarding target; cannot approve"
    if not _is_verified_python_executable(proc_raw):
        return "UNVERIFIED_SOURCE", f"port 18318 process '{proc_raw}' is not a verified Python runtime"

    ok_cmd, cmd_reason = _verify_docker_gateway_cmdline(tokens, expected_port=port_num)
    if not ok_cmd:
        return "UNVERIFIED_SOURCE", f"port 18318 command line verification failed: {cmd_reason}"

    ok_target, parsed_target, target_reason = parse_loopback_forwarding_target(target_raw)
    if not ok_target or parsed_target is None:
        return "UNVERIFIED_SOURCE", f"port 18318 forwarding target verification failed: {target_reason}"
    if parsed_target not in ALLOWED_DOCKER_BRIDGE_TARGETS:
        return "UNVERIFIED_SOURCE", f"port 18318 forwarding target {parsed_target} is not in authorized bridge targets"

    return (
        "VERIFIED_DOCKER_BRIDGE",
        f"verified non-SSH {_DOCKER_BRIDGE_SCRIPT_NAME} local Docker bridge on 18318 -> {parsed_target[0]}:{parsed_target[1]}",
    )


def evaluate_legacy_port_listeners(listeners: list[dict]) -> dict:
    """Evaluate a list of listener records using classify_port_18318_binding for cutover verification."""
    evaluated: list[dict] = []
    forbidden_tunnels: list[int] = []
    reserved_port_violations: list[dict] = []
    unverified_sources: list[dict] = []
    verified_bridges: list[dict] = []

    for idx, item in enumerate(listeners):
        if not isinstance(item, dict):
            unverified_sources.append({"index": idx, "reason": "listener record must be an object"})
            continue
        cls, reason = classify_port_18318_binding(
            port=item.get("port"),
            process_name=item.get("process_name"),
            cmdline=item.get("cmdline"),
            forwarding_target=item.get("forwarding_target"),
            is_ssh_tunnel=item.get("is_ssh_tunnel"),
        )
        rec = {
            "index": idx,
            "port": item.get("port"),
            "classification": cls,
            "reason": reason,
        }
        evaluated.append(rec)
        if cls == "FORBIDDEN_LEGACY_SSH_TUNNEL":
            port_num, _ = _parse_port_value(item.get("port"))
            if port_num is not None and port_num not in forbidden_tunnels:
                forbidden_tunnels.append(port_num)
        elif cls == "FORBIDDEN_RESERVED_LEGACY_PORT":
            reserved_port_violations.append(rec)
        elif cls == "UNVERIFIED_SOURCE":
            unverified_sources.append(rec)
        elif cls == "VERIFIED_DOCKER_BRIDGE":
            verified_bridges.append(rec)

    passed = not forbidden_tunnels and not reserved_port_violations and not unverified_sources
    return {
        "passed": passed,
        "evaluated": evaluated,
        "forbidden_legacy_ssh_tunnel_ports": sorted(forbidden_tunnels),
        "reserved_port_violations": reserved_port_violations,
        "unverified_sources": unverified_sources,
        "verified_docker_bridges": verified_bridges,
    }


def _is_valid_iso8601_utc(value: object) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return False
    return dt.tzinfo is not None


def _extract_covered_ports(scan_scope: object) -> tuple[bool, set[int], str]:
    """Parse scan_scope and verify whether required legacy ports {18317, 18318} were explicitly covered."""
    if isinstance(scan_scope, dict):
        raw_ports = (
            scan_scope.get("ports")
            if "ports" in scan_scope
            else scan_scope.get("checked_ports")
            if "checked_ports" in scan_scope
            else scan_scope.get("required_ports_checked")
        )
        if scan_scope.get("complete") is False or scan_scope.get("scope_complete") is False:
            return False, set(), "scan_scope explicitly marked incomplete"
        if isinstance(raw_ports, list):
            covered: set[int] = set()
            for p in raw_ports:
                pnum, _ = _parse_port_value(p)
                if pnum is not None:
                    covered.add(pnum)
            missing = sorted(REQUIRED_LEGACY_OBSERVATION_PORTS - covered)
            if missing:
                return False, covered, f"scan_scope missing required legacy ports {missing}"
            return True, covered, "OK"
        if str(scan_scope.get("mode") or "").strip().upper() in ("ALL_TCP_LISTENERS", "FULL_HOST_AND_BRIDGE_TCP"):
            return True, set(REQUIRED_LEGACY_OBSERVATION_PORTS), "OK"
        return False, set(), "scan_scope must explicitly list checked ports covering 18317 and 18318"
    if isinstance(scan_scope, list):
        covered = set()
        for p in scan_scope:
            pnum, _ = _parse_port_value(p)
            if pnum is not None:
                covered.add(pnum)
        missing = sorted(REQUIRED_LEGACY_OBSERVATION_PORTS - covered)
        if missing:
            return False, covered, f"scan_scope missing required legacy ports {missing}"
        return True, covered, "OK"
    return False, set(), "scan_scope missing or invalid"


def evaluate_listener_observation_evidence(observation: object) -> dict:
    """Strictly evaluate listener observation evidence for formal cutover certification (F04 / F07).

    Explicitly separates 8 observation states:
      1. NOT_COLLECTED               -> status=NOT_RUN, passed=False
      2. UNPROVEN_EMPTY_LIST         -> status=NOT_VERIFIABLE, passed=False
      3. VERIFIED_ZERO_LISTENERS     -> status=PASS, passed=True
      4. PARTIAL_COLLECTION          -> status=NOT_VERIFIABLE, passed=False
      5. COLLECTION_FAILED           -> status=FAIL, passed=False
      6. VERIFIED_LEGACY_DOCKER_BRIDGE -> status=PASS, passed=True
      7. CONFIRMED_SSH_TUNNEL        -> status=FAIL, passed=False
      8. UNVERIFIED_OR_INVALID_TARGET -> status=FAIL, passed=False
    (Also rejects bare non-empty lists without formal provenance as MISSING_COLLECTION_PROVENANCE -> NOT_VERIFIABLE.)
    """
    base_result = {
        "status": "NOT_RUN",
        "passed": False,
        "observation_state": "NOT_COLLECTED",
        "collection_provenance_verified": False,
        "zero_legacy_listeners_verified": False,
        "collected_at": None,
        "collector": None,
        "scan_scope": None,
        "collection_status": None,
        "evaluated": [],
        "forbidden_legacy_ssh_tunnel_ports": [],
        "reserved_port_violations": [],
        "unverified_sources": [],
        "verified_docker_bridges": [],
        "errors": [],
    }

    if observation is None:
        base_result["errors"].append("LISTENER_OBSERVATION_NOT_COLLECTED: no listener observation evidence provided")
        return base_result

    # Bare list without provenance envelope
    if isinstance(observation, list):
        if len(observation) == 0:
            base_result["status"] = "NOT_VERIFIABLE"
            base_result["observation_state"] = "UNPROVEN_EMPTY_LIST"
            base_result["errors"].append(
                "LISTENER_UNPROVEN_EMPTY_LIST: empty listener array without collection provenance (collected_at, collector, scan_scope, collection_status=COMPLETE)"
            )
            return base_result
        raw_eval = evaluate_legacy_port_listeners(observation)
        base_result.update(raw_eval)
        if raw_eval["forbidden_legacy_ssh_tunnel_ports"]:
            base_result["status"] = "FAIL"
            base_result["passed"] = False
            base_result["observation_state"] = "CONFIRMED_SSH_TUNNEL"
            base_result["errors"].append(
                f"LISTENER_CONFIRMED_SSH_TUNNEL: ports={raw_eval['forbidden_legacy_ssh_tunnel_ports']}"
            )
            return base_result
        if raw_eval["reserved_port_violations"] or raw_eval["unverified_sources"]:
            base_result["status"] = "FAIL"
            base_result["passed"] = False
            base_result["observation_state"] = "UNVERIFIED_OR_INVALID_TARGET"
            base_result["errors"].append(
                "LISTENER_UNVERIFIED_OR_INVALID_TARGET: listener classification failed"
            )
            return base_result
        base_result["status"] = "NOT_VERIFIABLE"
        base_result["passed"] = False
        base_result["observation_state"] = "MISSING_COLLECTION_PROVENANCE"
        base_result["errors"].append(
            "LISTENER_MISSING_COLLECTION_PROVENANCE: bare listener list lacks collected_at, collector/source, scan_scope, and collection_status"
        )
        return base_result

    if not isinstance(observation, dict):
        base_result["status"] = "FAIL"
        base_result["observation_state"] = "UNVERIFIED_OR_INVALID_TARGET"
        base_result["errors"].append(f"LISTENER_OBSERVATION_INVALID_TYPE: expected dict, got {type(observation).__name__}")
        return base_result

    collected_at = observation.get("collected_at")
    collector = observation.get("collector") or observation.get("source") or observation.get("execution_source")
    scan_scope = observation.get("scan_scope")
    raw_col_status = observation.get("collection_status")
    col_status = str(raw_col_status or "").strip().upper()
    listeners = observation.get("listeners")

    base_result["collected_at"] = collected_at
    base_result["collector"] = collector
    base_result["scan_scope"] = scan_scope
    base_result["collection_status"] = col_status or None

    # Check explicit collection failure first
    if col_status in ("FAIL", "FAILED", "ERROR"):
        base_result["status"] = "FAIL"
        base_result["observation_state"] = "COLLECTION_FAILED"
        base_result["errors"].append(
            f"LISTENER_COLLECTION_FAILED: collection_status={raw_col_status!r}"
        )
        return base_result

    if not isinstance(listeners, list):
        if col_status == "PARTIAL":
            base_result["status"] = "NOT_VERIFIABLE"
            base_result["observation_state"] = "PARTIAL_COLLECTION"
            base_result["errors"].append(
                "LISTENER_PARTIAL_COLLECTION: partial listener collection cannot certify tunnel retirement"
            )
            return base_result
        base_result["status"] = "FAIL"
        base_result["observation_state"] = "UNVERIFIED_OR_INVALID_TARGET"
        base_result["errors"].append("LISTENER_OBSERVATION_INVALID_LISTENERS: 'listeners' must be a list")
        return base_result

    # Validate provenance metadata
    provenance_errors: list[str] = []
    is_partial_collection = (col_status == "PARTIAL")
    partial_reason = "partial listener collection cannot certify tunnel retirement" if is_partial_collection else ""
    if not _is_valid_iso8601_utc(collected_at):
        provenance_errors.append("LISTENER_MISSING_OR_INVALID_COLLECTED_AT")
    if not isinstance(collector, str) or not collector.strip():
        provenance_errors.append("LISTENER_MISSING_COLLECTOR_SOURCE")
    if col_status != "COMPLETE" and not is_partial_collection:
        provenance_errors.append(f"LISTENER_COLLECTION_STATUS_NOT_COMPLETE: got {raw_col_status!r}")

    scope_ok, _, scope_reason = _extract_covered_ports(scan_scope)
    if not scope_ok:
        # Distinguish missing scope metadata vs partial scope
        if scan_scope is not None and ("missing required legacy ports" in scope_reason or "incomplete" in scope_reason):
            is_partial_collection = True
            partial_reason = scope_reason
        else:
            provenance_errors.append(f"LISTENER_INVALID_SCAN_SCOPE: {scope_reason}")

    # Always classify listeners if present so confirmed tunnels/bad targets are never hidden by partial or missing metadata
    raw_eval = evaluate_legacy_port_listeners(listeners)
    base_result.update(raw_eval)

    if raw_eval["forbidden_legacy_ssh_tunnel_ports"]:
        base_result["status"] = "FAIL"
        base_result["passed"] = False
        base_result["observation_state"] = "CONFIRMED_SSH_TUNNEL"
        base_result["errors"].extend(provenance_errors)
        base_result["errors"].append(
            f"LISTENER_CONFIRMED_SSH_TUNNEL: ports={raw_eval['forbidden_legacy_ssh_tunnel_ports']}"
        )
        return base_result

    if raw_eval["reserved_port_violations"] or raw_eval["unverified_sources"]:
        base_result["status"] = "FAIL"
        base_result["passed"] = False
        base_result["observation_state"] = "UNVERIFIED_OR_INVALID_TARGET"
        base_result["errors"].extend(provenance_errors)
        base_result["errors"].append(
            "LISTENER_UNVERIFIED_OR_INVALID_TARGET: reserved port or unverified/invalid forwarding target detected"
        )
        return base_result

    if is_partial_collection:
        base_result["status"] = "NOT_VERIFIABLE"
        base_result["passed"] = False
        base_result["observation_state"] = "PARTIAL_COLLECTION"
        base_result["errors"].append(f"LISTENER_PARTIAL_COLLECTION: {partial_reason}")
        return base_result

    if provenance_errors:
        base_result["status"] = "NOT_VERIFIABLE"
        base_result["passed"] = False
        base_result["observation_state"] = "UNPROVEN_EMPTY_LIST" if len(listeners) == 0 else "MISSING_COLLECTION_PROVENANCE"
        base_result["errors"].extend(provenance_errors)
        return base_result

    base_result["collection_provenance_verified"] = True
    if raw_eval["verified_docker_bridges"]:
        base_result["status"] = "PASS"
        base_result["passed"] = True
        base_result["observation_state"] = "VERIFIED_LEGACY_DOCKER_BRIDGE"
        return base_result

    # No listeners on 18317/18318 with complete verified collection provenance -> VERIFIED_ZERO_LISTENERS
    base_result["status"] = "PASS"
    base_result["passed"] = True
    base_result["observation_state"] = "VERIFIED_ZERO_LISTENERS"
    base_result["zero_legacy_listeners_verified"] = True
    return base_result


def sanitize(text: str) -> str:
    patterns = [
        (r"Bearer\s+[A-Za-z0-9_\-\.]{8,}", "Bearer [REDACTED]"),
        (r"sk-[A-Za-z0-9_\-]{16,}", "sk-[REDACTED]"),
    ]
    for pat, rep in patterns:
        text = re.sub(pat, rep, text, flags=re.IGNORECASE)
    return text


def probe_endpoint(target_host: str, res_def: dict, token: str | None = None) -> dict:
    res_id = res_def["id"]
    if res_def.get("direct_url"):
        base_url = str(res_def["direct_url"]).rstrip("/")
        ok_ep, ep_reason = validate_cloud_cpa_endpoint(
            base_url,
            allow_custom_private_https=bool(res_def.get("allow_custom_private_https", False)),
        )
        if not ok_ep:
            return {
                "resource_id": res_id,
                "target": base_url,
                "tcp": "BLOCKED",
                "http_transport": "BLOCKED",
                "auth": "BLOCKED",
                "discovery": ep_reason,
                "status": "FAIL",
            }
        parsed = urllib.parse.urlparse(base_url)
        tcp_host = parsed.hostname or ""
        tcp_port = parsed.port or (443 if parsed.scheme == "https" else 80)
        ping_url = f"{base_url}{res_def.get('ping_path', res_def['path'])}"
        models_url = f"{base_url}{res_def['path']}"
        target_label = base_url
    else:
        tcp_host = target_host
        tcp_port = res_def["port"]
        ping_url = f"http://{target_host}:{tcp_port}{res_def.get('ping_path', res_def['path'])}"
        models_url = f"http://{target_host}:{tcp_port}{res_def['path']}"
        target_label = f"{target_host}:{tcp_port}"

    result = {
        "resource_id": res_id,
        "target": target_label,
        "tcp": "UNKNOWN",
        "http_transport": "UNKNOWN",
        "auth": "UNKNOWN",
        "discovery": "UNKNOWN",
        "status": "FAIL",
    }

    if res_def.get("desired_state") == "RETIRED":
        try:
            with socket.create_connection((tcp_host, tcp_port), timeout=1.0):
                return {
                    "resource_id": res_id,
                    "target": target_label,
                    "tcp": "UNEXPECTED_ACTIVE_LISTENER",
                    "http_transport": "CONFLICT",
                    "auth": "CONFLICT",
                    "discovery": "EXPECTED_RETIRED_BUT_PORT_OPEN",
                    "status": "FAIL",
                }
        except Exception:
            return {
                "resource_id": res_id,
                "target": target_label,
                "tcp": "CLOSED_AS_RETIRED",
                "http_transport": "RETIRED_SKIPPED",
                "auth": "RETIRED_SKIPPED",
                "discovery": "DESIRED_STATE_RETIRED",
                "status": "RETIRED_SKIPPED",
            }

    # 1. TCP Connect
    t0 = time.time()
    try:
        with socket.create_connection((tcp_host, tcp_port), timeout=2.0):
            elapsed = (time.time() - t0) * 1000
            result["tcp"] = f"PASS ({elapsed:.1f}ms)"
    except Exception as exc:
        result["tcp"] = f"FAIL ({exc})"
        if res_def.get("optional"):
            result["status"] = "OFFLINE"
        return result

    # 2. HTTP Transport Probe
    t0 = time.time()
    try:
        req = urllib.request.Request(ping_url, headers={"User-Agent": "SharedInferenceChecker/1.0"})
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            elapsed = (time.time() - t0) * 1000
            result["http_transport"] = f"HTTP {resp.status} ({elapsed:.1f}ms)"
    except urllib.error.HTTPError as he:
        elapsed = (time.time() - t0) * 1000
        if he.code == 502:
            result["http_transport"] = f"HTTP 502 Bad Gateway ({elapsed:.1f}ms)"
            result["status"] = "OFFLINE" if res_def.get("optional") else "FAIL"
            result["auth"] = "UPSTREAM_OFFLINE"
            result["discovery"] = "OFFLINE"
            return result
        else:
            result["http_transport"] = f"HTTP {he.code} ({elapsed:.1f}ms)"
    except Exception as exc:
        result["http_transport"] = f"ERR ({exc})"
        result["status"] = "OFFLINE" if res_def.get("optional") else "FAIL"
        return result

    # 3. Auth & Discovery Probe
    if not res_def.get("auth_required"):
        result["auth"] = "NONE_REQUIRED"
        try:
            req = urllib.request.Request(models_url, headers={"User-Agent": "SharedInferenceChecker/1.0"})
            with urllib.request.urlopen(req, timeout=3.0) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                models = data.get("models", [])
                result["discovery"] = f"PASS ({len(models)} models available)"
                result["status"] = "PASS"
        except Exception as exc:
            result["discovery"] = f"ERR ({exc})"
            result["status"] = "PASS"  # Transport is still PASS
    else:
        if token:
            headers = {
                "User-Agent": "SharedInferenceChecker/1.0",
                "Authorization": f"Bearer {token.strip()}",
            }
            try:
                req = urllib.request.Request(models_url, headers=headers)
                with urllib.request.urlopen(req, timeout=4.0) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    models = data.get("data", [])
                    result["auth"] = "PASS"
                    result["discovery"] = f"PASS ({len(models)} models available)"
                    result["status"] = "PASS"
            except urllib.error.HTTPError as he:
                result["auth"] = f"HTTP {he.code}"
                result["discovery"] = f"HTTP {he.code}"
                result["status"] = "FAIL"
            except Exception as exc:
                result["auth"] = f"ERR ({exc})"
                result["discovery"] = f"ERR ({exc})"
                result["status"] = "FAIL"
        else:
            # Probe without credentials to verify auth enforcement
            try:
                req = urllib.request.Request(models_url, headers={"User-Agent": "SharedInferenceChecker/1.0"})
                with urllib.request.urlopen(req, timeout=3.0) as resp:
                    result["auth"] = "ANONYMOUS_OK"
                    result["discovery"] = "PASS"
                    result["status"] = "PASS"
            except urllib.error.HTTPError as he:
                if he.code in (401, 403):
                    result["auth"] = f"AUTH_NOT_CONFIGURED (HTTP {he.code} received)"
                    result["discovery"] = "AUTH_REQUIRED"
                    result["status"] = "PASS"  # Network & transport PASS!
                elif he.code == 502:
                    result["auth"] = "UPSTREAM_OFFLINE"
                    result["discovery"] = "OFFLINE"
                    result["status"] = "OFFLINE"
                else:
                    result["auth"] = f"HTTP {he.code}"
                    result["discovery"] = f"HTTP {he.code}"
                    result["status"] = "PASS"
            except Exception as exc:
                result["auth"] = f"ERR ({exc})"
                result["discovery"] = f"ERR ({exc})"
                result["status"] = "FAIL"

    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Shared Inference Resource Conformance Checker")
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Target host to probe (127.0.0.1 for host loopback, host.docker.internal for containers)",
    )
    parser.add_argument(
        "--container",
        action="store_true",
        help="Use host.docker.internal as target host",
    )
    parser.add_argument(
        "--token",
        default=os.environ.get("CPA_API_KEY"),
        help="Optional CPA API token for auth/discovery testing",
    )
    parser.add_argument(
        "--cloud-cpa-url",
        default=OFFICIAL_CLOUD_CPA_BASE,
        help="Official Cloud CPA HTTPS endpoint (default: https://cpa.in.ecarx.eu.org/v1; legacy 18317/18318 tunnels rejected)",
    )
    parser.add_argument(
        "--allow-custom-cloud-cpa-url",
        action="store_true",
        help="Allow a custom non-loopback PRIVATE_DIRECT_HTTPS Cloud CPA URL via --cloud-cpa-url (STD-002 §7.3 Layer 4)",
    )
    parser.add_argument(
        "--cpa-local-desired-state",
        choices=("RUNNING", "RETIRED"),
        default="RUNNING",
        help="Expected desired_state of cpa-local (18117); set RETIRED on distributed topology nodes where Local CPA is retired",
    )
    parser.add_argument(
        "--listeners-json",
        default=None,
        help="Optional path to a JSON file containing observed 18317/18318 listener records to classify via classify_port_18318_binding (never scans host automatically)",
    )
    parser.add_argument("--json", action="store_true", help="Output JSON result")
    args = parser.parse_args()

    listener_report = None
    if args.listeners_json:
        raw_listeners = json.loads(Path(args.listeners_json).read_text(encoding="utf-8"))
        if not isinstance(raw_listeners, (dict, list)):
            raise SystemExit("ERROR: --listeners-json must contain a listener observation object or list")
        listener_report = evaluate_listener_observation_evidence(raw_listeners)

    target_host = "host.docker.internal" if args.container else args.host

    print(f"================================================================================")
    print(f"AI Engineering Standards: Shared Inference Resource Conformance Checker")
    print(f"Target Host: {target_host} ({'Container Runtime Perspective' if target_host != '127.0.0.1' else 'Host Perspective'})")
    print(f"================================================================================")

    results = []
    all_ok = True
    for res_def in RESOURCES:
        eff_def = dict(res_def)
        if eff_def["id"] == "cpa-local" and args.cpa_local_desired_state == "RETIRED":
            eff_def["desired_state"] = "RETIRED"
        if eff_def["id"] == "cpa-cloud":
            eff_def["direct_url"] = args.cloud_cpa_url
            eff_def["allow_custom_private_https"] = args.allow_custom_cloud_cpa_url
        res = probe_endpoint(target_host, eff_def, args.token)
        results.append(res)
        print(f"\n[{res['resource_id']}] -> {res['target']}")
        print(f"  TCP:        {res['tcp']}")
        print(f"  HTTP:       {res['http_transport']}")
        print(f"  Auth:       {res['auth']}")
        print(f"  Discovery:  {res['discovery']}")
        print(f"  Status:     {res['status']}")
        if res["status"] == "FAIL":
            all_ok = False

    if listener_report is not None:
        print("\n[legacy-port-classification]")
        print(f"  Evaluated:  {len(listener_report['evaluated'])}")
        print(f"  Status:     {'PASS' if listener_report['passed'] else 'FAIL'}")
        if not listener_report["passed"]:
            all_ok = False

    print("\n================================================================================")
    verdict = "PASS" if all_ok else "FAIL"
    print(f"OVERALL CONFORMANCE: {verdict}")
    print("================================================================================")

    if args.json:
        out_payload = {"results": results, "verdict": verdict}
        if listener_report is not None:
            out_payload["listener_classification"] = listener_report
        print(json.dumps(out_payload, indent=2))

    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
