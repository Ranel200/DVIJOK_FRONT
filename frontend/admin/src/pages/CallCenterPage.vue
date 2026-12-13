<template>
  <div class="call-center">
    <AdminHeader title="Колл-центр" gap="12px">
      <template #trailing>
        <span class="booked-count">Записей из звонков: {{ meta.booked_count }}</span>
        <BaseButton v-if="auth.isOwner" color="blue2" size="sm" @click="openTelephony">
          IP-телефония
        </BaseButton>
      </template>
    </AdminHeader>

    <BaseButton
      class="mobile-filters"
      color="blue2"
      size="sm"
      :aria-expanded="filtersOpen"
      @click="filtersOpen = !filtersOpen"
    >
      Фильтры
    </BaseButton>
    <div class="filters surface" :class="{ 'filters--open': filtersOpen }">
      <label class="period"
        >Период
        <span>
          <input v-model="filters.start" type="date" aria-label="Начало периода" />
          <input v-model="filters.end" type="date" aria-label="Конец периода" />
        </span>
      </label>
      <BaseSelect v-model="filters.branch" :options="branchChoices" placeholder="Филиал" block />
      <BaseSelect
        v-model="filters.direction"
        :options="directionChoices"
        placeholder="Тип звонка"
        block
      />
      <q-select
        v-model="filters.tags"
        :options="meta.tags"
        multiple
        dense
        outlined
        emit-value
        label="ИИ-теги"
      />
      <BaseButton text color="blue1" size="sm" @click="resetFilters">Сбросить</BaseButton>
    </div>

    <p v-if="pageError" class="surface error" role="alert">{{ pageError }}</p>

    <div class="layout" :class="{ 'layout--detail': mobileDetail }">
      <section class="surface journal" aria-label="Журнал звонков">
        <BaseField
          v-model="filters.query"
          placeholder="Имя, номер или подпись"
          aria-label="Поиск звонков"
          block
        >
          <template #prepend><q-icon name="search" size="21px" /></template>
        </BaseField>
        <BaseTabs v-model="tab" :options="tabs" />
        <p v-if="loading && !rows.length" class="empty" role="status">Загружаем звонки…</p>
        <p v-else-if="!rows.length" class="empty">{{
          tab === 'callbacks' ? 'Нет открытых задач на перезвон' : 'Звонки не найдены'
        }}</p>
        <div class="journal-rows">
          <button
            v-for="row in rows"
            :key="row.id"
            type="button"
            class="journal-row"
            :class="{ selected: selectedId === row.id }"
            :aria-pressed="selectedId === row.id"
            @click="choose(row.id)"
          >
            <span class="avatar" aria-hidden="true">{{ initial(row) }}</span>
            <span class="row-main">
              <strong>{{ displayName(row) }}</strong>
              <span class="row-meta">
                <q-icon
                  :name="callIcon(row)"
                  :class="row.status === 'missed' ? 'missed' : 'direction'"
                />
                {{ callDirection(row) }}<template v-if="row.branch"> · {{ row.branch }}</template>
              </span>
              <span v-if="tab === 'callbacks' && row.callback" class="muted"
                >Оператор: {{ row.callback.assignee }}</span
              >
              <span v-if="row.tags.length" class="tags"
                ><span v-for="tag in row.tags" :key="tag.label" class="tag">{{
                  tag.label
                }}</span></span
              >
            </span>
            <span class="row-time">
              <span v-if="tab === 'callbacks' && row.callback?.overdue" class="overdue"
                >Просрочен</span
              >
              {{ dateTime(tab === 'callbacks' ? row.callback?.due_at : row.started_at) }}
            </span>
          </button>
        </div>
        <BaseButton
          v-if="hasMore"
          text
          color="blue1"
          size="sm"
          :loading="loading"
          @click="loadList(true)"
          >Показать ещё</BaseButton
        >
      </section>

      <section class="surface call-detail" aria-label="Карточка звонка">
        <BaseButton
          class="back-to-list"
          text
          color="blue1"
          icon="arrow_back"
          size="sm"
          @click="mobileDetail = false"
          >К журналу</BaseButton
        >
        <p v-if="detailLoading" class="empty" role="status">Загружаем карточку…</p>
        <p v-else-if="!detail" class="empty">Выберите звонок в журнале</p>
        <template v-else>
          <header class="call-heading">
            <span class="avatar large" aria-hidden="true">{{ initial(detail) }}</span>
            <div class="grow">
              <h2>{{ displayName(detail) }}</h2>
              <p
                >{{ callDirection(detail) }} · {{ dateTime(detail.started_at)
                }}<template v-if="detail.branch"> · {{ detail.branch }}</template></p
              >
            </div>
            <div class="call-actions">
              <BaseButton color="blue1" size="sm" :href="dialUri">Перезвонить</BaseButton>
              <BaseButton
                v-if="detail.client && !detail.order && canEditClient"
                color="blue2"
                size="sm"
                @click="openBooking"
                >Записать в сервис</BaseButton
              >
            </div>
          </header>

          <section class="box phone-summary">
            <div>
              <span v-if="contactName(detail.contact)" class="contact"
                ><q-icon name="person_outline" /> {{ contactName(detail.contact) }}</span
              >
              <strong><q-icon name="call" /> {{ detail.phone }}</strong>
            </div>
            <BaseSelect
              v-if="dialChoices.length > 1"
              v-model="dialNumber"
              :options="dialChoices"
              placeholder="Номер для перезвона"
            />
            <BaseButton
              v-if="detail.order && canEditClient"
              color="blue2"
              size="sm"
              @click="showOrder"
              >Заказ №{{ detail.order.number }}</BaseButton
            >
            <BaseButton
              v-else-if="detail.client && detail.orders.length && canEditClient"
              color="blue2"
              size="sm"
              @click="openDialog('order')"
              >Связать с заказом</BaseButton
            >
          </section>

          <section v-if="detail.client" class="box">
            <div class="section-title"
              ><h3>Телефоны клиента</h3>
              <BaseButton v-if="canEditClient" text color="blue1" size="sm" @click="openPhone()"
                >Добавить номер</BaseButton
              >
            </div>
            <ul class="phone-list">
              <li v-for="phone in detail.phones" :key="phone.id">
                <q-icon name="call" /><strong>{{ phone.phone }}</strong>
                <span v-if="contactName(phone)" class="muted">{{ contactName(phone) }}</span>
                <span v-if="phone.primary" class="tag">Основной</span>
                <q-btn
                  v-if="canEditClient"
                  flat
                  round
                  dense
                  icon="edit"
                  :aria-label="`Изменить номер ${phone.phone}`"
                  @click="openPhone(phone)"
                />
              </li>
            </ul>
          </section>

          <section v-else-if="canEditClient" class="box">
            <h3>{{ detail.ambiguous ? 'Найдено несколько клиентов' : 'Клиент не найден' }}</h3>
            <div class="buttons">
              <BaseButton
                v-for="client in detail.candidates"
                :key="client.id"
                color="blue2"
                size="sm"
                :disable="saving"
                @click="linkClient(client)"
              >
                {{ client.name }} · {{ client.phone }}
              </BaseButton>
              <BaseButton text color="blue1" size="sm" @click="openSearch"
                >Найти клиента</BaseButton
              >
              <BaseButton
                v-if="!detail.ambiguous"
                text
                color="blue1"
                size="sm"
                @click="openDialog('client')"
                >Создать клиента</BaseButton
              >
            </div>
          </section>

          <section v-if="detail.callback || canEditTask" class="box">
            <div class="section-title"
              ><h3>Задача на перезвон</h3>
              <BaseButton v-if="canEditTask" text color="blue1" size="sm" @click="openCallback">
                {{ detail.callback ? 'Изменить' : 'Назначить перезвон' }}
              </BaseButton>
            </div>
            <template v-if="detail.callback">
              <div class="callback-meta">
                <span><q-icon name="person_outline" /> {{ detail.callback.assignee }}</span>
                <span :class="{ missed: detail.callback.overdue }"
                  ><q-icon name="event" /> {{ dateTime(detail.callback.due_at) }}</span
                >
              </div>
              <template v-if="canEditTask">
                <h4>Итог перезвона</h4>
                <div class="result">
                  <BaseSelect
                    v-model="draftOutcome"
                    :options="outcomes"
                    placeholder="Выберите итог"
                    block
                  />
                  <BaseButton
                    color="blue1"
                    size="sm"
                    :disable="!draftOutcome || saving"
                    @click="openDialog('result')"
                    >Сохранить итог</BaseButton
                  >
                </div>
              </template>
            </template>
          </section>

          <section class="box audio-box">
            <h3>Запись звонка</h3>
            <audio v-if="audioUrl" :src="audioUrl" controls preload="metadata" />
            <p v-else class="muted">{{
              audioFailed
                ? 'Не удалось открыть аудио'
                : detail.recording_available
                  ? 'Загружаем аудио…'
                  : 'Запись недоступна'
            }}</p>
            <div class="section-title">
              <h3>Резюме ИИ</h3>
              <BaseButton
                v-if="
                  detail.recording_available &&
                  meta.analysis_enabled &&
                  ['ready', 'error'].includes(detail.analysis_status)
                "
                text
                color="blue1"
                size="sm"
                :disable="saving"
                @click="mutate(() => callCenterApi.reanalyze(detail.id))"
                >Повторить анализ</BaseButton
              >
            </div>
            <p v-if="detail.analysis_status === 'ready'" class="summary">{{ detail.summary }}</p>
            <p v-else class="muted">{{ analysisStatus }}</p>
            <div class="section-title">
              <h3>ИИ-теги</h3>
              <BaseButton text color="blue1" size="sm" @click="editTags">Изменить теги</BaseButton>
            </div>
            <div v-if="detail.tags.length" class="tags">
              <span v-for="tag in detail.tags" :key="tag.label" class="tag">
                {{ tag.label }} <small>{{ tag.automatic ? 'ИИ' : 'Вручную' }}</small>
              </span>
            </div>
            <p v-else class="muted">Тегов пока нет</p>
          </section>

          <section class="box history">
            <h3>История клиента</h3>
            <p v-if="detail.order"
              >{{ sourceLabel(detail.order.source) }}Звонок →
              <strong>Заказ №{{ detail.order.number }}</strong></p
            >
            <p v-else>{{ callDirection(detail) }} · {{ dateTime(detail.started_at) }}</p>
            <p v-for="attempt in detail.callbacks" :key="attempt.id">
              {{ dateTime(attempt.completed_at) }} · {{ attempt.assignee }} ·
              {{ outcomeNames[attempt.outcome] || 'Перезвон завершён' }}
            </p>
            <AvitoHistory
              v-if="detail.client && auth.canAccess('avito') && auth.canAccess('crm')"
              :client-id="detail.client.id"
            />
            <p v-if="detail.orders.some(order => order.id !== detail.order?.id)" class="muted">
              Заказы клиента:
              {{
                detail.orders
                  .filter(order => order.id !== detail.order?.id)
                  .map(order => '№' + order.number)
                  .join(', ')
              }}
            </p>
          </section>
        </template>
      </section>
    </div>

    <BaseModal v-model="phoneOpen" size="drawer" persistent>
      <div class="drawer">
        <h2>{{ phoneId === null ? 'Добавить номер' : 'Изменить номер' }}</h2>
        <p v-if="detail?.client" class="muted">{{ detail.client.name }}</p>
        <section class="box" v-if="detail?.phones.length">
          <h3>Телефоны клиента</h3>
          <ul class="phone-list"
            ><li v-for="number in detail.phones" :key="number.id">
              <q-icon name="call" /><strong>{{ number.phone }}</strong>
              <span v-if="contactName(number)">{{ contactName(number) }}</span>
              <span v-if="number.primary" class="tag">Основной</span>
            </li></ul
          >
        </section>
        <form class="drawer-form" @submit.prevent="savePhone">
          <BaseField v-model="phoneDraft.phone" type="tel" label="Номер телефона" required block />
          <BaseField v-model="phoneDraft.name" label="Имя" block />
          <BaseField v-model="phoneDraft.label" label="Подпись" block />
          <BaseCheckbox
            v-model="phoneDraft.primary"
            :disable="editingPrimary"
            label="Сделать основным"
          />
          <p v-if="dialogError" class="error" role="alert">{{ dialogError }}</p>
          <div class="buttons align-end">
            <BaseButton color="blue2" size="sm" :disable="saving" @click="phoneOpen = false"
              >Отмена</BaseButton
            >
            <BaseButton
              color="blue1"
              size="sm"
              type="submit"
              :loading="saving"
              :disable="!phoneDraft.phone.trim()"
              >Сохранить</BaseButton
            >
          </div>
        </form>
      </div>
    </BaseModal>

    <BaseModal v-model="dialogOpen" size="drawer" persistent>
      <div class="drawer">
        <h2>{{ dialogTitles[dialog] }}</h2>

        <template v-if="dialog === 'telephony'">
          <p>Укажите SIP-домен и настройте обработчик событий АТС на указанный вебхук.</p>
          <BaseField
            v-model="sipDomain"
            label="SIP-домен или IP:порт"
            placeholder="pbx.example.ru"
            block
          />
          <BaseButton color="blue1" size="sm" :loading="saving" @click="saveTelephony"
            >Сохранить</BaseButton
          >
          <template v-if="telephony">
            <code class="endpoint">{{ webhookUrl }}</code>
            <BaseButton color="blue2" size="sm" :loading="saving" @click="rotateKey">
              {{ telephony.has_key ? 'Заменить ключ вебхука' : 'Выпустить ключ вебхука' }}
            </BaseButton>
            <template v-if="webhookToken">
              <p
                >Скопируйте ключ для заголовка Authorization: Bearer. После закрытия он
                скрывается.</p
              >
              <code class="endpoint">{{ webhookToken }}</code>
              <BaseButton text color="blue1" size="sm" @click="copyToken">{{
                tokenCopied ? 'Скопировано' : 'Скопировать ключ'
              }}</BaseButton>
            </template>
          </template>
          <section class="box">
            <h3>Импорт истории</h3>
            <label class="date-field"
              >Файл со звонками (JSON)
              <input
                type="file"
                accept=".json,application/json"
                :disabled="saving"
                @change="importHistory"
              />
            </label>
            <p v-if="importStatus" role="status">{{ importStatus }}</p>
          </section>
        </template>

        <template v-else-if="dialog === 'search'">
          <form class="buttons" @submit.prevent="searchClients">
            <BaseField v-model="clientQuery" placeholder="Имя, номер или подпись" block />
            <BaseButton color="blue1" type="submit" size="sm" :loading="saving">Найти</BaseButton>
          </form>
          <p v-if="!clientMatches.length">Клиенты не найдены</p>
          <BaseButton
            v-for="client in clientMatches"
            :key="client.id"
            color="blue2"
            size="sm"
            :disable="saving"
            @click="linkClient(client)"
          >
            {{ client.name }} · {{ client.phone }}
          </BaseButton>
        </template>

        <form v-else class="drawer-form" @submit.prevent="saveDialog">
          <BaseField
            v-if="dialog === 'client'"
            v-model="clientName"
            label="Имя клиента"
            required
            block
          />
          <template v-else-if="dialog === 'callback'">
            <BaseSelect
              v-model="assignee"
              :options="employeeChoices"
              placeholder="Ответственный"
              block
            />
            <label class="date-field"
              >Срок перезвона<input v-model="due" type="datetime-local" required
            /></label>
          </template>
          <template v-else-if="dialog === 'result'">
            <p>{{ outcomeNames[draftOutcome] }}</p>
            <template v-if="draftOutcome === 'unreachable'">
              <BaseCheckbox v-model="reschedule" label="Назначить новый срок" />
              <label v-if="reschedule" class="date-field"
                >Новый срок<input v-model="due" type="datetime-local" required
              /></label>
            </template>
          </template>
          <BaseSelect
            v-else-if="dialog === 'order'"
            v-model="orderId"
            :options="orderChoices"
            placeholder="Заказ клиента"
            block
          />
          <template v-else-if="dialog === 'tags'">
            <BaseCheckbox
              v-for="tag in meta.tags"
              :key="tag"
              :label="tag"
              :model-value="editableTags.includes(tag)"
              @update:model-value="toggleTag(tag, $event)"
            />
          </template>
          <div class="buttons align-end">
            <BaseButton color="blue2" size="sm" :disable="saving" @click="dialogOpen = false"
              >Отмена</BaseButton
            >
            <BaseButton color="blue1" size="sm" type="submit" :loading="saving"
              >Сохранить</BaseButton
            >
          </div>
        </form>
        <p v-if="dialogError" class="error" role="alert">{{ dialogError }}</p>
      </div>
    </BaseModal>

    <OrderModal
      v-model="orderOpen"
      variant="schedule"
      :initial-client="bookingClient"
      :saving="saving"
      :save-error="orderError"
      @save="saveBooking"
    />
    <OrderModal v-model="orderViewOpen" mode="view" :order="viewOrder" read-only-view />
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { callCenterApi } from '@/api/callCenter.js'
import AvitoHistory from '@/components/avito/AvitoHistory.vue'
import { useAuthStore } from '@/stores/auth.js'
import AdminHeader from '@/components/layout/AdminHeader.vue'
import OrderModal from '@/components/crm/OrderModal.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseCheckbox from '@/components/ui/BaseCheckbox.vue'
import BaseField from '@/components/ui/BaseField.vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import BaseTabs from '@/components/ui/BaseTabs.vue'

