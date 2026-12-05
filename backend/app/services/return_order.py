"""退货处理领域服务：校验发运单和订单存在，退货影响订单和发运状态。

退货经办人凭拒收交接单复核实际运回和仍在车上的货，退货单可以关联交接单。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class ReturnOrderService(BaseModuleService):
    MODULE = "return_order"
    ENTITY = "退货单"
    OPERATION_TERM = "发起退货"
    LIST_FIELDS = ["退货原因", "退货数量", "申请日期", "处理结果", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["退货原因", "退货数量", "申请日期"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"发起退货": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
    ACTION_HOLD = None
    EXTRA_FIELDS = ["关联拒收交接单", "实际运回箱数", "仍在车箱数", "复核意见"]

    def _validate_entry(self, values: dict[str, Any]) -> list[str]:
        errors = []
        shipment_id = values.get("关联发运单")
        if shipment_id:
            ship = store.find_by_field("shipment", "登记编号", shipment_id)
            if ship is None:
                errors.append(f"发运单 {shipment_id} 不存在")
        purchase_id = values.get("关联订单")
        if purchase_id:
            po = store.find_by_field("purchase", "登记编号", purchase_id)
            if po is None:
                errors.append(f"采购订单 {purchase_id} 不存在")
        handover_no = values.get("关联拒收交接单")
        if handover_no:
            boxes = [
                row for row in store.rows("rejection_handover")
                if str(row.get("交接单号", "")) == str(handover_no)
            ]
            if not boxes:
                errors.append(f"拒收交接单 {handover_no} 不存在")
            elif shipment_id and any(
                    str(row.get("关联发运单", "")) != str(shipment_id) for row in boxes):
                errors.append(f"拒收交接单 {handover_no} 与本退货单关联的发运单不一致")
        return errors

    def _validate_action(self, entry: dict[str, Any], action: str,
                         payload: dict[str, Any] | None = None) -> str | None:
        if action == "发起退货":
            shipment_id = entry.get("关联发运单")
            if shipment_id:
                ship = store.find_by_field("shipment", "登记编号", shipment_id)
                if ship is None:
                    return f"发运单 {shipment_id} 不存在，无法{action}"
            purchase_id = entry.get("关联订单")
            if purchase_id:
                po = store.find_by_field("purchase", "登记编号", purchase_id)
                if po is None:
                    return f"采购订单 {purchase_id} 不存在，无法{action}"
            handover_no = str(entry.get("关联拒收交接单") or "").strip()
            if handover_no:
                boxes = [row for row in store.rows("rejection_handover")
                         if str(row.get("交接单号", "")) == handover_no]
                if not boxes:
                    return f"拒收交接单 {handover_no} 不存在，无法复核运回货物"
                returned = sum(1 for row in boxes if _yes(row.get("实际收回")))
                on_truck = sum(1 for row in boxes if _yes(row.get("在车")))
                signed = sum(1 for row in boxes if row.get("status") == "已签领")
                entry["实际运回箱数"] = returned
                entry["仍在车箱数"] = on_truck
                entry["复核意见"] = (
                    f"拒收交接单 {handover_no} 共 {len(boxes)} 箱："
                    f"实际运回 {returned} 箱，仍在车 {on_truck} 箱，已签领 {signed} 箱"
                )
        return None


def _yes(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().casefold() in {"是", "true", "1", "yes", "y"}
