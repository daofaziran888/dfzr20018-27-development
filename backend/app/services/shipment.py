"""出库发运领域服务：校验订单和仓储批次已确认后才允许发运。

发运单可登记收货地址；无法交付的个别箱通过「拒收交接单」逐箱登记，
发运单本身也保留改址申请与核准，供车队查仍可继续交付或须先撤回交仓。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


def _yes(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().casefold() in {"是", "true", "1", "yes", "y"}


def _handover_status(boxes: list[dict[str, Any]]) -> str:
    """同车各箱的处置汇总，供发运单回查改址是否仍可继续出车。"""
    if not boxes:
        return "无拒收"
    pending = [row for row in boxes if row.get("status") == "已卸待回执"]
    if pending:
        return "有箱已卸待回执"
    on_truck = [row for row in boxes if _yes(row.get("在车"))]
    if not on_truck:
        return "无箱在车"
    if any(row.get("凭据状态") == "有效" for row in on_truck):
        return "须先撤回交仓"
    return "可继续交付"


class ShipmentService(BaseModuleService):
    MODULE = "shipment"
    ENTITY = "发运单"
    OPERATION_TERM = "登记发运"
    LIST_FIELDS = ["发运批次", "承运单位", "发运日期", "收货地址", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["发运批次", "承运单位", "发运日期"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {
        "登记发运": "已确认",
        "提交确认": "待确认",
        "撤回记录": "已撤回",
        # 改址只登记地址，不改变发运主状态（空串表示不推进状态）。
        "登记改址": "",
    }
    NEGATIVE_ACTIONS = ["撤回记录"]
    ACTION_HOLD = None
    EXTRA_FIELDS = ["改址地址", "改址状态", "改址申请日期", "改址核准日期"]

    def _validate_entry(self, values: dict[str, Any]) -> list[str]:
        errors = []
        purchase_id = values.get("关联订单")
        if purchase_id:
            po = store.find_by_field("purchase", "登记编号", purchase_id)
            if po is None:
                errors.append(f"采购订单 {purchase_id} 不存在")
            elif po.get("status") != "已确认":
                errors.append(f"采购订单 {purchase_id} 状态为 {po.get('status')}，需先确认订单")
        warehouse_id = values.get("关联仓储批次")
        if warehouse_id:
            wh = store.find_by_field("warehouse", "登记编号", warehouse_id)
            if wh is None:
                errors.append(f"仓储批次 {warehouse_id} 不存在")
            elif wh.get("status") != "已确认":
                errors.append(f"仓储批次 {warehouse_id} 状态为 {wh.get('status')}，需先确认入库")
        new_address = str(values.get("改址地址") or "").strip()
        if new_address and not str(values.get("收货地址") or "").strip():
            errors.append("缺少原收货地址，无法登记改址")
        return errors

    def _validate_action(self, entry: dict[str, Any], action: str,
                         payload: dict[str, Any] | None = None) -> str | None:
        if action in ("登记发运", "提交确认"):
            purchase_id = entry.get("关联订单")
            if purchase_id:
                po = store.find_by_field("purchase", "登记编号", purchase_id)
                if po and po.get("status") != "已确认":
                    return f"采购订单 {purchase_id} 未确认，无法{action}"
        if action == "登记改址":
            if not str((payload or {}).get("改址地址") or payload.get("收货地址") or "").strip() \
                    and not str(entry.get("改址地址") or "").strip():
                return "缺少改址地址，无法登记改址"
            if not entry.get("收货地址"):
                return "缺少原收货地址，无法登记改址"
        return None

    def _apply_effects(self, entry: dict[str, Any], action: str,
                       payload: dict[str, Any], target: str) -> str | None:
        if action != "登记改址":
            return None
        entry["改址地址"] = str(payload.get("改址地址") or payload.get("收货地址") or "").strip()
        entry["改址状态"] = "申请中"
        entry["改址申请日期"] = payload.get("申请日期") or "2026-12-05"
        summary = self.handover_summary(str(entry.get("登记编号") or ""))
        return (
            f"发运单已登记改址申请，新址 {entry['改址地址']}；"
            f"同车拒收箱：{summary['处置状态']}"
        )

    def handover_summary(self, shipment_no: str) -> dict[str, Any]:
        """回查本车拒收交接情况：哪些箱在车、哪些已卸待回执。"""
        all_boxes = [
            row for row in store.rows("rejection_handover")
            if str(row.get("关联发运单") or "") == shipment_no
            and row.get("status") != "已撤回"
        ]
        boxes = [row for row in all_boxes if row.get("拒收回执") == "已回执"]
        signed = [
            row for row in all_boxes
            if row.get("status") == "已签领" and row.get("拒收回执") != "已回执"
        ]
        on_truck = [row for row in boxes if _yes(row.get("在车"))]
        returned = [row for row in boxes if _yes(row.get("实际收回"))]
        pending_receipt = [
            row for row in boxes
            if row.get("status") == "已卸待回执"
        ]
        return {
            "发运单": shipment_no,
            "拒收箱数": len(boxes),
            "在车箱数": len(on_truck),
            "已收回箱数": len(returned),
            "待仓库回执箱号": [row.get("箱号") for row in pending_receipt],
            "可继续交付箱号": [
                row.get("箱号") for row in on_truck
                if row.get("凭据状态") != "有效" and row.get("改址状态") == "已核准"
            ],
            "须先撤回交仓箱号": [
                row.get("箱号") for row in on_truck
                if row.get("凭据状态") == "有效"
            ],
            "早先已签领箱号": [row.get("箱号") for row in signed],
            "处置状态": _handover_status(boxes),
        }
