export const CLIENT_SANDBOX = import.meta.env.DVIJOK_CLIENT_SANDBOX === true
export const SANDBOX_PHONE = '+79999999999'
export const SANDBOX_SESSION_KEY = 'dvijok-client-test-session'
export const SANDBOX_PATH = '/client/test/'

const BOOKING_PHONE_KEY = 'dvijok-test-booking-phone'

export function getSandboxBookingContact() {
  let phone = sessionStorage.getItem(BOOKING_PHONE_KEY)
  if (!/^\+7000\d{7}$/.test(phone || '')) {
    const digits = crypto.getRandomValues(new Uint32Array(1))[0] % 10_000_000
    phone = `+7000${String(digits).padStart(7, '0')}`
    sessionStorage.setItem(BOOKING_PHONE_KEY, phone)
  }
  return { name: 'Тестовый клиент', phone }
}
