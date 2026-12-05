"""统一资源接口：查询、导出、登记和动作按模块 key 分派到领域服务。

支持跨模块关联查询 /api/cross/{source}/{source_id}/{target}。
"""
from __future__ import annotations

import csv
import io
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from app.schemas import ActionPayload, ActionResult, EntryPayload, PageResult
from app.services import service_for
from app.store import store
from app.chain import trace_full_chain, check_all_chains

router = APIRouter(prefix="/api", tags=["业务资源"])


def require_service(module: str):
    service = service_for(module)
    if service is None:
        raise HTTPException(status_code=404, detail=f"未知业务模块：{module}")
    return service


@router.get("/{module}", response_model=PageResult[dict])
def list_entries(
    module: str,
    request: Request,
    keyword: str | None = Query(default=None),
    status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=200),
) -> PageResult[dict]:
    service = require_service(module)
    filters = {
        key: value.strip()
        for key, value in request.query_params.items()
        if key in service.LIST_FIELDS and value.strip()
    }
    items, total = service.list_entries(
        filters=filters, keyword=keyword, status=status, page=page, size=size)
    return PageResult(items=items, total=total, page=page, size=size)


@router.get("/{module}/export")
def export_entries(
    module: str,
    request: Request,
    keyword: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> StreamingResponse:
    service = require_service(module)
    filters = {
        key: value.strip()
        for key, value in request.query_params.items()
        if key in service.LIST_FIELDS and value.strip()
    }
    items, _ = service.list_entries(
        filters=filters, keyword=keyword, status=status, page=1, size=1_000_000)
    output = io.StringIO()
    output.write("\ufeff")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["id", *service.LIST_FIELDS, "status"])
    for item in items:
        values = [item.get("id"), *(item.get(field, "") for field in service.LIST_FIELDS),
                  item.get("status", "")]
        writer.writerow([
            "'" + str(value) if str(value or "").startswith(("=", "+", "-", "@")) else value
            for value in values
        ])
    return StreamingResponse(
        iter([output.getvalue()]), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{module}.csv"'},
    )


@router.get("/rejection_handover/handover/{handover_no}")
def handover_detail(handover_no: str) -> dict[str, Any]:
    """按交接单号回查：哪些箱已拒收/已实际收回/仍在车上/待仓库回执。"""
    service = require_service("rejection_handover")
    detail = service.handover_detail(handover_no)
    if not detail["箱数"]:
        raise HTTPException(status_code=404, detail=f"拒收交接单 {handover_no} 不存在")
    return detail


@router.get("/shipment/{entry_id}/handover")
def shipment_handover(entry_id: int) -> dict[str, Any]:
    """按发运单回查本车拒收处置：可继续出车或须先撤回交仓的箱。"""
    shipment = store.find("shipment", entry_id)
    if shipment is None:
        raise HTTPException(status_code=404, detail=f"发运单 {entry_id} 不存在或已归档")
    service = require_service("shipment")
    return service.handover_summary(str(shipment.get("登记编号") or entry_id))


@router.get("/refs/{module}")
def module_references(module: str) -> dict[str, Any]:
    """查看指定模块的跨模块引用关系。

    返回：该模块引用了哪些模块，以及哪些模块引用了该模块。
    """
    service = require_service(module)
    refs_out = store.get_cross_ref_targets(module)
    refs_in = store.get_referencing_modules(module)
    return {
        "module": module,
        "entity": service.ENTITY,
        "references_out": {field: target for field, target in refs_out.items()},
        "referenced_by": [{"module": m, "via_field": f} for m, f in refs_in],
    }


@router.get("/trace/{module}/{entry_id}")
def trace_entry_chain(module: str, entry_id: int) -> dict[str, Any]:
    """全程链路追踪：从任意模块的记录出发，向上追溯所有上游依赖，向下查找所有下游引用。

    例如: GET /api/trace/harvest/1 可看到采收批次1的完整上下游链路。
    """
    require_service(module)
    result = trace_full_chain(module, entry_id)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


@router.get("/chains/check")
def check_chains() -> dict[str, Any]:
    """全链路完整性校验：检查所有三条业务链路的跨模块引用是否都有效。

    返回每个品种的链路状态、缺失项和汇总信息。
    """
    return check_all_chains()


@router.get("/{module}/{entry_id}", response_model=dict)
def get_entry(module: str, entry_id: int) -> dict[str, Any]:
    service = require_service(module)
    entry = service.get_entry(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"{service.ENTITY} {entry_id} 不存在或已归档")
    return entry


@router.post("/{module}", response_model=ActionResult)
def create_entry(module: str, payload: EntryPayload) -> ActionResult:
    service = require_service(module)
    entry, errors = service.create_entry(payload.values)
    if errors:
        # 必填项缺失是字段名，其余是跨模块/业务校验的具体原因，分别提示。
        if all(error in service.REQUIRED_FIELDS for error in errors):
            message = f"缺少必填字段：{'、'.join(errors)}"
        else:
            message = "；".join(errors)
        return ActionResult(ok=False, message=message)
    return ActionResult(ok=True, message=f"{service.ENTITY}已登记", entry=entry)


@router.post("/{module}/{entry_id}/actions", response_model=ActionResult)
def run_action(module: str, entry_id: int, payload: ActionPayload) -> ActionResult:
    service = require_service(module)
    entry, message = service.run_action(
        entry_id, payload.action.strip(), dict(payload.values))
    return ActionResult(ok=entry is not None, message=message, entry=entry)