const auth = useAuthStore()
const route = useRoute()
const canEditClient = computed(() => auth.canAccess('crm'))
const canEditTask = computed(() => auth.canAccess('tasks'))
const tabs = [
  { value: 'all', label: 'Все' },
  { value: 'missed', label: 'Пропущенные' },
  { value: 'callbacks', label: 'К перезвону' }
]
const directionChoices = [
  { value: '', label: 'Все типы' },
  { value: 'incoming', label: 'Входящий' },
  { value: 'outgoing', label: 'Исходящий' },
  { value: 'missed', label: 'Пропущенный' }
]
const outcomeNames = {
  booked: 'Записан',
  unreachable: 'Не дозвонились',
  declined: 'Клиент отказался',
  other: 'Другой итог'
}
const outcomes = Object.entries(outcomeNames).map(([value, label]) => ({ value, label }))
const dialogTitles = {
  telephony: 'IP-телефония',
  search: 'Найти клиента',
  client: 'Создать клиента',
  callback: 'Задача на перезвон',
  result: 'Итог перезвона',
  order: 'Связать с заказом',
  tags: 'Изменить теги'
}

const tab = ref('all')
const filters = reactive({ query: '', start: '', end: '', branch: '', direction: '', tags: [] })
const filtersOpen = ref(false)
const rows = ref([])
const hasMore = ref(false)
const loading = ref(false)
const detailLoading = ref(false)
const selectedId = ref(null)
const detail = ref(null)
const mobileDetail = ref(false)
const pageError = ref('')
const dialogError = ref('')
const saving = ref(false)
const meta = reactive({
  branches: [],
  tags: [],
  employees: [],
  analysis_enabled: false,
  sip_domain: '',
  booked_count: 0
})
const dialog = ref('')
const dialogOpen = ref(false)
const phoneOpen = ref(false)
const phoneId = ref(null)
const editingPrimary = ref(false)
const phoneDraft = reactive({ phone: '', name: '', label: '', primary: false })
const assignee = ref('')
const due = ref('')
const draftOutcome = ref('')
const reschedule = ref(false)
const orderId = ref('')
const editableTags = ref([])
const clientQuery = ref('')
const clientMatches = ref([])
const clientName = ref('')
const dialNumber = ref('')
const audioUrl = ref('')
const audioFailed = ref(false)
const telephony = ref(null)
const sipDomain = ref('')
const webhookToken = ref('')
const tokenCopied = ref(false)
const importStatus = ref('')
const orderOpen = ref(false)
const orderViewOpen = ref(false)
const bookingClient = ref(null)
const viewOrder = ref(null)
const orderError = ref('')
let listRun = 0
let detailRun = 0
let searchTimer
let refreshTimer
let journalTimer

