"""拒收交接单领域服务：按“箱”登记拒收、回仓凭据、实际收回和仍在车上的货。

业务约束：
- 一张拒收交接单（交接单号）下按箱号逐箱登记，同一发运单的箱号不允许重复登记，
  车队断线后重新报卸车也只能回到原拒收单办理，避免待验区凭空多出一份库存。
- 司机领取的待回仓凭据有效期间，原回仓申请未办完；此时新址可以获准，
  但箱必须先用「撤回交仓」撤回凭据，之后才能按新址继续出车。
- 已经卸车进入待验的箱只能由仓库按原拒收单回执，不能凭新地址签领。
- 拒收回执只更新当前箱；同车另一批早先已签领的箱不受影响。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


def _flag(value: Any) -> bool:
    """兼容“是/否”、布尔和 0/1 三种写法。"""
    if isinstance(value, bool):
        return value
    return str(value).strip().casefold() in {"是", "true", "1", "yes", "y"}


def _text(value: Any) -> str:
    return str(value or "").strip()


class RejectionHandoverService(BaseModuleService):
    MODULE = "rejection_handover"
    ENTITY = "拒收交接单"
    OPERATION_TERM = "登记拒收"
    LIST_FIELDS = [
        "交接单号", "关联发运单", "箱号", "拒收原因",
        "拒收回执", "原收货地址", "新收货地址", "改址状态",
        "回仓凭据", "凭据状态", "实际收回", "在车",
        "仓库回执", "待验库存单号", "签领批次",
        "登记编号", "负责人", "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["交接单号", "关联发运单", "箱号"]    # 待回仓 = 司机已拿到待回仓凭据，原回仓申请尚未办完
    STATUS_ORDER = [
        "草稿", "待回仓", "已卸待回执", "待验",
        "可继续交付", "已签领", "已回仓", "已撤回",
    ]
    ACTION_RULES = {
        "提交拒收回执": "待回仓",
        "报卸车": "已卸待回执",
        "仓库回执": "待验",
        "撤回交仓": "可继续交付",
        "确认签领": "已签领",
        "确认回仓": "已回仓",
        "撤回记录": "已撤回",
        # 改址不改箱的状态，只登记地址和核准进度（空串表示不推进主状态）。
        "申请改址": "",
        "核准改址": "",
    }
    NEGATIVE_ACTIONS = ["撤回记录"]
    ACTION_HOLD = None
    EXTRA_FIELDS = ["拒收数量", "箱内数量"]
    # 常见口语写法归一到标准动作，前端和脚本都能用同一条流程。
    ACTION_ALIASES = {
        "登记拒收": "提交拒收回执",
        "拒收回执": "提交拒收回执",
        "登记拒收回执": "提交拒收回执",
        "确认卸车": "报卸车",
        "卸车登记": "报卸车",
        "待验回执": "仓库回执",
        "入库待验": "仓库回执",
        "改址申请": "申请改址",
        "申请新地址": "申请改址",
        "核准新址": "核准改址",
        "撤回回仓": "撤回交仓",
        "撤回回仓凭据": "撤回交仓",
        "按新址签领": "确认签领",
        "签领": "确认签领",
        "确认运回": "确认回仓",
    }
    # 仓库回执要在同一次事务里写入待验区库存，不允许两处各写各的。
    TOUCH_MODULES = ("warehouse",)
    # 拒收登记是现场事实，发运单尚在草稿/待确认也可以先拒收。
    CASCADE_CHECK = False

    def _run_action(self, entry_id: int, action: str,
                    payload: dict[str, Any] | None = None) -> tuple[dict[str, Any] | None, str]:
        action = self.ACTION_ALIASES.get(action.strip(), action.strip())
        return super()._run_action(entry_id, action, payload)

    # ------------------------------------------------------------------
    # 登记
    # ------------------------------------------------------------------
    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        handover_no = _text(values.get("交接单号"))
        shipment_no = _text(values.get("关联发运单"))
        box_no = _text(values.get("箱号"))
        shipment = store.find_by_field("shipment", "登记编号", shipment_no)
        if shipment is None:
            return None, [f"发运单 {shipment_no} 不存在"]

        existing = next(
            (row for row in store.rows(self.MODULE)
             if _text(row.get("关联发运单")) == shipment_no
             and _text(row.get("箱号")) == box_no
             and row.get("status") != "已撤回"),
            None,
        )
        if existing is not None:
            return None, [
                f"箱 {box_no} 已在拒收交接单 {existing.get('交接单号')} 登记，"
                "同一箱不得重复登记或另开待验库存"
            ]

        # 交接单号归属唯一一辆车，不能把同一张拒收单挂到另一张发运单上。
        same_group = next(
            (row for row in store.rows(self.MODULE)
             if _text(row.get("交接单号")) == handover_no
             and row.get("status") != "已撤回"),
            None,
        )
        if same_group is not None and _text(same_group.get("关联发运单")) != shipment_no:
            return None, [
                f"交接单号 {handover_no} 已归属发运单 {same_group.get('关联发运单')}，"
                f"不能再登记到发运单 {shipment_no}"
            ]

        entry, errors = super()._create_entry(values)
        if errors:
            return entry, errors

        # 首箱登记时把发运单的收货地址留作原址，后续改址以此对比。
        if not entry.get("原收货地址"):
            entry["原收货地址"] = shipment.get("收货地址", "")
        if not entry.get("拒收回执"):
            entry["拒收回执"] = "未回执"
        if not entry.get("凭据状态"):
            entry["凭据状态"] = "无"
        if not entry.get("改址状态"):
            entry["改址状态"] = "无"
        entry["实际收回"] = "否"
        entry["在车"] = "是" if _flag(values.get("在车", "是")) else "否"
        entry["仓库回执"] = "未回执"
        entry["待验库存单号"] = ""
        return entry, []

    # ------------------------------------------------------------------
    # 动作
    # ------------------------------------------------------------------
    def _validate_action(self, entry: dict[str, Any], action: str,
                         payload: dict[str, Any] | None = None) -> str | None:
        payload = payload or {}
        if action == "提交拒收回执":
            return self._validate_receipt(entry)
        if action == "报卸车":
            return self._validate_truck_off(entry)
        if action == "仓库回执":
            return self._validate_warehouse_receipt(entry)
        if action == "撤回交仓":
            return self._validate_withdraw(entry)
        if action == "确认签领":
            return self._validate_signoff(entry, payload)
        if action == "确认回仓":
            return self._validate_returned(entry)
        if action == "申请改址":
            if entry.get("status") in ("已签领", "已回仓", "已撤回"):
                return "该箱已签领或已回仓，不能再申请改址"
            if not _text(payload.get("新收货地址")) and not _text(entry.get("新收货地址")):
                return "缺少新收货地址，无法申请改址"
            return None
        if action == "核准改址":
            if entry.get("改址状态") != "申请中":
                return "没有待核准的改址申请，不能核准改址"
            return None
        return None

    def _validate_receipt(self, entry: dict[str, Any]) -> str | None:
        if entry.get("status") in ("已卸待回执", "待验", "已签领", "已回仓"):
            return "已卸车或已收回的箱不能再提交拒收回执"
        if not entry.get("原收货地址"):
            return "缺少原收货地址，无法登记拒收"
        # 同车另一批已签领的箱不受本箱回执影响；这里只校验本箱归属。
        shipment_no = _text(entry.get("关联发运单"))
        if shipment_no and store.find_by_field("shipment", "登记编号", shipment_no) is None:
            return f"发运单 {shipment_no} 不存在，无法提交拒收回执"
        return None

    def _validate_truck_off(self, entry: dict[str, Any]) -> str | None:
        if entry.get("status") == "已卸待回执":
            # 车队在库房断线后重报同一箱卸车：归到原拒收单，不再生成新库存。
            return None
        if entry.get("status") in ("待验", "已签领", "已回仓"):
            return "该箱已经卸车或已收回，不能重复报卸车"
        if entry.get("status") == "已撤回":
            return "交接单已撤回，不能报卸车"
        if not entry.get("交接单号"):
            return "缺少交接单号，无法归属原拒收交接单"
        return None

    def _validate_warehouse_receipt(self, entry: dict[str, Any]) -> str | None:
        if entry.get("status") == "已卸待回执":
            return None
        if entry.get("status") == "待验":
            return "该箱已由仓库回执并进入待验，待验库存不得重复"
        return "只有卸车待回执的箱才能由仓库回执"

    def _validate_withdraw(self, entry: dict[str, Any]) -> str | None:
        if entry.get("status") == "已卸待回执":
            return "已卸车的箱不能撤回交仓，只能等仓库回执进待验"
        if entry.get("status") == "待验":
            return "已进入待验的箱不能撤回交仓，也不能凭新地址签收"
        if entry.get("凭据状态") != "有效":
            return "该箱没有有效的待回仓凭据，无需撤回交仓"
        if not _text(entry.get("新收货地址")):
            return "尚未获准新地址，撤回交仓没有可继续交付的地址"
        if entry.get("改址状态") != "已核准":
            return "新地址尚未核准，不能撤回交仓"
        return None

    def _validate_signoff(self, entry: dict[str, Any], payload: dict[str, Any]) -> str | None:
        if entry.get("status") == "待验":
            return "该箱已进入待验区，不能再凭新地址签收"
        if entry.get("status") == "已卸待回执":
            return "该箱已卸车待仓库回执，不能签收"
        if entry.get("status") == "已回仓":
            return "该箱已回仓，不能按新址签领"
        if entry.get("凭据状态") == "有效":
            return "车队仍持待回仓凭据，须先完成撤回交仓后才能按新址签领"
        if entry.get("改址状态") != "已核准":
            return "新地址尚未核准，不能按新址签领"
        return None

    def _validate_returned(self, entry: dict[str, Any]) -> str | None:
        if not _flag(entry.get("实际收回")):
            return "尚未实际收回该箱，不能确认回仓"
        return None

    def _siblings(self, handover_no: str) -> list[dict[str, Any]]:
        if not handover_no:
            return []
        return [
            row for row in store.rows(self.MODULE)
            if _text(row.get("交接单号")) == handover_no
        ]

    # ------------------------------------------------------------------
    # 回查：某张交接单/某辆车当前实际受影响的箱
    # ------------------------------------------------------------------
    def handover_detail(self, handover_no: str) -> dict[str, Any]:
        boxes = [row for row in self._siblings(handover_no) if row.get("status") != "已撤回"]
        return {
            "交接单号": handover_no,
            "箱数": len(boxes),
            "已拒收箱号": [row.get("箱号") for row in boxes if row.get("拒收回执") == "已回执"],
            "已实际收回箱号": [row.get("箱号") for row in boxes if _flag(row.get("实际收回"))],
            "仍在车箱号": [row.get("箱号") for row in boxes if _flag(row.get("在车"))],
            "待仓库回执箱号": [row.get("箱号") for row in boxes if row.get("status") == "已卸待回执"],
            "已进待验箱号": [row.get("箱号") for row in boxes if row.get("待验库存单号")],
            "可继续交付箱号": [
                row.get("箱号") for row in boxes
                if _flag(row.get("在车")) and row.get("改址状态") == "已核准"
                and row.get("凭据状态") != "有效"
            ],
            "须先撤回交仓箱号": [
                row.get("箱号") for row in boxes
                if _flag(row.get("在车")) and row.get("凭据状态") == "有效"
            ],
        }

    # ------------------------------------------------------------------
    # 动作副作用（都在 BaseModuleService.run_action 的事务内执行）
    # ------------------------------------------------------------------
    def _apply_effects(self, entry: dict[str, Any], action: str,
                       payload: dict[str, Any], target: str) -> str | None:
        today = payload.get("日期") or "2026-12-05"
        if action == "提交拒收回执":
            entry["拒收回执"] = "已回执"
            entry["实际收回"] = "是"
            entry["在车"] = "否"
            entry["凭据状态"] = "有效"
            entry["回仓凭据"] = _text(payload.get("回仓凭据")) or entry.get("回仓凭据") \
                or f"回仓凭据-{_text(entry.get('交接单号'))}-{_text(entry.get('箱号'))}"
            entry["回执日期"] = _text(payload.get("回执日期")) or today
            return f"拒收回执已登记：箱 {entry.get('箱号')} 待回仓，司机持原回仓凭据"
        elif action == "报卸车":
            entry["实际收回"] = "是"
            entry["在车"] = "否"
            entry["卸车日期"] = _text(payload.get("卸车日期")) or today
            return f"箱 {entry.get('箱号')} 已报卸车，待仓库按原拒收单回执"
        elif action == "仓库回执":
            warehouse_no = _text(payload.get("待验库存单号")) \
                or f"待验-{_text(entry.get('交接单号'))}-{_text(entry.get('箱号'))}"
            entry["仓库回执"] = "已回执"
            entry["待验库存单号"] = warehouse_no
            entry["仓库回执日期"] = _text(payload.get("回执日期")) or today
            entry["实际收回"] = "是"
            entry["在车"] = "否"
            entry["凭据状态"] = "已核销"
            self._ensure_inspection_stock(entry, warehouse_no)
            return f"仓库已按拒收交接单回执箱 {entry.get('箱号')}，待验库存 {warehouse_no}"
        elif action == "撤回交仓":
            entry["凭据状态"] = "已撤回"
            entry["在车"] = "是"
            entry["实际收回"] = "否"
            entry["撤回日期"] = _text(payload.get("撤回日期")) or today
            return f"箱 {entry.get('箱号')} 已撤回交仓凭据，可按新址继续出车"
        elif action == "确认签领":
            entry["在车"] = "否"
            entry["签领批次"] = _text(payload.get("签领批次")) or entry.get("签领批次") \
                or f"签领-{_text(entry.get('交接单号'))}-{_text(entry.get('箱号'))}"
            entry["签领日期"] = _text(payload.get("签领日期")) or today
            return f"箱 {entry.get('箱号')} 已按新址签领"
        elif action == "确认回仓":
            entry["实际收回"] = "是"
            entry["在车"] = "否"
            return f"箱 {entry.get('箱号')} 已确认回仓"
        elif action == "申请改址":
            new_address = _text(payload.get("新收货地址")) or _text(entry.get("新收货地址"))
            entry["新收货地址"] = new_address
            entry["改址状态"] = "申请中"
            entry["改址申请日期"] = _text(payload.get("申请日期")) or today
            return f"箱 {entry.get('箱号')} 改址申请已登记，待核准"
        elif action == "核准改址":
            entry["改址状态"] = "已核准"
            entry["改址核准日期"] = _text(payload.get("核准日期")) or today
            return f"箱 {entry.get('箱号')} 新地址已核准；仍持回仓凭据的箱须先撤回交仓"
        return None

    def _ensure_inspection_stock(self, entry: dict[str, Any], warehouse_no: str) -> None:
        """待验区只按原拒收单生成一份库存记录。"""
        rows = store.rows("warehouse")
        if any(_text(row.get("批次编号")) == warehouse_no
               or _text(row.get("待验来源交接单")) == _text(entry.get("交接单号"))
               and _text(row.get("待验箱号")) == _text(entry.get("箱号"))
               for row in rows):
            return
        shipment = store.find_by_field("shipment", "登记编号", _text(entry.get("关联发运单")))
        stock = {
            "id": max((int(row.get("id", 0)) for row in rows), default=0) + 1,
            "批次编号": warehouse_no,
            "入库数量": _text(entry.get("拒收数量")) or _text(entry.get("箱内数量")) or "—",
            "仓储条件": "待验区（不正式入库，待质检或回仓复核）",
            "入库日期": _text(entry.get("仓库回执日期")) or "2026-12-05",
            "登记编号": warehouse_no,
            "负责人": _text(entry.get("负责人")) or "库管-陈大伟",
            "生效版本": "V1.0",
            "备注说明": (
                f"拒收交接单 {entry.get('交接单号')} 箱 {entry.get('箱号')} 卸车待验；"
                f"关联发运 {entry.get('关联发运单')}，不得重复入库"
            ),
            "关联检测报告": "",
            "待验来源交接单": _text(entry.get("交接单号")),
            "待验箱号": _text(entry.get("箱号")),
            "status": "待确认",
            "pending": True,
            "abnormal": True,
        }
        if shipment is not None:
            stock["关联发运单"] = shipment.get("登记编号")
        rows.append(stock)
