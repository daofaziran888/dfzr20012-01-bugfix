"""争议案件领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class DisputeService(BaseModuleService):
    MODULE = "dispute"
    ENTITY = "案件"
    OPERATION_TERM = "更新进展"
    ACTION_HOLD = None
    LIST_FIELDS = ["案由", "涉案合同", "标的金额", "处理进展", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["案由", "涉案合同", "标的金额"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"更新进展": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