const branchChoices = computed(() => [
  { value: '', label: 'Все филиалы' },
  ...meta.branches.map(value => ({ value, label: value }))
])
const employeeChoices = computed(() =>
  meta.employees.map(employee => ({ value: employee.id, label: employee.name }))
)
const orderChoices = computed(() =>
  (detail.value?.orders || []).map(order => ({ value: order.id, label: `Заказ №${order.number}` }))
)
const dialChoices = computed(() => {
  if (!detail.value) return []
  const actual = { value: detail.value.normalized_phone, label: detail.value.phone }
  const others = detail.value.phones.filter(
    phone => phone.normalized_phone && phone.normalized_phone !== actual.value
  )
  return [
    actual,
    ...others.map(phone => ({
      value: phone.normalized_phone,
      label: [phone.phone, contactName(phone)].filter(Boolean).join(' · ')
    }))
  ]
})
const dialUri = computed(() => {
  const number = dialNumber.value || detail.value?.normalized_phone || ''
  if (!/^\+\d{8,15}$/.test(number)) return undefined
  return meta.sip_domain ? `sip:${number}@${meta.sip_domain}` : `tel:${number}`
})
const analysisStatus = computed(() => {
  const status = detail.value?.analysis_status
  if (status === 'error') return 'Не удалось обработать запись'
  if (status === 'pending' || status === 'processing')
    return meta.analysis_enabled ? 'Обрабатывается' : 'Ожидает подключения анализа'
  return 'Резюме появится после обработки записи'
})
const webhookUrl = computed(
  () => telephony.value && new URL(telephony.value.webhook_path, window.location.origin).href
)
const dateTimeFormat = new Intl.DateTimeFormat('ru-RU', {
  day: 'numeric',
  month: 'short',
  hour: '2-digit',
  minute: '2-digit'
})

