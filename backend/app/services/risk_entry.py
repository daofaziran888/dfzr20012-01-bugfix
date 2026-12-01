"""风险记录领域服务：接收扫描结果、触发修正建议生成、支持按合同和风险等级查询。

风险待办凭「风险接收回执」与扫描报告一一对应：回执号由扫描报告和命中
规则组成，法务据此找到原命中；登记风险时再核对回执与扫描证据指纹，
生成的修正建议继续引用同一份扫描证据。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.scan_evidence import find_hit
from app.store import store


class RiskEntryService(BaseModuleService):
    MODULE = "risk_entry"
    ENTITY = "风险条目"
    OPERATION_TERM = "登记风险"
    LIST_FIELDS = [
        "风险类型", "涉及条款", "严重程度", "处置状态", "接收回执",
        "登记编号", "负责人", "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["风险类型", "涉及条款", "严重程度"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"登记风险": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def query_by_contract(self, contract_name: str) -> list[dict[str, Any]]:
        """按合同名称查询关联的所有风险记录。"""
        rows = store.rows(self.MODULE)
        return [
            row for row in rows
            if contract_name in str(row.get("涉及条款", ""))
        ]

    def query_by_risk_level(self, risk_level: str) -> list[dict[str, Any]]:
        """按风险等级查询风险记录。"""
        rows = store.rows(self.MODULE)
        return [
            row for row in rows
            if row.get("严重程度") == risk_level
        ]

    def query_by_scan(self, scan_id: int) -> list[dict[str, Any]]:
        """按扫描报告查询由它派发的风险记录。"""
        rows = store.rows(self.MODULE)
        return [row for row in rows if row.get("_scan_id") == scan_id]

    def get_risk_statistics(self) -> dict[str, Any]:
        """返回风险统计汇总：按等级和处置状态分组。"""
        rows = store.rows(self.MODULE)
        by_level = {"高风险": 0, "中风险": 0, "低风险": 0}
        by_disposal: dict[str, int] = {}
        for row in rows:
            level = row.get("严重程度", "")
            if level in by_level:
                by_level[level] += 1
            disposal = row.get("处置状态", "未处置")
            by_disposal[disposal] = by_disposal.get(disposal, 0) + 1

        return {
            "total": len(rows),
            "by_level": by_level,
            "by_disposal": by_disposal,
            "pending": sum(1 for row in rows if row.get("pending")),
            "abnormal": sum(1 for row in rows if row.get("abnormal")),
        }

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        """重写以支持在 edit 上下文外执行跨模块操作。"""
        if action == self.OPERATION_TERM:
            entry, msg = self._register_risk(entry_id)
        else:
            with store.edit(self.MODULE):
                entry, msg = self._run_action(entry_id, action)
        # 在 edit 上下文外创建跨模块记录
        if entry and action == self.OPERATION_TERM:
            self._create_replacement_suggestion(entry)
        return entry, msg

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        return super()._run_action(entry_id, action)

    # ---------- 登记风险：先凭回执核对原命中 ----------

    def _register_risk(self, entry_id: int) -> tuple[dict[str, Any] | None, str]:
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"

        problem = self._receipt_problem(entry)
        if problem:
            return None, problem

        with store.edit(self.MODULE):
            row = store.find(self.MODULE, entry_id)
            if row is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            target = self.ACTION_RULES[self.OPERATION_TERM]
            row["status"] = target
            row["pending"] = target not in ("已确认", self.STATUS_ORDER[-1])
            row["abnormal"] = False
            row["处置状态"] = "已登记"
        return row, f"{self.ENTITY}已{self.OPERATION_TERM}"

    def _receipt_problem(self, entry: dict[str, Any]) -> str | None:
        """核对风险接收回执是否仍指向扫描报告里的原命中。

        没有回执的历史风险记录（种子数据/手工登记）保持原有登记方式。
        """
        receipt = entry.get("接收回执")
        scan_id = entry.get("_scan_id")
        rule_id = entry.get("_rule_id")
        if not receipt and scan_id is None:
            return None
        if not receipt:
            return f"风险条目 {entry.get('登记编号')} 缺少风险接收回执，无法核对原命中"
        if scan_id is None or not rule_id:
            return f"风险接收回执 {receipt} 缺少扫描报告或命中编号，无法核对原命中"

        scan = store.find("clause_scanner", int(scan_id))
        if scan is None:
            return f"风险接收回执 {receipt} 对应的扫描报告 {scan_id} 不存在或已归档"
        evidence = scan.get("_evidence")
        hit = find_hit(evidence, str(rule_id))
        if hit is None:
            return (
                f"风险接收回执 {receipt} 在扫描报告 "
                f"{scan.get('登记编号', scan_id)} 中找不到命中 {rule_id}"
            )
        expected_fingerprint = entry.get("_evidence_fingerprint")
        if expected_fingerprint and evidence.get("fingerprint") != expected_fingerprint:
            return (
                f"风险接收回执 {receipt} 与扫描报告 "
                f"{scan.get('登记编号', scan_id)} 的证据指纹不一致"
            )
        if hit.get("risk_level") != entry.get("严重程度"):
            return (
                f"风险接收回执 {receipt} 的严重程度与扫描证据不一致："
                f"记录为{entry.get('严重程度')}，证据为{hit.get('risk_level')}"
            )
        return None

    def _create_replacement_suggestion(self, risk_entry: dict[str, Any]) -> None:
        """根据风险记录生成修正建议，并继续关联原扫描证据。"""
        resolution = risk_entry.get("_resolution", "")
        note = risk_entry.get("备注说明", "")

        with store.edit("replacement"):
            repl_rows = store.rows("replacement")
            # 同一条风险只生成一条建议，重复点击登记不再追加。
            existing = next(
                (row for row in repl_rows if row.get("_risk_id") == risk_entry.get("id")),
                None,
            )
            if existing is not None:
                return

            max_id = max((int(row.get("id", 0)) for row in repl_rows), default=0) + 1
            receipt = risk_entry.get("接收回执", "")
            scan_code = risk_entry.get("_scan_code", "")
            evidence_fingerprint = risk_entry.get("_evidence_fingerprint", "")

            evidence_note = ""
            if scan_code:
                evidence_note = (
                    f"\n扫描报告：{scan_code}"
                    f"\n风险接收回执：{receipt}"
                    f"\n证据指纹：{evidence_fingerprint}"
                )

            repl_record = {
                "id": max_id,
                "原文摘录": risk_entry.get("_hit_excerpt") or str(risk_entry.get("涉及条款", "")),
                "风险说明": (
                    f"风险类型：{risk_entry.get('风险类型', '')}，"
                    f"严重程度：{risk_entry.get('严重程度', '')}"
                ),
                "修正方案": resolution or "请根据风险提示调整相关条款",
                "增补条款": "",
                "登记编号": f"REPL-{max_id:04d}",
                "负责人": risk_entry.get("负责人", "系统自动"),
                "生效版本": risk_entry.get("生效版本", ""),
                "备注说明": (
                    f"基于风险记录 {risk_entry.get('登记编号', '')} 自动生成"
                    f"{evidence_note}\n{note}"
                ),
                "status": "草稿",
                "pending": True,
                "abnormal": risk_entry.get("严重程度") == "高风险",
                "_risk_id": risk_entry.get("id"),
                "_linked_risk": risk_entry.get("登记编号", ""),
                "_scan_id": risk_entry.get("_scan_id"),
                "_scan_code": scan_code,
                "_rule_id": risk_entry.get("_rule_id"),
                "_receipt": receipt,
                "_evidence_fingerprint": evidence_fingerprint,
            }
            repl_rows.append(repl_record)
