"""签章管理领域服务：审批通过后签章登记，与审批流程联动。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class StampService(BaseModuleService):
    MODULE = "stamp"
    ENTITY = "签章记录"
    OPERATION_TERM = "登记用章"
    LIST_FIELDS = ["签章类型", "用章时间", "用章人员", "审批单号", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["签章类型", "用章时间", "用章人员"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"登记用章": "已确认", "确认登记": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def get_stamps_by_approval(self, approval_code: str) -> list[dict[str, Any]]:
        """获取某审批单号下的所有签章记录。"""
        rows = store.rows(self.MODULE)
        return [
            row for row in rows
            if row.get("审批单号") == approval_code
        ]

    def get_pending_stamps(self) -> list[dict[str, Any]]:
        """获取所有待签章的记录。"""
        rows = store.rows(self.MODULE)
        return [row for row in rows if row.get("pending")]