function dateTime(value) {
  return value ? dateTimeFormat.format(new Date(value)) : '—'
}
function displayName(row) {
  return row.client?.name || row.phone
}
function initial(row) {
  return row.client?.name?.trim()[0]?.toUpperCase() || '☎'
}
function callDirection(row) {
  return row.status === 'missed'
    ? 'Пропущенный'
    : row.direction === 'incoming'
      ? 'Входящий'
      : 'Исходящий'
}
function callIcon(row) {
  return row.status === 'missed'
    ? 'call_missed'
    : row.direction === 'incoming'
      ? 'south_west'
      : 'north_east'
}
function sourceLabel(source) {
  return source === 'avito' ? 'Авито → ' : ''
}
function contactName(phone) {
  return [phone?.name, phone?.label].filter(Boolean).join(' — ')
}
function message(error) {
  return error?.data?.message || 'Не удалось выполнить действие. Попробуйте ещё раз.'
}
function dayBoundary(day, add = 0) {
  if (!day) return ''
  const date = new Date(`${day}T00:00:00`)
  date.setDate(date.getDate() + add)
  return date.toISOString()
}
function localDateTime(value) {
  if (!value) return ''
  const date = new Date(value)
  date.setMinutes(date.getMinutes() - date.getTimezoneOffset())
  return date.toISOString().slice(0, 16)
}

