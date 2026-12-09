<template>
  <q-page class="auth-page">
    <AppBlock :title="formTitle" :subtitle="formSubtitle">
      <form class="auth-form" @submit.prevent="onPrimaryAction">
        <template v-if="step === 'name'">
          <BaseField
            v-model="form.name"
            label="Введите ваши фамилию и имя"
            placeholder="Иванов Иван"
            block
          />

          <BaseButton color="blue1" size="sm" block type="submit" :disable="!canProceedName">
            Далее
          </BaseButton>
        </template>

        <template v-else-if="step === 'phone'">
          <BaseField
            v-model="form.phone"
            type="tel"
            placeholder="+7 999 999 99 99"
            mask="+7 ### ### ## ##"
            block
            :error="Boolean(phoneError)"
            :error-message="phoneError"
            @paste.capture="onPastePhone"
          />

          <div v-if="!isLogin" class="auth-form__consents">
            <BaseCheckbox v-model="form.acceptTerms">
              Я принимаю
              <a
                class="auth-form__link"
                href="/docs/user-agreement.html"
                target="_blank"
                rel="noopener noreferrer"
                @click.stop
                >Пользовательское соглашение</a
              >
              и ознакомился с
              <a
                class="auth-form__link"
                href="/docs/privacy-policy.html"
                target="_blank"
                rel="noopener noreferrer"
                @click.stop
                >Политикой обработки персональных данных</a
              >
            </BaseCheckbox>

            <BaseCheckbox v-model="form.consentPersonal">
              Я даю согласие на
              <a
                class="auth-form__link"
                href="/docs/consent-personal-data.html"
                target="_blank"
                rel="noopener noreferrer"
                @click.stop
                >обработку персональных данных</a
              >
            </BaseCheckbox>

            <BaseCheckbox v-model="form.consentTransfer">
              Я даю согласие на
              <a
                class="auth-form__link"
                href="/docs/consent-transfer-autoservice.html"
                target="_blank"
                rel="noopener noreferrer"
                @click.stop
                >передачу моих данных выбранному автосервису</a
              >
            </BaseCheckbox>

            <BaseCheckbox v-model="form.consentMarketing">
              Хочу получать информацию об
              <a
                class="auth-form__link"
                href="/docs/consent-marketing.html"
                target="_blank"
                rel="noopener noreferrer"
                @click.stop
                >акциях, скидках и специальных предложениях</a
              >
              ДВИЖОК
            </BaseCheckbox>
          </div>

          <BaseButton
            color="blue1"
            size="sm"
            block
            type="submit"
            :loading="loading"
            :disable="!canProceedPhone"
          >
            Далее
          </BaseButton>
        </template>

        <template v-else>
          <CodeInputs v-model="form.code" />

          <button type="button" class="auth-form__alt-phone" @click="onChangePhone">
            {{ changePhoneLabel }}
          </button>

          <BaseButton
            color="green"
            size="sm"
            block
            type="submit"
            :loading="loading"
            :disable="form.code.length < 4"
          >
            {{ submitLabel }}
          </BaseButton>
        </template>
      </form>
    </AppBlock>

    <AppBlock v-if="!CLIENT_SANDBOX" variant="dark" :title="toggleTitle">
      <BaseButton color="blue2" size="sm" block @click="goToggle">
        {{ toggleLabel }}
      </BaseButton>
    </AppBlock>

    <AppBlock fixed-height class="auth-page__promo">
      <div class="auth-promo">
        <img class="auth-promo__img" src="/client/icons/auth/img.svg" alt="" />
        <p class="auth-promo__text">Здесь могла бы быть ваша реклама</p>
      </div>
    </AppBlock>

    <div class="auth-page__status-tests">
      <BaseButton color="blue1" text @click="overlay.toggle('loading')">Загрузка</BaseButton>
      <BaseButton color="blue1" text @click="overlay.toggle('error')">Ошибка</BaseButton>
    </div>
  </q-page>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { authApi } from '@/api/index.js'
