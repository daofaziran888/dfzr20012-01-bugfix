"""归档记录领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class ArchiveService(BaseModuleService):
    MODULE = "archive"
    ENTITY = "归档"
    OPERATION_TERM = "入库归档"
    ACTION_HOLD = None
    LIST_FIELDS = ["归档分类", "保存位置", "保管期限", "归档日期", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["归档分类", "保存位置", "保管期限"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"入库归档": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