function resetFilters() {
  Object.assign(filters, { query: '', start: '', end: '', branch: '', direction: '', tags: [] })
}

async function loadMeta() {
  Object.assign(meta, await callCenterApi.meta())
}

async function loadList(append = false, quiet = false) {
  const run = ++listRun
  if (!quiet) {
    loading.value = true
    pageError.value = ''
  }
  try {
    const data = await callCenterApi.list({
      ...filters,
      tab: tab.value,
      start: dayBoundary(filters.start),
      end: dayBoundary(filters.end, 1),
      offset: append ? rows.value.length : 0
    })
    if (run !== listRun) return
    rows.value = append ? [...rows.value, ...data.items] : data.items
    hasMore.value = data.has_more
    if (!selectedId.value && data.items.length) await choose(data.items[0].id, false)
  } catch (error) {
    if (run === listRun && !quiet) pageError.value = message(error)
  } finally {
    if (run === listRun) loading.value = false
  }
}

function resetAudio() {
  if (audioUrl.value) URL.revokeObjectURL(audioUrl.value)
  audioUrl.value = ''
  audioFailed.value = false
}

async function loadAudio(id, run) {
  try {
    const blob = await (await callCenterApi.recording(id)).blob()
    if (run === detailRun) audioUrl.value = URL.createObjectURL(blob)
  } catch {
    if (run === detailRun) audioFailed.value = true
  }
}

