export const STAFF_COLORS = [
  { value: '#FF6F53', label: 'Персик' },
  { value: '#A70007', label: 'Помидор' },
  { value: '#F03272', label: 'Фламинго' },
  { value: '#F3B0E3', label: 'Сирень' },
  { value: '#FFAD01', label: 'Желток' },
  { value: '#FFFC3B', label: 'Лимон' },
  { value: '#0E4943', label: 'Лес' },
  { value: '#9AB3EB', label: 'Дымка' },
  { value: '#E2D29C', label: 'Крем' },
  { value: '#A0E0C8', label: 'Мята' },
  { value: '#7679EC', label: 'Черника' },
  { value: '#0ABCCA', label: 'Бирюза' }
]

export const STAFF_ROLE_OPTIONS = [
  { value: 'senior_admin', label: 'Старший администратор' },
  { value: 'junior_admin', label: 'Младший администратор' },
  { value: 'senior_master', label: 'Старший мастер' },
  { value: 'junior_master', label: 'Младший мастер' }
]

export const STAFF_ROLE_LABELS = Object.fromEntries(
  STAFF_ROLE_OPTIONS.map(item => [item.value, item.label])
)

export const STAFF_ACCESS_OPTIONS = [
  { key: 'schedule', label: 'Расписание' },
  { key: 'dashboard', label: 'Дашборд' },
  { key: 'crm', label: 'CRM' },
  { key: 'avito', label: 'Авито' },
  { key: 'call-center', label: 'Колл-центр' },
  { key: 'services', label: 'Услуги' },
  { key: 'tasks', label: 'Задачник' },
  { key: 'qr', label: 'QR-код' },
  { key: 'settings', label: 'Настройки' }
]

/** Ключи доступа = имена роутов страниц админки. */
export const STAFF_ACCESS_KEYS = STAFF_ACCESS_OPTIONS.map(item => item.key)

export const ADMIN_STAFF_ROLE_KEYS = ['senior_admin', 'junior_admin']

export function isAdministratorRole(roleKey) {
  return ADMIN_STAFF_ROLE_KEYS.includes(mapLegacyRole(roleKey))
}

/** Права, которые владелец может выдать выбранной должности сотрудника. */
export function editableStaffAccessOptions(roleKey) {
  const normalizedRoleKey = mapLegacyRole(roleKey)
  const isAdministrator = isAdministratorRole(normalizedRoleKey)
  return STAFF_ACCESS_OPTIONS.filter(item => {
    if (item.key === 'settings') return false
    if (['dashboard', 'avito', 'call-center'].includes(item.key)) return isAdministrator
    if (item.key === 'qr') {
      return (
        isAdministrator ||
        normalizedRoleKey === 'senior_master' ||
        normalizedRoleKey === 'junior_master'
      )
    }
    return true
  })
}

export function emptyStaffAccess() {
  return Object.fromEntries(STAFF_ACCESS_KEYS.map(key => [key, false]))
}

export function fullStaffAccess() {
  return Object.fromEntries(STAFF_ACCESS_KEYS.map(key => [key, true]))
}

export function normalizeStaffAccess(access) {
  return {
    ...emptyStaffAccess(),
    ...(access && typeof access === 'object' ? access : {})
  }
}

export function sanitizeStaffAccess(roleKey, access) {
  const normalizedRoleKey = mapLegacyRole(roleKey)
  const normalized = normalizeStaffAccess(access)
  const allowed = new Set(editableStaffAccessOptions(normalizedRoleKey).map(item => item.key))
  const result = Object.fromEntries(
    STAFF_ACCESS_KEYS.map(key => [key, allowed.has(key) && Boolean(normalized[key])])
  )
  return result
}

/** Первая доступная страница или null, если доступов нет. */
export function firstAccessiblePage(access, { isOwner = false } = {}) {
  if (isOwner) return STAFF_ACCESS_KEYS[0]
  return STAFF_ACCESS_KEYS.find(key => Boolean(access?.[key])) || null
}

export function mapLegacyRole(role) {
  const value = String(role || '')
  if (STAFF_ROLE_LABELS[value]) return value
  if (value === 'Администратор' || value === 'Владелец') return 'senior_admin'
  if (value === 'Менеджер') return 'junior_admin'
  if (value === 'Мастер') return 'senior_master'
  return 'senior_master'
}

export function formatStaffRate(value) {
  const digits = String(value ?? '').replace(/\D/g, '')
  if (!digits) return ''
  return `${Number(digits).toLocaleString('ru-RU')} ₽`
}

export function parseStaffRate(value) {
  return String(value ?? '').replace(/\D/g, '')
}