import AppBlock from '@/components/ui/AppBlock.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseCheckbox from '@/components/ui/BaseCheckbox.vue'
import BaseField from '@/components/ui/BaseField.vue'
import CodeInputs from '@/components/ui/CodeInputs.vue'
import { CLIENT_SANDBOX, SANDBOX_PATH, SANDBOX_PHONE, SANDBOX_SESSION_KEY } from '@/constants/sandbox.js'
import { useAuthStore } from '@/stores/auth.js'
import { useStatusOverlayStore } from '@/stores/statusOverlay.js'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()
const REFERRAL_STORAGE_KEY = 'dvijok_client_referral'
const GUEST_PHONE_STORAGE_KEY = 'dvijok_guest_phone'
const devAutoVerifyPhone = import.meta.env.DEV
  ? import.meta.env.VITE_DEV_AUTO_VERIFY_PHONE?.replace(/\D/g, '')
  : undefined
const overlay = useStatusOverlayStore()

const form = reactive({
  name: '',
  phone: '',
  code: '',
  acceptTerms: false,
  consentPersonal: false,
  consentTransfer: false,
  consentMarketing: false
})
const loading = ref(false)
const phoneError = ref('')
const step = ref('phone')

const isLogin = computed(() => route.name === 'login')
const submitLabel = computed(() => (isLogin.value ? 'Войти' : 'Зарегистрироваться'))
const changePhoneLabel = computed(() =>
  isLogin.value ? 'Войти с другим номером' : 'Зарегистрироваться с другим номером'
)
const toggleTitle = computed(() => (isLogin.value ? 'Еще нет аккаунта?' : 'Уже есть аккаунт?'))
const toggleLabel = computed(() => (isLogin.value ? 'Зарегистрироваться' : 'Войти'))

const formTitle = computed(() => {
  if (step.value === 'code') return 'Введите последние 4 цифры номера'
  if (CLIENT_SANDBOX) return 'Вход в тестовый кабинет'
  if (isLogin.value) return 'Войдите в аккаунт через номер телефона'
  return 'Регистрация'
})

const formSubtitle = computed(() => {
  if (step.value === 'code') {
    return 'Вам поступит звонок. Не отвечайте.\nВведите последние 4 цифры номера звонящего.'
  }
  return 'Получите доступ к личному кабинету сервиса'
})

function normalizePhone(value) {
  const phone = String(value || '').trim()
  if (!/^\+?[\d\s()-]+$/.test(phone)) return ''

  const digits = phone.replace(/\D/g, '')
  if (digits.length === 10 && !phone.startsWith('+')) return `+7${digits}`
  if (/^[78]\d{10}$/.test(digits)) return `+7${digits.slice(1)}`
  return ''
}

const normalizedPhone = computed(() => normalizePhone(form.phone))

function onPastePhone(event) {
  const phone = normalizePhone(event.clipboardData?.getData('text'))
  if (!phone) return

  event.preventDefault()
  form.phone = phone.replace(/^(\+7)(\d{3})(\d{3})(\d{2})(\d{2})$/, '$1 $2 $3 $4 $5')
}

const canProceedName = computed(() => form.name.trim().length > 0)
const canProceedPhone = computed(() => {
  if (!normalizedPhone.value) return false
  if (isLogin.value) return true
  return form.acceptTerms && form.consentPersonal && form.consentTransfer && form.consentMarketing
})

function resetForm() {
  form.name = ''
  form.phone = isLogin.value ? sessionStorage.getItem(GUEST_PHONE_STORAGE_KEY) || '' : ''
  form.code = ''
  form.acceptTerms = false
  form.consentPersonal = false
  form.consentTransfer = false
  form.consentMarketing = false
  phoneError.value = ''
  step.value = isLogin.value ? 'phone' : 'name'
}

watch(isLogin, resetForm, { immediate: true })

watch(
  () => form.phone,
  () => {
    phoneError.value = ''
  }
)

