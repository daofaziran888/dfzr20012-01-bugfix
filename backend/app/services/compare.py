"""版本比对领域服务：比对合同新旧版本差异，与合同登记模块联动。"""
from __future__ import annotations

from difflib import unified_diff
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class CompareService(BaseModuleService):
    MODULE = "compare"
    ENTITY = "比对记录"
    OPERATION_TERM = "确认比对"
    LIST_FIELDS = ["基准版本", "对比版本", "差异数量", "比对时间", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["基准版本", "对比版本", "差异数量"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认比对": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def compare_contracts(self, base_contract_id: int, compare_contract_id: int) -> dict[str, Any]:
        """比对新旧两个合同版本的差异。

        从 contract 模块获取两个合同的字段信息（合同名称、签约主体、合同金额、
        签署日期、备注说明），逐字段比对差异。
        """
        base_contract = store.find("contract", base_contract_id)
        compare_contract = store.find("contract", compare_contract_id)

        if not base_contract or not compare_contract:
            return {"error": "合同不存在", "base_exists": base_contract is not None, "compare_exists": compare_contract is not None}

        # 比对的字段
        compare_fields = ["合同名称", "签约主体", "合同金额", "签署日期", "备注说明"]
        diffs: list[dict[str, Any]] = []
        diff_count = 0

        for field in compare_fields:
            base_val = str(base_contract.get(field, ""))
            comp_val = str(compare_contract.get(field, ""))
            if base_val != comp_val:
                diff_count += 1
                # 使用 difflib 生成详细的字符级差异
                base_lines = base_val.split("\n")
                comp_lines = comp_val.split("\n")
                diff_text = "\n".join(
                    unified_diff(
                        base_lines, comp_lines,
                        fromfile=f"基准版本.{field}",
                        tofile=f"对比版本.{field}",
                    )
                )
                diffs.append({
                    "field": field,
                    "base_value": base_val,
                    "compare_value": comp_val,
                    "diff": diff_text,
                })

        # 保存比对记录
        values = {
            "基准版本": f"合同#{base_contract_id}: {base_contract.get('合同名称', '')}",
            "对比版本": f"合同#{compare_contract_id}: {compare_contract.get('合同名称', '')}",
            "差异数量": diff_count,
        }
        entry_result, _ = self.create_entry(values)
        compare_result = entry_result if entry_result else {}

        return {
            "compare_id": compare_result.get("id") if isinstance(compare_result, dict) else None,
            "base_contract": {"id": base_contract_id, "name": base_contract.get("合同名称", "")},
            "compare_contract": {"id": compare_contract_id, "name": compare_contract.get("合同名称", "")},
            "diff_count": diff_count,
            "diffs": diffs,
        }

    def get_compare_history(self, contract_id: int) -> list[dict[str, Any]]:
        """获取某个合同的所有比对历史。"""
        rows = store.rows(self.MODULE)
        return sorted(
            [row for row in rows if f"合同#{contract_id}" in str(row.get("基准版本", ""))],
            key=lambda r: r.get("id", 0),
        )
