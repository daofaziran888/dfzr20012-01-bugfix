"""签约方信息领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class PartyInfoService(BaseModuleService):
    MODULE = "party_info"
    ENTITY = "签约方"
    OPERATION_TERM = "核实主体"
    ACTION_HOLD = None
    LIST_FIELDS = ["主体名称", "统一代码", "法定代表人", "经营状态", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["主体名称", "统一代码", "法定代表人"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"核实主体": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
