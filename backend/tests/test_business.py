"""合同风险条款审查台 - 业务测试

覆盖：合同→扫描→风险识别→建议生成完整链路、规则匹配有效性、
审批→签章流转、版本比对.
"""
from __future__ import annotations

import os
import pytest

os.environ["WORKBENCH_DB"] = "runtime/test_workbench.sqlite3"

pytestmark = pytest.mark.usefixtures("clean_db")


# ============================================================
# 测试 1：合同→扫描→风险识别→建议生成 完整链路
# ============================================================
def test_full_review_pipeline():
    from app.services.contract import ContractService
    from app.services.clause_scanner import ClauseScannerService
    from app.services.risk_entry import RiskEntryService
    from app.services.rule_set import RuleSetService
    from app.store import store

    rule_svc = RuleSetService()
    rule_svc.import_builtin_rules()
    enabled = rule_svc.get_enabled_rule_names()
    assert len(enabled) > 10, f"应有>10条规则, 实际{len(enabled)}"

    contract_svc = ContractService()
    entry, missing = contract_svc.create_entry({
        "合同名称": "测试软件外包合同", "签约主体": "测试科技有限公司",
        "合同金额": 500000, "签署日期": "2026-10-01",
    })
    assert entry is not None, f"创建失败: {missing}"
    assert entry["status"] == "草稿"

    updated, msg = contract_svc.run_action(entry["id"], "登记合同")
    assert updated is not None, f"确认失败: {msg}"

    clause = """第1条 违约责任：违约金为合同总额50%赔偿包括直接间接预期利益损失.
第2条 知识产权：归属尚未明确约定.
第3条 保密义务：无限期保密.
第4条 合同解除：甲方可随时单方解除不承担违约责任."""

    scanner = ClauseScannerService()
    result = scanner.scan_contract("测试软件外包合同", clause)
    assert result is not None
    assert result["findings_count"] > 0, f"应发现风险, 实际: {result['findings_count']}"

    risk_svc = RiskEntryService()
    high_risks = risk_svc.query_by_risk_level("高风险")
    assert len(high_risks) >= 1, f"应有高风险记录, 实际: {len(high_risks)}"

    all_risks = risk_svc.query_by_contract("测试软件外包合同")
    assert len(all_risks) > 0, f"应有扫描产生的风险记录, 实际: {len(all_risks)}"

    if all_risks:
        first = all_risks[0]
        updated2, msg2 = risk_svc.run_action(first["id"], "登记风险")
        assert updated2 is not None, f"风险确认失败: {msg2}"
        repl_rows = store.rows("replacement")
        linked = [r for r in repl_rows if r.get("_risk_id") == first["id"]]
        assert len(linked) >= 1, "风险确认应自动生成修正建议"


# ============================================================
# 测试 2-4：关键词匹配
# ============================================================
def test_keyword_match_penalty():
    from app.services.rule_engine import scan_clause
    findings = scan_clause("违约金金额为合同总额的50%")
    penalty = [f for f in findings if "违约金" in f["rule_name"]]
    assert len(penalty) >= 1


def test_keyword_match_ip():
    from app.services.rule_engine import scan_clause
    findings = scan_clause("知识产权归属尚未明确约定")
    ip = [f for f in findings if "知识产权" in f["rule_name"]]
    assert len(ip) >= 1


def test_keyword_match_confidential():
    from app.services.rule_engine import scan_clause
    findings = scan_clause("双方承担无限期保密义务,保密信息包括一切信息")
    conf = [f for f in findings if "保密" in f["rule_name"]]
    assert len(conf) >= 1


# ============================================================
# 测试 5-6：正则模式匹配
# ============================================================
def test_pattern_match_penalty():
    from app.services.rule_engine import scan_clause
    findings = scan_clause("违约金超过合同总金额的百分之三十实际损失难以计算")
    penalty = [f for f in findings if f["rule_id"] == "R001"]
    assert len(penalty) >= 1


def test_pattern_match_unilateral():
    from app.services.rule_engine import scan_clause
    findings = scan_clause("甲方有权根据业务需求随时单方解除本合同")
    uni = [f for f in findings if "解约" in f["rule_name"] or "解除" in f["rule_name"]]
    assert len(uni) >= 1


# ============================================================
# 测试 7：风险等级计算
# ============================================================
def test_risk_level_calculation():
    from app.services.rule_engine import calculate_overall_risk

    findings = [
        {"risk_level": "高风险", "risk_category": "责任条款"},
        {"risk_level": "高风险", "risk_category": "知识产权"},
        {"risk_level": "高风险", "risk_category": "担保条款"},
        {"risk_level": "中风险", "risk_category": "保密条款"},
        {"risk_level": "中风险", "risk_category": "争议解决"},
    ]
    r = calculate_overall_risk(findings)
    assert r["overall_risk"] == "高风险"
    assert r["risk_score"] == 13
    assert r["high_count"] == 3

    f2 = [{"risk_level": "高风险", "risk_category": "责任条款"},
          {"risk_level": "中风险", "risk_category": "保密条款"}]
    assert calculate_overall_risk(f2)["overall_risk"] == "中风险"

    f3 = [{"risk_level": "低风险", "risk_category": "程序条款"}]
    assert calculate_overall_risk(f3)["overall_risk"] == "低风险"

    r4 = calculate_overall_risk([])
    assert r4["overall_risk"] == "无风险"
    assert r4["risk_score"] == 0


