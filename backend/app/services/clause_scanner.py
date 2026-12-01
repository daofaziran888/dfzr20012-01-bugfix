"""条款扫描领域服务：集成规则引擎，扫描合同时自动关联风险记录和审查规则。

一次扫描的核心产物是「扫描证据」：报告落库时把命中明细（规则编号、
风险等级、命中片段、建议方案）整理成快照，并用稳定指纹标识。风险记录
凭「风险接收回执」引用这份快照，报告确认时只认同一份证据，不再重新跑
今天的规则去猜旧待办。
"""
from __future__ import annotations

import re
from typing import Any

from app.services.base import BaseModuleService
from app.services.rule_engine import scan_clause, calculate_overall_risk, get_enabled_rules
from app.services.scan_evidence import fingerprint, find_hit, normalize_findings, receipt_code
from app.store import store

HIT_COUNT_PATTERN = re.compile(r"(\d+)\s*项风险")


class ScanEvidenceError(RuntimeError):
    """命中无法凭同一份扫描证据办理时抛出的收件异常。"""


class ClauseScannerService(BaseModuleService):
    MODULE = "clause_scanner"
    ENTITY = "扫描报告"
    OPERATION_TERM = "确认扫描"
    LIST_FIELDS = ["被扫合同", "扫描范围", "扫描结果", "风险等级", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["被扫合同", "扫描范围", "扫描结果"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认扫描": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    # ---------- 登记：落库即保存证据并派发待办 ----------

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        """登记扫描报告：报告先落库，随后立刻按证据派发风险待办。"""
        entry, missing = super().create_entry(values)
        if entry is None:
            return None, missing
        self._dispatch_evidence(entry)
        return entry, []

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super()._create_entry(values)
        if entry is None:
            return None, missing

        scan_id = int(entry["id"])
        entry["登记编号"] = entry.get("登记编号") or f"CLAU-{scan_id:04d}"
        entry["生效版本"] = entry.get("生效版本") or f"scan-{scan_id}"

        clause_text = str(values.get("扫描结果") or "").strip()
        contract_name = str(values.get("被扫合同") or "").strip()

        # 没有条款文本时无法形成命中明细：既不能派发，也不能在确认时猜。
        if not clause_text or clause_text == "—":
            entry["扫描结果"] = "未执行扫描"
            entry["风险等级"] = "未评估"
            entry["_evidence"] = None
            entry["_evidence_status"] = "missing"
            entry["_evidence_reason"] = "登记时未提供可扫描的条款文本，缺少命中明细"
            entry["_scan_note"] = entry.get("备注说明") or "未执行扫描"
            entry["备注说明"] = f"{entry['_scan_note']}；缺少可核对的命中明细"
            entry["_dispatch"] = {
                "complete": False, "created": [], "skipped": [], "errors": [],
                "message": entry["_evidence_reason"],
            }
            return entry, []

        raw_findings = scan_clause(clause_text)
        findings = normalize_findings(raw_findings)
        risk_summary = calculate_overall_risk(findings)
        scan_code = str(entry["登记编号"])
        evidence_fingerprint = fingerprint(contract_name, scan_code, findings)

        entry["扫描结果"] = f"共发现{len(findings)}项风险"
        entry["风险等级"] = risk_summary["overall_risk"]
        entry["_evidence"] = {
            "scan_code": scan_code,
            "contract_name": contract_name,
            "fingerprint": evidence_fingerprint,
            "findings": findings,
        }
        entry["_evidence_status"] = "complete"
        entry["_scan_note"] = (
            f"扫描完成：高风险{risk_summary['high_count']}项、"
            f"中风险{risk_summary['medium_count']}项、"
            f"低风险{risk_summary['low_count']}项；证据指纹 {evidence_fingerprint}"
        )
        entry["备注说明"] = entry["_scan_note"]
        entry["_dispatch"] = {
            "complete": False, "created": [], "skipped": [], "errors": [],
            "message": "待派发",
        }
        return entry, []

    # ---------- 派发：按命中逐笔写入，已有回执的命中不再派发 ----------

    def _dispatch_evidence(self, entry: dict[str, Any]) -> dict[str, Any]:
        scan_id = int(entry["id"])
        evidence = entry.get("_evidence")
        if not isinstance(evidence, dict):
            return self._record_dispatch(
                entry, created=[], skipped=[], errors=[],
                message=entry.get("_evidence_reason") or "报告缺少命中明细快照",
            )

        contract_name = str(evidence.get("contract_name") or entry.get("被扫合同") or "")
        evidence_fingerprint = str(evidence.get("fingerprint") or "")
        findings = evidence.get("findings") or []

        created: list[str] = []
        skipped: list[str] = []
        errors: list[dict[str, str]] = []
        for hit in findings:
            rule_id = str(hit.get("rule_id") or "")
            try:
                outcome = self._dispatch_hit(
                    scan_id, contract_name, evidence_fingerprint, hit,
                )
            except Exception as exc:  # 收件异常：记录原因，仍尝试其余命中
                errors.append({"rule_id": rule_id, "reason": str(exc)})
                continue
            if outcome == "created":
                created.append(rule_id)
            else:
                skipped.append(rule_id)

        if errors:
            message = "收件异常：" + "；".join(
                f"{item['rule_id']}（{item['reason']}）" for item in errors
            )
        elif not findings:
            message = "本次扫描无命中，可直接确认结案"
        else:
            message = f"命中均已收到风险接收回执（新派发{len(created)}项、已接收{len(skipped)}项）"
        return self._record_dispatch(
            entry, created=created, skipped=skipped, errors=errors, message=message,
        )

    def _dispatch_hit(
        self,
        scan_id: int,
        contract_name: str,
        evidence_fingerprint: str,
        hit: dict[str, Any],
    ) -> str:
        """把一条命中写成风险待办；返回 created 或 skipped。

        以「扫描报告 + 规则编号」为幂等键，同一笔命中只会收到一次回执。
        """
        rule_id = str(hit["rule_id"])
        receipt = receipt_code(scan_id, rule_id)

        with store.edit("risk_entry"):
            rows = store.rows("risk_entry")
            existing = next(
                (
                    row for row in rows
                    if row.get("_receipt") == receipt
                    or (row.get("_scan_id") == scan_id and row.get("_rule_id") == rule_id)
                ),
                None,
            )
            if existing is not None:
                # 已收到的命中不重复派发，但必须指向同一份扫描证据。
                if existing.get("_receipt") != receipt:
                    raise ScanEvidenceError(
                        f"已有风险记录 {existing.get('登记编号', existing.get('id'))} "
                        f"对应命中 {rule_id}，但缺少回执 {receipt}"
                    )
                if evidence_fingerprint and existing.get("_evidence_fingerprint") not in ("", None, evidence_fingerprint):
                    raise ScanEvidenceError(
                        f"已有风险记录 {existing.get('登记编号', existing.get('id'))} "
                        f"的接收回执 {receipt} 与本次扫描证据指纹不一致"
                    )
                return "skipped"

            max_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
            excerpt = (hit.get("matched_excerpts") or [""])[0]
            risk_record = {
                "id": max_id,
                "风险类型": hit.get("rule_name", ""),
                "涉及条款": contract_name,
                "严重程度": hit.get("risk_level", ""),
                "处置状态": "待处置",
                "接收回执": receipt,
                "登记编号": f"RISK-{max_id:04d}",
                "负责人": "系统自动",
                "生效版本": f"scan-{scan_id}",
                "备注说明": (
                    f"扫描发现：{str(hit.get('suggestion', ''))[:50]}...\n"
                    f"风险接收回执 {receipt}；证据指纹 {evidence_fingerprint}"
                ),
                "status": "草稿",
                "pending": True,
                "abnormal": hit.get("risk_level") == "高风险",
                "_scan_id": scan_id,
                "_scan_code": f"CLAU-{scan_id:04d}",
                "_rule_id": rule_id,
                "_resolution": hit.get("resolution", ""),
                "_suggestion": hit.get("suggestion", ""),
                "_hit_excerpt": excerpt,
                "_receipt": receipt,
                "_evidence_fingerprint": evidence_fingerprint,
            }
            rows.append(risk_record)
            return "created"

    def _record_dispatch(
        self,
        entry: dict[str, Any],
        *,
        created: list[str],
        skipped: list[str],
        errors: list[dict[str, str]],
        message: str,
    ) -> dict[str, Any]:
        scan_id = int(entry["id"])
        evidence = entry.get("_evidence")
        expected = len(evidence.get("findings", [])) if isinstance(evidence, dict) else 0
        dispatch = {
            "complete": not errors and len(created) + len(skipped) == expected,
            "created": created,
            "skipped": skipped,
            "errors": errors,
            "message": message,
        }

        scan_note = str(entry.get("_scan_note") or entry.get("备注说明") or "")
        if errors:
            note = f"{scan_note}；收件异常：{message}"
        elif expected == 0 and isinstance(evidence, dict):
            note = f"{scan_note}；本次扫描无命中"
        else:
            note = f"{scan_note}；{message}"

        with store.edit(self.MODULE):
            row = store.find(self.MODULE, scan_id)
            if row is not None:
                row["_dispatch"] = dispatch
                row["备注说明"] = note

        entry["_dispatch"] = dispatch
        entry["备注说明"] = note
        return dispatch

    # ---------- 确认：核对全部命中是否都能凭同一份证据办理 ----------

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action == self.OPERATION_TERM:
            return self._confirm_scan(entry_id)
        return super().run_action(entry_id, action)

    def _confirm_scan(self, entry_id: int) -> tuple[dict[str, Any] | None, str]:
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if entry.get("status") == "已撤回":
            return None, "已撤回的扫描报告不能确认完成"

        scan_code = str(entry.get("登记编号") or f"CLAU-{int(entry_id):04d}")
        evidence = entry.get("_evidence")

        # 存量报告：没有命中明细快照时，宁可拒绝也不用今天的规则重建旧待办。
        if not isinstance(evidence, dict):
            declared = self._declared_hit_count(entry)
            if declared == 0:
                confirmed, message = super().run_action(entry_id, self.OPERATION_TERM)
                return confirmed, (
                    f"{message}（扫描报告 {scan_code} 无命中，正常结案）"
                    if confirmed is not None else message
                )
            reason = entry.get("_evidence_reason") or "缺少可核对的命中明细快照"
            detail = f"，报告声明命中{declared}项" if declared else ""
            return None, (
                f"扫描报告 {scan_code} 无法确认：{reason}{detail}。"
                f"已保留原报告，不能用当前规则推测旧待办"
            )

        findings = evidence.get("findings") or []
        evidence_fingerprint = str(evidence.get("fingerprint") or "")

        # 恢复登记：补齐缺失的命中，已收到的命中不会重复派发。
        dispatch = self._dispatch_evidence(entry)
        entry = self.get_entry(entry_id) or entry

        problems: list[str] = []
        risk_rows = store.rows("risk_entry")
        for hit in findings:
            rule_id = str(hit.get("rule_id") or "")
            expected_receipt = receipt_code(int(entry_id), rule_id)
            match = next(
                (row for row in risk_rows if row.get("_receipt") == expected_receipt),
                None,
            )
            if match is None:
                reason = next(
                    (item["reason"] for item in dispatch.get("errors", [])
                     if item.get("rule_id") == rule_id),
                    "未生成风险接收回执",
                )
                problems.append(f"- 命中 {rule_id}：{reason}")
                continue
            if match.get("_scan_id") != int(entry_id) or match.get("_rule_id") != rule_id:
                problems.append(f"- 命中 {rule_id}：接收回执指向了其他扫描证据")
                continue
            if evidence_fingerprint and match.get("_evidence_fingerprint") != evidence_fingerprint:
                problems.append(f"- 命中 {rule_id}：接收回执与本次扫描证据指纹不一致")
                continue
            if hit.get("rule_name") and match.get("风险类型") != hit["rule_name"]:
                problems.append(
                    f"- 命中 {rule_id}：风险类型「{match.get('风险类型')}」与原命中"
                    f"「{hit['rule_name']}」不一致"
                )

        if problems:
            return None, (
                f"扫描报告 {scan_code} 收件异常，暂不能确认完成："
                + "；".join(problems)
                + "。可回到扫描页面再次确认以补收缺失命中"
            )

        confirmed, message = super().run_action(entry_id, self.OPERATION_TERM)
        if confirmed is None:
            return None, message
        if not findings:
            return confirmed, f"{message}（扫描报告 {scan_code} 无命中，正常结案）"
        return confirmed, (
            f"{message}（命中{len(findings)}项均已凭扫描证据 {scan_code} 收到风险接收回执）"
        )

    @staticmethod
    def _declared_hit_count(entry: dict[str, Any]) -> int | None:
        """从报告自身的扫描结果里读声明命中数；读不出就返回 None（缺证）。"""
        text = str(entry.get("扫描结果") or "")
        match = HIT_COUNT_PATTERN.search(text)
        if match is None:
            return None
        try:
            return int(match.group(1))
        except ValueError:
            return None

    # ---------- 兼容入口：直接对合同执行扫描 ----------

    def scan_contract(self, contract_name: str, clause_text: str) -> dict[str, Any]:
        """对指定合同执行条款扫描，返回扫描结果和风险发现。"""
        findings = scan_clause(clause_text)
        risk_summary = calculate_overall_risk(findings)

        values = {
            "被扫合同": contract_name,
            "扫描范围": "全部条款",
            "扫描结果": clause_text,
        }
        scan_result, _ = self.create_entry(values)
        if scan_result is None:
            return {
                "scan_id": 0, "contract_name": contract_name,
                "risk_summary": risk_summary, "findings_count": len(findings),
                "findings": findings, "receipts": [],
                "enabled_rules_count": len(get_enabled_rules()),
            }

        scan_id = int(scan_result["id"])
        evidence = scan_result.get("_evidence") or {}
        receipts = [
            receipt_code(scan_id, str(hit.get("rule_id") or ""))
            for hit in evidence.get("findings", [])
        ]
        scan_result["findings"] = [{
            "rule_name": f["rule_name"],
            "risk_level": f["risk_level"],
            "category": f["risk_category"],
            "suggestion": f["suggestion"],
            "resolution": f["resolution"],
            "excerpts": f["matched_excerpts"],
        } for f in findings]

        return {
            "scan_id": scan_id,
            "contract_name": contract_name,
            "risk_summary": risk_summary,
            "findings_count": len(findings),
            "findings": findings,
            "receipts": receipts,
            "dispatch": scan_result.get("_dispatch"),
            "enabled_rules_count": len(get_enabled_rules()),
        }
