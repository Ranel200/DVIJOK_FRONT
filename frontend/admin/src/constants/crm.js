export const CRM_STATUS = {
  new: {
    label: 'Новая сделка',
    color: 'var(--dvijok-blue-primary)',
    bg: 'var(--dvijok-choice-active)'
  },
  primary: { label: 'Первичная запись', color: '#02517F', bg: '#D1DAF3' },
  diagnostics: { label: 'Диагностика', color: '#CA720C', bg: '#FFD79D' },
  approval: { label: 'Согласование', color: '#9D1FDB', bg: '#EFCDFF' },
  secondary: { label: 'Вторичная запись', color: '#09557E', bg: '#A8E5FF' },
  in_progress: { label: 'В работе', color: '#D45813', bg: '#FFCCAE' },
  waiting: { label: 'Ожидание', color: '#430890', bg: '#D7BCFB' },
  done: { label: 'Готово', color: '#2F8527', bg: '#CEFFA2' }
}

export const CRM_STATUS_LIST = Object.entries(CRM_STATUS).map(([value, { label, color, bg }]) => ({
  value,
  label,
  color,
  bg
}))

export const ORDER_SOURCE_OPTIONS = [
  { value: 'call', label: 'Звонок' },
  { value: 'website', label: 'Сайт' },
  { value: 'avito', label: 'Avito' },
  { value: 'referral', label: 'Рекомендация' },
  { value: 'walk_in', label: 'Визит' },
  { value: 'other', label: 'Другое' }
]

/** Мок маркеров заказа (name + rgb/hex). Позже — с бэка. */
export const ORDER_MARKER_OPTIONS = [
  { id: '1', name: 'Сы мэра', color: 'rgb(67, 252, 30)' },
  { id: '2', name: 'Постояшка', color: 'rgb(138, 65, 255)' },
  { id: '3', name: 'Конфликтный', color: 'rgb(189, 35, 30)' }
]

export function crmStatusOption(value) {
  return (
    CRM_STATUS[value] || {
      label: value,
      color: 'var(--dvijok-link-hover)',
      bg: 'var(--dvijok-muted)'
    }
  )
}

export function formatCrmMoney(value) {
  return Number(value || 0).toLocaleString('ru-RU')
}

export function formatCrmOrderNumber(number) {
  return `№${String(number).padStart(3, '0')}`
}

export function matchesCrmSearch(item, search) {
  const query = (search || '').trim().toLowerCase()
  if (!query) return true
  const numberStr = String(item.number)
  const formatted = formatCrmOrderNumber(item.number).toLowerCase()
  const name = (item.clientName || '').toLowerCase()
  const digits = query.replace(/\D/g, '')
  return (
    numberStr.includes(query) ||
    formatted.includes(query) ||
    name.includes(query) ||
    [item.plate, item.carBrand, item.vin, item.phone].some(value =>
      value?.toLowerCase().includes(query)
    ) ||
    Boolean(digits.length >= 4 && item.phone?.replace(/\D/g, '').includes(digits))
  )
}

export function filterCrmDeals(deals, { search = '', statusFilter = [] } = {}) {
  return (deals || []).filter(deal => {
    const statusOk = !statusFilter.length || statusFilter.includes(deal.status)
    return statusOk && matchesCrmSearch(deal, search)
  })
}