watch(
  () => route.params.referralCode,
  value => {
    if (typeof value === 'string' && value) {
      sessionStorage.setItem(REFERRAL_STORAGE_KEY, value)
    }
  },
  { immediate: true }
)

function goToggle() {
  router.push({ name: isLogin.value ? 'register' : 'login' })
}

function onChangePhone() {
  form.code = ''
  step.value = 'phone'
}

async function onPrimaryAction() {
  if (step.value === 'name') {
    if (!canProceedName.value) return
    step.value = 'phone'
    return
  }

  if (step.value === 'phone') {
    if (!canProceedPhone.value || loading.value) return
    const phone = normalizedPhone.value
    const purpose = isLogin.value ? 'login' : 'registration'
    loading.value = true
    phoneError.value = ''
    try {
      if (purpose === 'login' && phone === SANDBOX_PHONE && (import.meta.env.PROD || CLIENT_SANDBOX)) {
        sessionStorage.setItem(SANDBOX_SESSION_KEY, '1')
        if (CLIENT_SANDBOX) {
          await authStore.restoreSandbox()
          await router.push({ name: 'home' })
        } else {
          window.location.assign(SANDBOX_PATH)
        }
        return
      }
      if (CLIENT_SANDBOX) {
        phoneError.value = 'Введите тестовый номер +7 999 999 99 99'
        return
      }
      const { debug_code: debugCode } = await authApi.requestCode({
        phone,
        purpose,
        acceptTerms: form.acceptTerms,
        consentPersonal: form.consentPersonal,
        consentTransfer: form.consentTransfer,
        consentMarketing: form.consentMarketing
      })
      if (normalizedPhone.value !== phone || isLogin.value !== (purpose === 'login')) return
      if (devAutoVerifyPhone === phone.replace(/\D/g, '') && /^\d{4}$/.test(debugCode ?? '')) {
        await finishSignIn(phone, debugCode)
        return
      }
      form.code = ''
      step.value = 'code'
    } catch (error) {
      phoneError.value =
        error?.data?.message ||
        (typeof error?.data?.detail === 'string' ? error.data.detail : '') ||
        'Не удалось продолжить. Попробуйте ещё раз.'
    } finally {
      loading.value = false
    }
    return
  }

  onSubmit()
}

async function onSubmit() {
  if (form.code.length < 4 || loading.value) return
  loading.value = true
  try {
    await finishSignIn(normalizedPhone.value, form.code)
  } finally {
    loading.value = false
  }
}

async function finishSignIn(phone, code) {
  const referralCode = sessionStorage.getItem(REFERRAL_STORAGE_KEY)
  await authStore.login({
    phone,
    code,
    name: form.name,
    ...(referralCode ? { referral_code: referralCode } : {})
  })
  sessionStorage.removeItem(REFERRAL_STORAGE_KEY)
  sessionStorage.removeItem(GUEST_PHONE_STORAGE_KEY)
  await router.push({ name: 'home' })
}
</script>

<style scoped lang="scss">
.auth-page {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-height: 100%;
  padding: 25px 15px;
}

.auth-form {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.auth-form__consents {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.auth-form__link {
  color: var(--dvijok-link);
  text-decoration: underline;
}

.auth-form__alt-phone {
  align-self: flex-start;
  margin: 0;
  padding: 0;
  border: none;
  background: none;
  cursor: pointer;
  font-weight: 400;
  font-size: 14px;
  line-height: 17px;
  color: var(--dvijok-link);
  text-decoration: underline;
  text-align: left;
}

.auth-page__promo {
  justify-content: center;
  align-items: center;
}

.auth-promo {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 20px;
}

.auth-promo__img {
  display: block;
  width: 82px;
  height: 82px;
}

.auth-promo__text {
  margin: 0;
  font-weight: 400;
  font-size: 13px;
  line-height: 16px;
  color: var(--dvijok-text-secondary);
  text-align: center;
}

.auth-page__status-tests {
  display: flex;
  justify-content: center;
  gap: 16px;
  padding-top: 4px;
}
</style>
