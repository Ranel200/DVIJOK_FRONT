import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { authApi } from '@/api/index.js'
import { CLIENT_SANDBOX } from '@/constants/sandbox.js'
import { configureAuthFlow, setAuthToken } from '@dvijok/shared/api/http.js'

configureAuthFlow({
  refresh: '/client-auth/refresh',
  publicPaths: ['/client-auth/otp/request', '/client-auth/otp/verify', '/client-auth/refresh']
})

export const useAuthStore = defineStore('auth', () => {
  const user = ref(null)
  const token = ref(null)
  let initialized = false

  const isAuthenticated = computed(() => Boolean(token.value))

  function clearSession() {
    token.value = null
    user.value = null
    setAuthToken(null)
  }

  function applySession(session) {
    token.value = session.token
    user.value = session.user
    if (!CLIENT_SANDBOX) setAuthToken(session.token)
  }

  async function init() {
    if (initialized) return
    initialized = true
    try {
      applySession(await authApi.restoreSession())
    } catch {
      clearSession()
    }
  }

  async function login(credentials) {
    applySession(await authApi.verifyOtp(credentials))
    return user.value
  }

  async function restoreSandbox() {
    if (CLIENT_SANDBOX) applySession(await authApi.restoreSession())
  }

  async function logout() {
    try {
      await authApi.logout()
    } finally {
      clearSession()
    }
  }

  async function updateProfile(payload = {}) {
    if (!user.value) return null
    const savedUser = await authApi.updateProfile({
      name: payload.name ?? user.value.name
    })
    user.value = {
      ...user.value,
      ...savedUser,
      email: payload.email ?? user.value.email
    }
    return user.value
  }

  return {
    user,
    token,
    isAuthenticated,
    clearSession,
    init,
    login,
    restoreSandbox,
    logout,
    updateProfile
  }
})
