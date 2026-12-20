"""XXE-safe nmap XML and Wazuh JSON summaries. Nothing is executed."""

from __future__ import annotations

import json
from typing import Any

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
from fastapi import HTTPException
from xml.etree.ElementTree import ParseError

MAX_UPLOAD_BYTES = 5 * 1024 * 1024


def parse_upload(payload: bytes) -> dict[str, object]:
    if len(payload) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="upload exceeds 5MB")
    if not payload.strip():
        raise HTTPException(status_code=400, detail="empty upload")
    text = payload.decode("utf-8", errors="replace").lstrip()
    if text.startswith("<"):
        return _parse_nmap(text)
    if text.startswith("{") or text.startswith("["):
        return _parse_wazuh(text)
    raise HTTPException(status_code=400, detail="unsupported upload")


def _parse_nmap(text: str) -> dict[str, object]:
    if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
        raise HTTPException(status_code=400, detail="xml rejected")
    try:
        root = ElementTree.fromstring(text)
    except (DefusedXmlException, ParseError, ValueError):
        raise HTTPException(status_code=400, detail="xml rejected") from None
    if not str(root.tag).endswith("nmaprun"):
        raise HTTPException(status_code=400, detail="unsupported xml")
    hosts: list[dict[str, object]] = []
    open_ports = 0
    for host in root.findall("host"):
        address = ""
        addr = host.find("address")
        if addr is not None:
            address = str(addr.attrib.get("addr") or "")
        state_el = host.find("status")
        state = str(state_el.attrib.get("state") or "") if state_el is not None else ""
        ports: list[str] = []
        for port in host.findall("./ports/port"):
            port_state = port.find("state")
            if port_state is None or port_state.attrib.get("state") != "open":
                continue
            service = port.find("service")
            name = str(service.attrib.get("name") or "unknown") if service is not None else "unknown"
            product = str(service.attrib.get("product") or "") if service is not None else ""
            label = f"{port.attrib.get('protocol', 'tcp')}/{port.attrib.get('portid', '?')} {name}"
            if product:
                label = f"{label} ({product})"
            ports.append(label)
            open_ports += 1
        hosts.append({"address": address, "state": state, "ports": ports})
    lines = [
        "# Nmap summary",
        "",
        f"- Hosts: {len(hosts)}",
        f"- Open ports: {open_ports}",
        "",
    ]
    for host in hosts:
        lines.append(f"## {host['address'] or 'unknown'} ({host['state'] or 'unknown'})")
        ports = host["ports"]
        if not ports:
            lines.append("- no open ports")
        else:
            lines.extend(f"- {port}" for port in ports)
        lines.append("")
    return {
        "kind": "nmap",
        "stats": {"hosts": len(hosts), "open_ports": open_ports},
        "markdown": "\n".join(lines).strip() + "\n",
    }


def _as_alerts(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if not isinstance(payload, dict):
        return []
    for key in ("alerts", "data", "hits"):
        value = payload.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
        if isinstance(value, dict):
            nested = _as_alerts(value)
            if nested:
                return nested
    if "rule" in payload or "agent" in payload:
        return [payload]
    return []


def _parse_wazuh(text: str) -> dict[str, object]:
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="malformed json") from None
    alerts = _as_alerts(payload)
    if not alerts:
        raise HTTPException(status_code=400, detail="unsupported json")
    lines = ["# Wazuh summary", "", f"- Alerts: {len(alerts)}", ""]
    levels: list[int] = []
    for alert in alerts[:50]:
        rule = alert.get("rule") if isinstance(alert.get("rule"), dict) else {}
        agent = alert.get("agent") if isinstance(alert.get("agent"), dict) else {}
        description = str(rule.get("description") or alert.get("full_log") or "alert")[:240]
        level = rule.get("level")
        if isinstance(level, int):
            levels.append(level)
        rule_id = rule.get("id") or "-"
        agent_name = agent.get("name") or "-"
        when = str(alert.get("timestamp") or "")
        lines.append(f"- [{level if level is not None else '-'}] {agent_name} rule {rule_id}: {description}")
        if when:
            lines.append(f"  - {when}")
    if len(alerts) > 50:
        lines.append(f"- {len(alerts) - 50} more alerts omitted")
    return {
        "kind": "wazuh",
        "stats": {
            "alerts": len(alerts),
            "max_level": max(levels) if levels else None,
        },
        "markdown": "\n".join(lines).strip() + "\n",
    }