async function choose(id, show = true) {
  const run = ++detailRun
  selectedId.value = id
  if (show) mobileDetail.value = true
  resetAudio()
  detail.value = null
  detailLoading.value = true
  try {
    const record = await callCenterApi.detail(id)
    if (run !== detailRun) return
    detail.value = record
    dialNumber.value = record.normalized_phone
    draftOutcome.value = ''
    if (record.recording_available) void loadAudio(id, run)
  } catch (error) {
    if (run === detailRun) pageError.value = message(error)
  } finally {
    if (run === detailRun) detailLoading.value = false
  }
}

async function mutate(action, { refresh = true } = {}) {
  if (saving.value) return
  const id = selectedId.value
  saving.value = true
  dialogError.value = ''
  try {
    const data = await action()
    if (data?.normalized_phone && data.id === id && selectedId.value === id) detail.value = data
    if (refresh) await loadList()
    return data
  } catch (error) {
    if (dialogOpen.value || phoneOpen.value) dialogError.value = message(error)
    else pageError.value = message(error)
  } finally {
    saving.value = false
  }
}

function openDialog(kind) {
  dialog.value = kind
  dialogError.value = ''
  if (kind === 'client') clientName.value = ''
  if (kind === 'order') orderId.value = ''
  if (kind === 'result') {
    reschedule.value = false
    due.value = ''
  }
  dialogOpen.value = true
}
function openPhone(phone) {
  phoneId.value = phone?.id ?? null
  editingPrimary.value = Boolean(phone?.primary)
  Object.assign(phoneDraft, {
    phone: phone?.phone || '',
    name: phone?.name || '',
    label: phone?.label || '',
    primary: editingPrimary.value
  })
  dialogError.value = ''
  phoneOpen.value = true
}
async function savePhone() {
  const id = selectedId.value
  const updated = await mutate(() =>
    callCenterApi.savePhone(detail.value.client.id, phoneId.value, phoneDraft)
  )
  if (!updated) return
  phoneOpen.value = false
  await choose(id)
}
function openCallback() {
  assignee.value = detail.value.callback?.assignee_id || ''
  due.value = localDateTime(detail.value.callback?.due_at)
  openDialog('callback')
}
function editTags() {
  editableTags.value = detail.value.tags.map(tag => tag.label)
  openDialog('tags')
}
function toggleTag(tag, checked) {
  editableTags.value = checked
    ? [...editableTags.value, tag]
    : editableTags.value.filter(value => value !== tag)
}
async function openSearch() {
  clientQuery.value = detail.value.normalized_phone
  clientMatches.value = []
  openDialog('search')
  await searchClients()
}
async function searchClients() {
  const found = await mutate(() => callCenterApi.searchClients(clientQuery.value), {
    refresh: false
  })
  if (found) clientMatches.value = found
}
async function linkClient(client) {
  const linked = await mutate(() => callCenterApi.linkClient(selectedId.value, client.id))
  if (linked) dialogOpen.value = false
}
async function saveDialog() {
  const id = selectedId.value
  const operations = {
    client: () => callCenterApi.createClient(id, clientName.value.trim()),
    callback: () =>
      callCenterApi.callback(id, {
        assignee_id: assignee.value,
        due_at: due.value ? new Date(due.value).toISOString() : null
      }),
    result: () =>
      callCenterApi.result(id, {
        outcome: draftOutcome.value,
        due_at: reschedule.value && due.value ? new Date(due.value).toISOString() : null
      }),
    order: () => callCenterApi.linkOrder(id, orderId.value),
    tags: () => callCenterApi.tags(id, editableTags.value)
  }
  if (await mutate(operations[dialog.value])) {
    dialogOpen.value = false
    draftOutcome.value = ''
  }
}
function openBooking() {
  const record = detail.value
  bookingClient.value = {
    clientId: record.client.id,
    clientName: record.client.name,
    phone: record.client.phone,
    status: 'primary',
    source: record.source === 'avito' ? 'avito' : 'call'
  }
  orderError.value = ''
  orderOpen.value = true
}
async function saveBooking(draft) {
  if (saving.value) return
  saving.value = true
  orderError.value = ''
  try {
    const id = selectedId.value
    await callCenterApi.book(id, draft)
    orderOpen.value = false
    await choose(id)
    await loadMeta()
  } catch (error) {
    orderError.value = message(error)
  } finally {
    saving.value = false
  }
}
async function showOrder() {
  const order = await mutate(() => callCenterApi.order(selectedId.value), { refresh: false })
  if (!order) return
  viewOrder.value = order
  orderViewOpen.value = true
}

