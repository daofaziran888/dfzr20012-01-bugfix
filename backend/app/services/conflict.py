"""条款冲突领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class ConflictService(BaseModuleService):
    MODULE = "conflict"
    ENTITY = "冲突记录"
    OPERATION_TERM = "调解冲突"
    ACTION_HOLD = None
    LIST_FIELDS = ["冲突条款", "冲突根源", "协商方案", "最终结果", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["冲突条款", "冲突根源", "协商方案"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"调解冲突": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
