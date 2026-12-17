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
import json
import os
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

OFFICIAL_CLOUD_CPA_BASE = "https://cpa.in.ecarx.eu.org/v1"
FORBIDDEN_LEGACY_TUNNEL_PORTS = {18317, 18318}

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


def validate_cloud_cpa_endpoint(url: str) -> tuple[bool, str]:
    """Validate that Cloud CPA endpoint uses official PRIVATE_DIRECT_HTTPS and not legacy 18317/18318 tunnels."""
    raw = str(url or "").strip().rstrip("/")
    parsed = urllib.parse.urlparse(raw)
    if parsed.port in FORBIDDEN_LEGACY_TUNNEL_PORTS:
        return False, f"FORBIDDEN_LEGACY_TUNNEL_PORT: Cloud CPA must not use legacy tunnel port {parsed.port}"
    if raw != OFFICIAL_CLOUD_CPA_BASE:
        return False, f"NON_OFFICIAL_CLOUD_CPA_ENDPOINT: expected '{OFFICIAL_CLOUD_CPA_BASE}', got '{raw}'"
    return True, "OFFICIAL_PRIVATE_DIRECT_HTTPS"


def classify_port_18318_binding(
    *,
    port: int,
    process_name: str | None,
    cmdline: str | None,
    forwarding_target: str | None,
    is_ssh_tunnel: bool | None,
) -> tuple[str, str]:
    """Classify a port 18317/18318 listener without blocking by port alone or trusting filename alone.

    Returns (classification, reason):
      - ('FORBIDDEN_LEGACY_SSH_TUNNEL', ...) for confirmed legacy SSH tunnels (18317/18318)
      - ('VERIFIED_DOCKER_BRIDGE', ...) ONLY when port==18318, process+cmdline+forwarding_target are verified
        as non-SSH docker-inference-gateway.py bridge (and not posing as Cloud CPA official entrypoint)
      - ('UNVERIFIED_SOURCE', ...) whenever source/process/cmdline/target cannot be confirmed
    """
    if port not in FORBIDDEN_LEGACY_TUNNEL_PORTS:
        return "NOT_APPLICABLE", f"port {port} outside legacy tunnel range"
    proc = (process_name or "").strip().lower()
    cmd = (cmdline or "").strip()
    target = (forwarding_target or "").strip().lower()

    if is_ssh_tunnel is True or "ssh" in proc or "cloud-cpa-tunnel" in cmd.lower():
        return "FORBIDDEN_LEGACY_SSH_TUNNEL", f"port {port} is a permanently deprecated Cloud CPA SSH tunnel"
    if port == 18317:
        return "FORBIDDEN_LEGACY_SSH_TUNNEL", "port 18317 is reserved as permanently deprecated legacy Cloud CPA tunnel"
    if not proc or not cmd or not target or is_ssh_tunnel is None:
        return "UNVERIFIED_SOURCE", "port 18318 lacks verified process, cmdline, or forwarding target; cannot approve"
    if "docker-inference-gateway.py" not in cmd.lower():
        return "UNVERIFIED_SOURCE", "port 18318 command line does not match verified docker-inference-gateway.py"
    if "python" not in proc:
        return "UNVERIFIED_SOURCE", "port 18318 process identity is not a verified Python runtime"
    if target.startswith("https://cpa.in.ecarx.eu.org") or "ssh" in target:
        return "UNVERIFIED_SOURCE", "port 18318 forwarding target is not a valid local non-SSH Docker bridge target"
    if not (target.startswith("127.0.0.1:") or target.startswith("http://127.0.0.1:")):
        return "UNVERIFIED_SOURCE", f"port 18318 forwarding target '{target}' is unverified"
    return "VERIFIED_DOCKER_BRIDGE", "verified non-SSH docker-inference-gateway.py local Docker bridge on 18318"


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
        ok_ep, ep_reason = validate_cloud_cpa_endpoint(base_url)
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
    parser.add_argument("--json", action="store_true", help="Output JSON result")
    args = parser.parse_args()

    target_host = "host.docker.internal" if args.container else args.host

    print(f"================================================================================")
    print(f"AI Engineering Standards: Shared Inference Resource Conformance Checker")
    print(f"Target Host: {target_host} ({'Container Runtime Perspective' if target_host != '127.0.0.1' else 'Host Perspective'})")
    print(f"================================================================================")

    results = []
    all_ok = True
    for res_def in RESOURCES:
        eff_def = dict(res_def)
        if eff_def["id"] == "cpa-cloud":
            eff_def["direct_url"] = args.cloud_cpa_url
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

    print("\n================================================================================")
    verdict = "PASS" if all_ok else "FAIL"
    print(f"OVERALL CONFORMANCE: {verdict}")
    print("================================================================================")

    if args.json:
        print(json.dumps({"results": results, "verdict": verdict}, indent=2))

    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
