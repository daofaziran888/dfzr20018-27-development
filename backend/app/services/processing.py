"""产地加工领域服务：校验采收批次已确认后才允许加工登记。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class ProcessingService(BaseModuleService):
    MODULE = "processing"
    ENTITY = "加工记录"
    OPERATION_TERM = "登记加工"
    LIST_FIELDS = ["加工方法", "加工日期", "成品名称", "出品率", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["加工方法", "加工日期", "成品名称"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"登记加工": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
    ACTION_HOLD = None

    def _validate_entry(self, values: dict[str, Any]) -> list[str]:
        errors = []
        harvest_id = values.get("关联采收批次")
        if harvest_id:
            harvest = store.find_by_field("harvest", "登记编号", harvest_id)
            if harvest is None:
                errors.append(f"采收批次 {harvest_id} 不存在")
            elif harvest.get("status") != "已确认":
                errors.append(f"采收批次 {harvest_id} 状态为 {harvest.get('status')}，需先确认采收")
        return errors

    def _validate_action(self, entry: dict[str, Any], action: str,
                         payload: dict[str, Any] | None = None) -> str | None:
        if action in ("登记加工", "提交确认"):
            harvest_id = entry.get("关联采收批次")
            if harvest_id:
                harvest = store.find_by_field("harvest", "登记编号", harvest_id)
                if harvest and harvest.get("status") != "已确认":
                    return f"采收批次 {harvest_id} 未确认，无法{action}"
        return None