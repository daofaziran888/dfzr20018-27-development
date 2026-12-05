"""模块服务基类：共享查询、登记、动作和统计骨架，业务差异留在各模块文件。

动作可以在一次事务里连带更新别的模块（TOUCH_MODULES），
用于拒收交接这类必须同时改发运箱和仓储待验记录的业务。
"""
from __future__ import annotations

from typing import Any

from app.store import store


class BaseModuleService:
    MODULE = ""
    ENTITY = ""
    LIST_FIELDS: list[str] = []
    REQUIRED_FIELDS: list[str] = []
    STATUS_ORDER: list[str] = []
    ACTION_RULES: dict[str, str] = {}
    NEGATIVE_ACTIONS: list[str] = []
    ACTION_HOLD = None
    EXTRA_FIELDS: list[str] = []  # 可登记但不进入列表展示的关联字段
    TOUCH_MODULES: tuple[str, ...] = ()  # 动作会一并写入的其他模块
    CASCADE_CHECK = True  # 拒收交接登记的是现场事实，不因上游单据未确认而拒收
    CROSS_REF_FIELDS: list[str] = []  # Fields whose values should be validated as cross-refs

    def list_entries(
        self,
        *,
        filters: dict[str, str] | None = None,
        keyword: str | None = None,
        status: str | None = None,
        page: int = 1,
        size: int = 20,
    ) -> tuple[list[dict[str, Any]], int]:
        rows = list(store.rows(self.MODULE))
        for field, expected in (filters or {}).items():
            if field in self.LIST_FIELDS:
                rows = [
                    row for row in rows
                    if expected.casefold() in str(row.get(field, "")).casefold()
                ]
        if keyword and self.LIST_FIELDS:
            field = self.LIST_FIELDS[0]
            rows = [row for row in rows if keyword.casefold() in str(row.get(field, "")).casefold()]
        if status:
            rows = [row for row in rows if row.get("status") == status]
        total = len(rows)
        start = (page - 1) * size
        return rows[start:start + size], total

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        return store.find(self.MODULE, entry_id)

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        with store.edit(self.MODULE):
            return self._create_entry(values)

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing

        # Cross-module reference validation (existence check)
        ref_errors = store.validate_cross_ref(self.MODULE, values)
        if ref_errors:
            return None, [f"跨模块引用校验失败: {'; '.join(ref_errors)}"]

        # Domain-specific business validation (hook for subclasses)
        biz_errors = self._validate_entry(values)
        if biz_errors:
            return None, biz_errors

        # Cascade integrity check (upstream status validation)
        if self.CASCADE_CHECK:
            from app.chain import validate_cascade
            cascade_errors = validate_cascade(self.MODULE, values)
            if cascade_errors:
                return None, [f"上游依赖校验失败: {'; '.join(cascade_errors)}"]

        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        # Save cross-reference and extra fields that are not in LIST_FIELDS
        for field in [*store.get_cross_ref_targets(self.MODULE), *self.EXTRA_FIELDS]:
            if field not in entry and field in values:
                entry[field] = values[field]
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []

    def _validate_entry(self, values: dict[str, Any]) -> list[str]:
        """Hook for domain-specific business validation. Override in subclasses."""
        return []

    def run_action(self, entry_id: int, action: str,
                   payload: dict[str, Any] | None = None) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE, *self.TOUCH_MODULES):
            return self._run_action(entry_id, action, payload or {})

    def _run_action(self, entry_id: int, action: str,
                    payload: dict[str, Any] | None = None) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        # Business validation for action transitions
        action_error = self._validate_action(entry, action, payload or {})
        if action_error:
            return None, action_error

        hold = self.ACTION_HOLD
        if hold and action == hold['action']:
            field = hold['match_field']
            if not entry.get(field):
                return None, f"缺少{field}，无法核验"
            if any(row.get(field) == entry[field] and row['status'] == hold['source_status']
                   for row in store.rows(hold['source'])):
                return None, hold['message']
        # 空字符串表示只登记字段、不推进状态（如改址申请/核准）。
        if target:
            entry["status"] = target
            entry["pending"] = target not in ("已确认", self.STATUS_ORDER[-1])
            entry["abnormal"] = action in self.NEGATIVE_ACTIONS
        custom = self._apply_effects(entry, action, payload or {}, target)
        return entry, custom or f"{self.ENTITY}已{action}"

    def _apply_effects(self, entry: dict[str, Any], action: str,
                       payload: dict[str, Any], target: str) -> str | None:
        """Hook for writing extra fields or other modules inside the same transaction."""
        return None

    def _validate_action(self, entry: dict[str, Any], action: str,
                         payload: dict[str, Any] | None = None) -> str | None:
        """Hook for validating action transitions. Override in subclasses."""
        return None

    def domain_snapshot(self) -> dict[str, Any]:
        """返回本模块的状态统计与业务对象，供其他模块读取。"""
        rows = store.rows(self.MODULE)
        by_status = {
            status: sum(1 for row in rows if row.get("status") == status)
            for status in self.STATUS_ORDER
        }
        return {
            "module": self.MODULE,
            "entity": self.ENTITY,
            "artifact": f"{self.ENTITY}状态记录",
            "count": len(rows),
            "by_status": by_status,
            "abnormal": sum(1 for row in rows if row.get("abnormal")),
        }
