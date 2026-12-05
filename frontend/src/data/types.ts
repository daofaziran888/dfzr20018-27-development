/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  /** 动作需要随动作提交的字段名，空数组表示直接执行。 */
  actionValues?: Record<string, string[]>
  /** 登记弹窗额外采集但不进列表的关联字段。 */
  createFields?: string[]
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

export type HandoverDetail = {
  交接单号: string
  箱数: number
  已拒收箱号: string[]
  已实际收回箱号: string[]
  仍在车箱号: string[]
  待仓库回执箱号: string[]
  已进待验箱号: string[]
  可继续交付箱号: string[]
  须先撤回交仓箱号: string[]
}

export type ShipmentHandover = {
  发运单: string
  拒收箱数: number
  在车箱数: number
  已收回箱数: number
  待仓库回执箱号: string[]
  可继续交付箱号: string[]
  须先撤回交仓箱号: string[]
  处置状态: string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}

export type CrossModuleResult = {
  source: { module: string; id: number; entry: EntryRow | null }
  target_module: string
  link_field: string
  items: EntryRow[]
  count: number
}
