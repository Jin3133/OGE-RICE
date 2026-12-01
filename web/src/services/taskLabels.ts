export const stages = [
  ['reviving', '返青期'],
  ['tillering', '分蘖期'],
  ['jointing_booting', '拔节孕穗期'],
  ['heading_flowering', '抽穗开花期'],
  ['filling_maturity', '灌浆成熟期'],
] as const

export const operationLabels = { queued: '排队中', running: '运行中', succeeded: '已完成', failed: '失败' }

export function stageLabel(code?: string | null) {
  return stages.find(([value]) => value === code)?.[1] ?? (code || '—')
}

export function dateTime(value?: string | null) {
  return value ? new Intl.DateTimeFormat('zh-CN', { dateStyle: 'short', timeStyle: 'short' }).format(new Date(value)) : '—'
}