async function openTelephony() {
  openDialog('telephony')
  webhookToken.value = ''
  tokenCopied.value = false
  importStatus.value = ''
  telephony.value = await mutate(callCenterApi.telephony, { refresh: false })
  sipDomain.value = telephony.value?.sip_domain || ''
}
async function saveTelephony() {
  const saved = await mutate(() => callCenterApi.saveTelephony(sipDomain.value.trim()), {
    refresh: false
  })
  if (saved) {
    meta.sip_domain = saved.sip_domain
    if (telephony.value) telephony.value.sip_domain = saved.sip_domain
    if (!webhookToken.value) dialogOpen.value = false
  }
}
async function rotateKey() {
  if (
    telephony.value.has_key &&
    !window.confirm('Старый ключ сразу перестанет принимать события. Заменить ключ?')
  )
    return
  const key = await mutate(callCenterApi.rotateKey, { refresh: false })
  if (key) {
    webhookToken.value = key.token
    telephony.value.has_key = true
    tokenCopied.value = false
  }
}
async function importHistory(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file || saving.value) return
  importStatus.value = ''
  dialogError.value = ''
  let payload
  try {
    payload = JSON.parse(await file.text())
  } catch {
    dialogError.value = 'Не удалось прочитать JSON.'
    return
  }
  if (!Array.isArray(payload?.calls) || !payload.calls.length) {
    dialogError.value = 'В JSON должен быть непустой массив calls.'
    return
  }
  let imported = 0
  for (let offset = 0; offset < payload.calls.length; offset += 100) {
    const result = await mutate(
      () => callCenterApi.importCalls(payload.calls.slice(offset, offset + 100)),
      { refresh: false }
    )
    if (!result) {
      if (imported) importStatus.value = `Обработано событий: ${imported}`
      break
    }
    imported += result.call_ids.length
    importStatus.value = `Обработано событий: ${imported}`
  }
  if (imported) await Promise.all([loadMeta(), loadList()])
}

async function copyToken() {
  try {
    await navigator.clipboard.writeText(webhookToken.value)
    tokenCopied.value = true
  } catch {
    dialogError.value = 'Не удалось скопировать. Выделите ключ вручную.'
  }
}

watch(dialogOpen, open => {
  if (!open) webhookToken.value = ''
})
watch(
  [tab, filters],
  () => {
    clearTimeout(searchTimer)
    searchTimer = setTimeout(() => loadList(), 220)
  },
  { deep: true }
)
watch(
  () => route.query.call,
  value => {
    if (typeof value === 'string' && /^\d+$/.test(value)) void choose(Number(value))
  }
)
onMounted(async () => {
  if (typeof route.query.call === 'string' && /^\d+$/.test(route.query.call))
    void choose(Number(route.query.call))
  try {
    await Promise.all([loadMeta(), loadList()])
  } catch (error) {
    pageError.value = message(error)
  }
  journalTimer = window.setInterval(() => {
    if (
      !document.hidden &&
      !loading.value &&
      !saving.value &&
      !dialogOpen.value &&
      !phoneOpen.value &&
      !orderOpen.value &&
      !orderViewOpen.value &&
      rows.value.length <= 30
    )
      void loadList(false, true)
  }, 12000)
  refreshTimer = window.setInterval(async () => {
    if (
      !detail.value ||
      detailLoading.value ||
      !['pending', 'processing', 'unavailable'].includes(detail.value.analysis_status)
    )
      return
    const id = detail.value.id
    try {
      const updated = await callCenterApi.detail(id)
      if (detail.value?.id !== id) return
      const newAudio = updated.recording_available && !detail.value.recording_available
      detail.value = updated
      if (newAudio) void loadAudio(id, detailRun)
    } catch {
      /* Keep the open card on transient failures. */
    }
  }, 5000)
})
onBeforeUnmount(() => {
  ++detailRun
  ++listRun
  clearTimeout(searchTimer)
  clearInterval(refreshTimer)
  clearInterval(journalTimer)
  resetAudio()
})
</script>

