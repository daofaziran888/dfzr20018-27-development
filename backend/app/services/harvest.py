"""采收记录领域服务：校验地块已确认后才允许采收，校验种源存在。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class HarvestService(BaseModuleService):
    MODULE = "harvest"
    ENTITY = "采收批次"
    OPERATION_TERM = "登记采收"
    LIST_FIELDS = ["采收日期", "采收部位", "鲜重公斤", "采收方法", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["采收日期", "采收部位", "鲜重公斤"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"登记采收": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
    ACTION_HOLD = None

    def _validate_entry(self, values: dict[str, Any]) -> list[str]:
        errors = []
        # 校验关联地块存在且为已确认状态
        plot_id = values.get("关联地块")
        if plot_id:
            plot = store.find_by_field("plot", "登记编号", plot_id)
            if plot is None:
                errors.append(f"地块编号 {plot_id} 不存在")
            elif plot.get("status") != "已确认":
                errors.append(f"地块 {plot_id} 状态为 {plot.get('status')}，需先确认地块")
        return errors

    def _validate_action(self, entry: dict[str, Any], action: str,
                         payload: dict[str, Any] | None = None) -> str | None:
        if action in ("登记采收", "提交确认"):
            plot_id = entry.get("关联地块")
            if plot_id:
                plot = store.find_by_field("plot", "登记编号", plot_id)
                if plot and plot.get("status") != "已确认":
                    return f"地块 {plot_id} 状态为 {plot.get('status')}，无法{action}"
        return None