"""扫描证据：把一次扫描的命中明细规范化成可核对、可复用的证据。

扫描报告在落库时保存命中明细快照（证据），风险记录凭「风险接收回执」
引用同一份证据。回执号、证据指纹和命中编号都由这里统一生成，避免
扫描模块和风险模块各自拼装导致对不上。
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

RECEIPT_PREFIX = "RCV"


def normalize_findings(raw_findings: Any) -> list[dict[str, Any]]:
    """把规则引擎（或旧报告里保存的）命中明细整理成统一结构。"""
    normalized: list[dict[str, Any]] = []
    for raw in raw_findings or []:
        if not isinstance(raw, dict):
            continue
        rule_id = str(raw.get("rule_id") or raw.get("规则ID") or "").strip()
        if not rule_id:
            # 没有规则编号就无法把命中与回执一一对应，保留给调用方报告异常。
            continue
        excerpts = raw.get("matched_excerpts")
        if excerpts is None:
            excerpts = raw.get("excerpts")
        normalized.append({
            "rule_id": rule_id,
            "rule_name": str(raw.get("rule_name") or raw.get("风险类型") or ""),
            "risk_level": str(raw.get("risk_level") or raw.get("严重程度") or ""),
            "risk_category": str(raw.get("risk_category") or raw.get("category") or ""),
            "suggestion": str(raw.get("suggestion") or ""),
            "resolution": str(raw.get("resolution") or ""),
            "matched_excerpts": [str(item) for item in (excerpts or [])],
            "hit_level": str(raw.get("hit_level") or ""),
            "hit_id": f"{rule_id}",
        })
    return normalized


def fingerprint(contract_name: str, scan_code: str, findings: list[dict[str, Any]]) -> str:
    """对同一份扫描证据生成稳定指纹，供回执核对。"""
    payload = {
        "contract": contract_name,
        "scan_code": scan_code,
        "findings": [
            {
                "rule_id": item.get("rule_id"),
                "rule_name": item.get("rule_name"),
                "risk_level": item.get("risk_level"),
                "matched_excerpts": item.get("matched_excerpts", []),
                "suggestion": item.get("suggestion"),
                "resolution": item.get("resolution"),
            }
            for item in findings
        ],
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:16]


def receipt_code(scan_id: int, rule_id: str) -> str:
    """风险接收回执号：扫描报告 + 命中规则，天然可核对。"""
    return f"{RECEIPT_PREFIX}-S{int(scan_id):04d}-{rule_id}"


def find_hit(evidence: dict[str, Any] | None, rule_id: str) -> dict[str, Any] | None:
    if not isinstance(evidence, dict):
        return None
    return next(
        (item for item in evidence.get("findings", []) if item.get("rule_id") == rule_id),
        None,
    )
