"""模板管理领域服务：提供模板启用、版本管理和基于模板创建合同的支持。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class TemplateService(BaseModuleService):
    MODULE = "template"
    ENTITY = "模板"
    OPERATION_TERM = "启用模板"
    LIST_FIELDS = ["模板名称", "合同类型", "版本号", "更新日期", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["模板名称", "合同类型", "版本号"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"启用模板": "已确认", "确认启用": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def get_active_templates(self) -> list[dict[str, Any]]:
        """获取所有已启用的有效模板（状态为已确认且非异常）。"""
        rows = store.rows(self.MODULE)
        return [
            row for row in rows
            if row.get("status") == "已确认" and not row.get("abnormal")
        ]

    def get_template_by_type(self, contract_type: str) -> list[dict[str, Any]]:
        """根据合同类型获取模板。"""
        rows = store.rows(self.MODULE)
        return [
            row for row in rows
            if contract_type in str(row.get("合同类型", ""))
            and row.get("status") == "已确认"
        ]

    def create_contract_from_template(
        self, template_id: int, contract_name: str, party: str, amount: float
    ) -> dict[str, Any] | None:
        """基于模板创建合同实例。"""
        from app.services.contract import ContractService

        tmpl = store.find(self.MODULE, template_id)
        if tmpl is None or tmpl.get("status") != "已确认":
            return None

        contract_svc = ContractService()
        return contract_svc.create_from_template(template_id, contract_name, party, amount)
