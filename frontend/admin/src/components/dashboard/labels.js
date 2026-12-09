export const stages = [
  ['contact', 'Обращения', 'chat_bubble_outline'],
  ['booking', 'Запись', 'calendar_today'],
  ['arrived', 'Приехали', 'directions_car'],
  ['working', 'В работе', 'build'],
  ['handed_over', 'Выдано', 'check_circle_outline']
]

export const queues = [
  ['callbacks', 'Без перезвона', 'phone_callback'],
  ['avito', 'Авито без ответа', 'chat_bubble_outline'],
  ['no_action', 'Нет следующего действия', 'event_note'],
  ['delivery', 'Выдача просрочена', 'warning_amber']
]

export const actions = [
  { value: 'callback', label: 'Перезвонить' },
  { value: 'confirm', label: 'Подтвердить визит' },
  { value: 'offer', label: 'Предложить время' },
  { value: 'ready', label: 'Сообщить о готовности' },
  { value: 'followup', label: 'Связаться с клиентом' }
]

export const sourceLabel = {
  disconnected: 'Не подключено',
  pending: 'Ожидает данных',
  partial: 'Период загружен частично',
  forbidden: 'Нет доступа',
  imported: 'Загруженные данные'
}
export const stageName = key => stages.find(([value]) => value === key)?.[1] || ''
export const money = value =>
  new Intl.NumberFormat('ru-RU', {
    style: 'currency',
    currency: 'RUB',
    maximumFractionDigits: Number(value) % 1 ? 2 : 0
  }).format(value)
export const dateTime = (value, timezone) =>
  value
    ? new Intl.DateTimeFormat('ru-RU', {
        day: 'numeric',
        month: 'short',
        hour: '2-digit',
        minute: '2-digit',
        timeZone: timezone
      }).format(new Date(value))
    : ''
export const displayError = error => error?.data?.message || 'Не удалось выполнить действие.'

export function serviceTime(value, timezone) {
  const local = Date.parse(`${value}:00Z`)
  if (!Number.isFinite(local)) return null
  const format = new Intl.DateTimeFormat('en-GB', {
    timeZone: timezone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23'
  })
  let guess = local
  for (let attempt = 0; attempt < 3; attempt++) {
    const parts = Object.fromEntries(
      format.formatToParts(new Date(guess)).map(({ type, value }) => [type, value])
    )
    const expected = `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}`
    if (expected === value) return new Date(guess).toISOString()
    guess += local - Date.parse(`${expected}:00Z`)
  }
  return null
}

export function asServiceInput(value, timezone) {
  if (!value) return ''
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat('en-GB', {
      timeZone: timezone,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      hourCycle: 'h23'
    })
      .formatToParts(new Date(value))
      .map(({ type, value }) => [type, value])
  )
  return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}`
}
