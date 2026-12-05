"""溯源码领域服务：校验仓储批次和检测报告已确认后才允许生成溯源码。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class TraceCodeService(BaseModuleService):
    MODULE = "trace_code"
    ENTITY = "溯源码"
    OPERATION_TERM = "生成溯源码"
    LIST_FIELDS = ["溯源码号", "关联批次", "生成日期", "激活状态", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["溯源码号", "关联批次", "生成日期"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"生成溯源码": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
    ACTION_HOLD = None

    def _validate_entry(self, values: dict[str, Any]) -> list[str]:
        errors = []
        warehouse_id = values.get("关联仓储批次")
        if warehouse_id:
            wh = store.find_by_field("warehouse", "登记编号", warehouse_id)
            if wh is None:
                errors.append(f"仓储批次 {warehouse_id} 不存在")
            elif wh.get("status") != "已确认":
                errors.append(f"仓储批次 {warehouse_id} 状态为 {wh.get('status')}，需先确认入库")
        qual_id = values.get("关联检测报告")
        if qual_id:
            qual = store.find_by_field("quality_test", "登记编号", qual_id)
            if qual is None:
                errors.append(f"检测报告 {qual_id} 不存在")
            elif qual.get("status") != "已确认":
                errors.append(f"检测报告 {qual_id} 状态为 {qual.get('status')}，需先确认检测")
        return errors

    def _validate_action(self, entry: dict[str, Any], action: str,
                         payload: dict[str, Any] | None = None) -> str | None:
        if action in ("生成溯源码", "提交确认"):
            warehouse_id = entry.get("关联仓储批次")
            if warehouse_id:
                wh = store.find_by_field("warehouse", "登记编号", warehouse_id)
                if wh and wh.get("status") != "已确认":
                    return f"仓储批次 {warehouse_id} 未确认，无法{action}"
            qual_id = entry.get("关联检测报告")
            if qual_id:
                qual = store.find_by_field("quality_test", "登记编号", qual_id)
                if qual and qual.get("status") != "已确认":
                    return f"检测报告 {qual_id} 未确认，无法{action}"
        return None