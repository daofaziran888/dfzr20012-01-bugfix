"""补充协议领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class AmendmentService(BaseModuleService):
    MODULE = "amendment"
    ENTITY = "补充协议"
    OPERATION_TERM = "登记补充"
    ACTION_HOLD = None
    LIST_FIELDS = ["原始合同", "补充内容", "签署日期", "生效条件", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["原始合同", "补充内容", "签署日期"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"登记补充": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