# ============================================================
# 测试 8：审批→签章流转
# ============================================================
def test_approval_triggers_stamp():
    from app.services.contract import ContractService
    from app.services.clause_scanner import ClauseScannerService
    from app.services.risk_entry import RiskEntryService
    from app.services.replacement import ReplacementService
    from app.services.approval import ApprovalService
    from app.services.rule_set import RuleSetService
    from app.store import store

    RuleSetService().import_builtin_rules()
    ContractService().create_entry({
        "合同名称": "审批签章测试合同", "签约主体": "测试公司", "合同金额": 300000,
    })

    scanner = ClauseScannerService()
    scanner.scan_contract("审批签章测试合同",
                          "违约金过高超过总额百分之五十.甲方可随时单方解除合同.")

    risk_svc = RiskEntryService()
    risks = risk_svc.query_by_contract("审批签章测试合同")
    assert len(risks) > 0, f"扫描应产生风险记录, 实际: {len(risks)}"

    risk_svc.run_action(risks[0]["id"], "登记风险")

    repl_rows = store.rows("replacement")
    linked_repl = [r for r in repl_rows if r.get("_risk_id") == risks[0]["id"]]
    assert len(linked_repl) > 0, "应有修正建议"

    repl_svc = ReplacementService()
    repl_svc.run_action(linked_repl[0]["id"], "采纳建议")

    approval_rows = store.rows("approval")
    linked_apvr = [a for a in approval_rows if a.get("_replacement_id") == linked_repl[0]["id"]]
    assert len(linked_apvr) >= 1, "应有审批节点"

    ApprovalService().run_action(linked_apvr[0]["id"], "审批通过")

    stamp_rows = store.rows("stamp")
    linked_stamp = [s for s in stamp_rows if s.get("_approval_id") == linked_apvr[0]["id"]]
    assert len(linked_stamp) >= 1, "应有签章记录"
    assert linked_stamp[0]["签章类型"] == "合同专用章"


# ============================================================
# 测试 9：版本比对
# ============================================================
def test_version_compare():
    from app.services.compare import CompareService
    result = CompareService().compare_contracts(1, 3)
    assert result is not None
    assert "error" not in result
    assert result["diff_count"] > 0
    assert len(result["diffs"]) > 0
    assert result["base_contract"]["id"] == 1
    assert result["compare_contract"]["id"] == 3
    for d in result["diffs"]:
        assert d["base_value"] != d["compare_value"]


# ============================================================
# 测试 10：比对历史
# ============================================================
def test_compare_history():
    from app.services.compare import CompareService
    CompareService().compare_contracts(1, 2)
    history = CompareService().get_compare_history(1)
    assert len(history) >= 1
    assert "合同#1" in str(history[0].get("基准版本", ""))


# ============================================================
# 测试 11：模板→合同创建
# ============================================================
def test_template_to_contract():
    from app.services.template import TemplateService
    tmpl_svc = TemplateService()
    active = tmpl_svc.get_active_templates()
    assert len(active) >= 1, f"应有启用的模板, 实际: {len(active)}"

    contract = tmpl_svc.create_contract_from_template(
        active[0]["id"], "模板测试合同", "模板测试公司", 200000)
    assert contract is not None
    assert contract["status"] == "已确认"


# ============================================================
# 测试 12：规则导入
# ============================================================
def test_rule_import():
    from app.services.rule_set import RuleSetService
    from app.store import store

    rule_svc = RuleSetService()
    with store.edit("rule_set"):
        rows = store.rows("rule_set")
        rows.clear()

    result = rule_svc.import_builtin_rules()
    assert result["imported"] >= 18, f"应导入>=18条, 实际: {result['imported']}"
    assert len(store.rows("rule_set")) >= 18, f"数据库应有>=18条, 实际: {len(store.rows('rule_set'))}"
    enabled = rule_svc.get_enabled_rule_names()
    assert len(enabled) >= 15, f"应有>=15条启用规则, 实际: {len(enabled)}"


# ============================================================
# 测试 13：风险统计
# ============================================================
def test_risk_statistics():
    from app.services.risk_entry import RiskEntryService
    stats = RiskEntryService().get_risk_statistics()
    assert stats["total"] >= 5
    assert stats["by_level"]["高风险"] >= 3
    assert stats["by_level"]["中风险"] >= 1


# ============================================================
# 测试 14：扫描自动创建风险记录
# ============================================================
def test_scan_auto_creates_risk_entries():
    from app.services.clause_scanner import ClauseScannerService
    from app.services.rule_set import RuleSetService
    from app.services.risk_entry import RiskEntryService

    RuleSetService().import_builtin_rules()
    scanner = ClauseScannerService()
    scanner.scan_contract("自动测试合同",
                          "违约金超过百分之五十.知识产权归属未定.甲方可随时单方解除合同.")
    risks = RiskEntryService().query_by_contract("自动测试合同")
    assert len(risks) >= 1, f"扫描应创建风险记录, 实际: {len(risks)}"


# ============================================================
# 测试 15：无风险条款
# ============================================================
def test_no_risk_clause():
    from app.services.rule_engine import scan_clause, calculate_overall_risk
    findings = scan_clause("本合同由甲乙双方自愿签订合同期限为一年.")
    r = calculate_overall_risk(findings)
    assert r["overall_risk"] in ("无风险", "低风险")


# ============================================================
# 测试 16：高风险合同评估
# ============================================================
def test_high_risk_contract_assessment():
    from app.services.rule_engine import scan_clause, calculate_overall_risk
    clause = """第1条:违约金为合同总额50%赔偿全部直接和间接损失.
第2条:知识产权归属尚未明确约定.
第3条:保密义务无限期且范围不限.
第4条:甲方有权随意单方解除合同且不承担责任.
第5条:未要求提供任何形式担保."""
    findings = scan_clause(clause)
    r = calculate_overall_risk(findings)
    assert r["overall_risk"] == "高风险", f"应为高风险, 实际: {r['overall_risk']}"
    assert r["high_count"] >= 3
    assert r["risk_score"] >= 9