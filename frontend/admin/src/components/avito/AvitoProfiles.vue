<template>
  <div class="profiles">
    <h2>Профили Авито</h2>

    <BaseSelect
      :model-value="selected?.id || ''"
      :options="choices"
      placeholder="Выберите профиль"
      block
      @update:model-value="choose"
    />
    <BaseButton text color="blue1" size="sm" @click="choose()">Добавить профиль</BaseButton>

    <form class="profiles" @submit.prevent="save">
      <BaseField v-model="draft.name" label="Название профиля" required block />
      <BaseCheckbox
        v-if="!selected && localBuild"
        v-model="demo"
        label="Тестовый профиль без подключения"
      />
      <template v-if="!demo && !selected?.demo">
        <BaseField
          v-model="draft.account"
          label="ID аккаунта Авито"
          :readonly="Boolean(selected)"
          required
          block
        />
        <BaseField v-model="draft.clientId" label="Client ID" type="password" block />
        <BaseField v-model="draft.secret" label="Client Secret" type="password" block />
        <p v-if="selected?.has_credentials" class="muted"
          >Ключи сохранены. Заполните оба поля, чтобы заменить их.</p
        >
      </template>
      <BaseField v-model="draft.branches" label="Филиалы через запятую" required block />
      <section v-if="mechanicChoices.length && branchChoices.length" class="config-block">
        <h3>Мастера филиалов</h3>
        <q-select
          v-for="branch in branchChoices"
          :key="branch"
          :model-value="draft.branchMechanics[branch] || []"
          :options="mechanicChoices"
          :label="branch"
          emit-value
          map-options
          multiple
          dense
          outlined
          @update:model-value="draft.branchMechanics[branch] = $event"
        />
      </section>
      <section v-if="employees.length" class="config-block">
        <h3>Доступ сотрудников</h3>
        <q-select
          v-for="employee in employees"
          :key="employee.id"
          :model-value="draft.grants[employee.id] || []"
          :options="branchChoices"
          :label="employee.name"
          multiple
          dense
          outlined
          @update:model-value="draft.grants[employee.id] = $event"
        />
      </section>
      <section class="config-block">
        <h3>Автоответы</h3>
        <BaseCheckbox v-model="draft.bot" label="Включить автоответы для профиля" />
        <BaseCheckbox
          v-if="draft.bot && !demo && !selected?.demo"
          v-model="draft.previousDisabled"
          label="Прежний автоответчик выключен"
        />
        <BaseField v-model="draft.address" label="Ответ на вопрос об адресе" block />
        <BaseField v-model="draft.hours" label="Ответ о часах работы" block />
        <BaseField v-model="draft.booking" label="Предложение помощи с записью" block />
        <BaseCheckbox v-model="draft.price" label="Отвечать по действующему прайсу" />
      </section>
      <BaseButton
        color="blue1"
        size="sm"
        type="submit"
        :loading="busy"
        :disable="!draft.name.trim() || !branchChoices.length"
        >Сохранить профиль</BaseButton
      >
    </form>

    <section v-if="selected && !selected.demo" class="config-block">
      <h3>Подключение</h3>
      <p>{{
        selected.connected ? 'Доступ к чатам подтверждён' : 'Профиль ожидает проверки доступа'
      }}</p>
      <BaseButton
        color="blue2"
        size="sm"
        :disable="!selected.has_credentials"
        :loading="busy"
        @click="connect"
        >Проверить и подключить</BaseButton
      >
      <form v-if="selected.connected" class="config-block" @submit.prevent="pullHistory">
        <h3>Загрузить историю из Авито</h3>
        <label>С <input v-model="start" type="date" required /></label>
        <label>По <input v-model="end" type="date" required /></label>
        <BaseButton color="blue2" size="sm" type="submit" :loading="busy"
          >Импортировать за период</BaseButton
        >
      </form>
    </section>
    <section v-if="selected" class="config-block">
      <h3>Импорт выгрузки</h3>
      <label
        >Подготовленный JSON<input
          type="file"
          accept=".json,application/json"
          :disabled="busy"
          @change="importFile"
      /></label>
      <p class="muted">Импорт сообщений не запускает автоответы.</p>
    </section>
    <p v-if="notice" role="status">{{ notice }}</p>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { avitoApi } from '@/api/avito.js'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseCheckbox from '@/components/ui/BaseCheckbox.vue'
import BaseField from '@/components/ui/BaseField.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'

const emit = defineEmits(['changed'])
const localBuild = import.meta.env.DEV
const profiles = ref([])
const employees = ref([])
const mechanics = ref([])
const selected = ref(null)
const busy = ref(false)
const demo = ref(false)
const start = ref('')
const end = ref('')
const notice = ref('')
const error = ref('')
const draft = reactive({
  name: '',
  account: '',
  clientId: '',
  secret: '',
  branches: '',
  grants: {},
  branchMechanics: {},
  bot: false,
  previousDisabled: false,
  address: '',
  hours: '',
  booking: '',
  price: false
})
const choices = computed(() =>
  profiles.value.map(profile => ({ value: profile.id, label: profile.name }))
)
const mechanicChoices = computed(() =>
  mechanics.value.map(item => ({ value: item.id, label: item.name }))
)
const branchChoices = computed(() => [
  ...new Set(
    draft.branches
      .split(',')
      .map(branch => branch.trim())
      .filter(Boolean)
  )
])