<style scoped>
.call-center {
  padding: 0 20px 24px;
  color: var(--dvijok-text-primary);
}
.call-center :deep(.admin-header) {
  padding: 18px 0 14px;
}
.booked-count {
  font-size: 13px;
  white-space: nowrap;
}
.surface {
  background: var(--dvijok-white);
  border-radius: 14px;
}
.filters {
  display: grid;
  grid-template-columns: minmax(210px, 1.15fr) repeat(3, minmax(100px, 1fr)) auto;
  align-items: end;
  gap: 12px;
  padding: 12px;
  margin-bottom: 15px;
}
.period,
.date-field {
  display: grid;
  gap: 4px;
  font-size: 13px;
}
.period span {
  display: flex;
  gap: 5px;
}
.period input,
.date-field input {
  border: 1px solid var(--dvijok-tab-inactive);
  border-radius: 7px;
  color: inherit;
  background: var(--dvijok-white);
  min-width: 0;
  width: 100%;
  padding: 7px;
}
.layout {
  display: grid;
  grid-template-columns: minmax(255px, 1fr) minmax(380px, 2fr);
  gap: 12px;
  align-items: stretch;
}
.journal,
.call-detail {
  min-width: 0;
  padding: 15px;
}
.journal :deep(.base-tabs) {
  gap: 2px;
  margin: 12px 0;
}
.journal :deep(.base-tabs__tab) {
  padding-inline: 5px;
  font-size: 13px;
}
.journal-rows {
  max-height: 65vh;
  overflow-y: auto;
}
.journal-row {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  text-align: left;
  width: 100%;
  padding: 11px 8px;
  border: 0;
  border-bottom: 1px solid var(--dvijok-choice-active);
  background: transparent;
  color: inherit;
  cursor: pointer;
}
.journal-row.selected {
  border-radius: 9px;
  background: var(--dvijok-choice-active);
}
.row-main {
  flex: 1;
  min-width: 0;
  display: grid;
  gap: 4px;
}
.row-main strong,
.contact {
  overflow-wrap: anywhere;
}
.row-meta,
.row-time,
.muted {
  font-size: 13px;
  color: var(--dvijok-text-secondary);
}
.row-time {
  display: grid;
  gap: 4px;
  text-align: right;
  white-space: nowrap;
}
.avatar {
  display: grid;
  flex: 0 0 33px;
  width: 33px;
  height: 33px;
  place-content: center;
  border-radius: 50%;
  background: var(--dvijok-choice-active);
  color: var(--dvijok-blue-primary);
  font-size: 16px;
  font-weight: 700;
}
.avatar.large {
  width: 47px;
  height: 47px;
  flex-basis: 47px;
  font-size: 22px;
}
.call-detail {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.call-heading,
.call-actions,
.section-title,
.buttons,
.callback-meta {
  display: flex;
  gap: 9px;
  align-items: center;
  flex-wrap: wrap;
}
.call-heading {
  padding-bottom: 3px;
}
.call-heading h2,
.drawer h2 {
  font-size: 23px;
  line-height: 1.2;
  margin: 0;
}
.call-heading p,
.box p,
.drawer p {
  margin: 0;
}
.grow {
  flex: 1;
  min-width: 140px;
}
.box {
  border: 1px solid var(--dvijok-choice-active);
  border-radius: 10px;
  padding: 10px 12px;
  display: grid;
  gap: 7px;
}
.box h3,
.box h4 {
  font-size: 16px;
  line-height: 1.25;
  margin: 0;
  font-weight: 700;
}
.section-title {
  justify-content: space-between;
}
.phone-summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
}
.phone-summary > div:first-child {
  display: grid;
  gap: 4px;
}
.phone-list {
  list-style: none;
  padding: 0;
  margin: 0;
}
.phone-list li {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 7px;
  padding-block: 4px;
}
.phone-list li + li {
  border-top: 1px solid var(--dvijok-choice-active);
}
.phone-list li .q-btn {
  margin-inline-start: auto;
}
.tags {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-wrap: wrap;
}
.tag {
  background: var(--dvijok-choice-active);
  color: var(--dvijok-bg-dark);
  border-radius: 20px;
  font-size: 12px;
  padding: 3px 8px;
}
.tag small {
  padding-inline-start: 4px;
  font-size: 10px;
}
.result {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 7px;
}
.audio-box audio {
  width: 100%;
  height: 40px;
}
.summary {
  padding: 7px 10px;
  border-radius: 7px;
  background: var(--dvijok-choice-active);
}
.direction {
  color: var(--dvijok-blue-primary);
}
.overdue {
  border-radius: 6px;
  background: #fee4e4;
  padding: 2px 6px;
}
.error,
.missed,
.overdue {
  color: var(--dvijok-danger);
}
.empty,
.error {
  padding: 10px;
}
.drawer,
.drawer-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}
.drawer .box {
  margin-block: 7px;
}
.align-end {
  justify-content: flex-end;
}
.endpoint {
  overflow-wrap: anywhere;
  padding: 9px;
  background: var(--dvijok-choice-active);
  border-radius: 6px;
}
.mobile-filters,
.back-to-list {
  display: none;
}
@media (max-width: 1090px) {
  .filters {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .layout {
    grid-template-columns: minmax(215px, 1fr) minmax(330px, 1.6fr);
  }
}
@media (max-width: 900px) {
  .call-center {
    padding: 0 10px 16px;
  }
  .call-center :deep(.admin-header__row--title) {
    flex-wrap: wrap;
  }
  .layout {
    grid-template-columns: minmax(0, 1fr);
  }
  .journal-rows {
    max-height: none;
  }
  .layout--detail .journal,
  .layout:not(.layout--detail) .call-detail {
    display: none;
  }
  .mobile-filters,
  .back-to-list {
    display: inline-flex;
    align-self: flex-start;
  }
  .mobile-filters {
    margin-bottom: 10px;
  }
  .filters:not(.filters--open) {
    display: none;
  }
}
@media (max-width: 420px) {
  .filters,
  .result {
    grid-template-columns: minmax(0, 1fr);
  }
  .call-actions {
    width: 100%;
  }
  .row-time {
    white-space: normal;
    max-width: 70px;
  }
}
</style>