function choose(id) {
  const profile = profiles.value.find(item => item.id === id)
  selected.value = profile || null
  demo.value = false
  Object.assign(draft, {
    name: profile?.name || '',
    account: profile?.account_id ? String(profile.account_id) : '',
    clientId: '',
    secret: '',
    branches: profile?.branches.join(', ') || '',
    grants: { ...profile?.grants },
    branchMechanics: { ...profile?.branch_mechanics },
    bot: Boolean(profile?.bot_enabled),
    previousDisabled: Boolean(profile?.bot_enabled),
    address: profile?.templates?.address || '',
    hours: profile?.templates?.hours || '',
    booking: profile?.templates?.booking || '',
    price: Boolean(profile?.templates?.price_enabled)
  })
  notice.value = ''
  error.value = ''
}

async function act(action) {
  if (busy.value) return
  error.value = ''
  notice.value = ''
  busy.value = true
  try {
    return await action()
  } catch (reason) {
    error.value = reason?.data?.message || 'Не удалось выполнить действие.'
  } finally {
    busy.value = false
  }
}
async function remember(profile) {
  profiles.value = await avitoApi.profiles()
  choose(profile.id)
  emit('changed')
}
async function save() {
  const grants = Object.fromEntries(
    Object.entries(draft.grants).map(([id, branches]) => [
      id,
      branches.filter(branch => branchChoices.value.includes(branch))
    ])
  )
  const saved = await act(() =>
    avitoApi.saveProfile(selected.value?.id, {
      name: draft.name,
      account_id: draft.account || null,
      client_id: draft.clientId.trim() || null,
      client_secret: draft.secret.trim() || null,
      branches: branchChoices.value,
      grants,
      branch_mechanics: Object.fromEntries(
        branchChoices.value.map(branch => [branch, draft.branchMechanics[branch] || []])
      ),
      bot_enabled: draft.bot,
      external_bot_disabled: draft.previousDisabled,
      templates: {
        address: draft.address,
        hours: draft.hours,
        booking: draft.booking,
        price_enabled: draft.price
      }
    })
  )
  if (saved) {
    await remember(saved)
    notice.value = 'Профиль сохранён'
  }
}
async function connect() {
  const connected = await act(() => avitoApi.connect(selected.value.id))
  if (connected) {
    await remember(connected)
    notice.value = 'Доступ к чатам подтверждён'
  }
}
async function pullHistory() {
  const from = new Date(`${start.value}T00:00:00`)
  const to = new Date(`${end.value}T00:00:00`)
  to.setDate(to.getDate() + 1)
  if (!Number.isFinite(from.getTime()) || !Number.isFinite(to.getTime()) || from >= to) {
    error.value = 'Выберите корректный период импорта.'
    return
  }
  const id = selected.value.id
  const result = await act(async () => {
    let next = { chat_offset: 0, message_offset: 0 }
    let messages = 0
    let truncated = false
    while (next) {
      const page = await avitoApi.pull(id, {
        start: from.toISOString(),
        end: to.toISOString(),
        ...next
      })
      messages += page.messages
      truncated ||= page.truncated
      next = page.next
      notice.value = `Получено сообщений: ${messages}`
    }
    return { messages, truncated }
  })
  if (result) {
    notice.value = `Получено сообщений: ${result.messages}${result.truncated ? '. Достигнут предел одной выгрузки.' : ''}`
    emit('changed')
  }
}
async function importFile(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file) return
  const id = selected.value.id
  const result = await act(async () => {
    const data = JSON.parse(await file.text())
    if (!Array.isArray(data.chats) || !data.chats.length) throw new Error('Invalid import')
    let processed = 0
    for (const chat of data.chats) {
      // Split large conversations so a single import request stays within the HTTP limit.
      const messages = chat.messages || []
      for (let offset = 0; offset < Math.max(messages.length, 1); offset += 40) {
        await avitoApi.importHistory(id, [
          { ...chat, messages: messages.slice(offset, offset + 40) }
        ])
      }
      processed++
    }
    return processed
  })
  if (result) {
    notice.value = `Обработано диалогов: ${result}`
    emit('changed')
  }
}
onMounted(async () => {
  const data = await act(() =>
    Promise.all([avitoApi.profiles(), avitoApi.employees(), avitoApi.mechanics()])
  )
  if (data) [profiles.value, employees.value, mechanics.value] = data
})
</script>

<style scoped>
.profiles,
.config-block {
  display: grid;
  gap: 12px;
}
.profiles h2,
.profiles h3,
.profiles p {
  margin: 0;
}
.config-block {
  border: 1px solid var(--dvijok-choice-active);
  padding: 10px;
  border-radius: 8px;
}
.config-block label {
  display: grid;
  gap: 4px;
}
.config-block input {
  min-width: 0;
}
.muted {
  color: var(--dvijok-text-secondary);
}
.error {
  color: var(--dvijok-danger);
}
</style>
