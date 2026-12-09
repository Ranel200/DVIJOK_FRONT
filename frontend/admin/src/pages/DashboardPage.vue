<template>
  <main class="dash-page">
    <header class="dash-header">
      <h1>Дашборд</h1>
      <nav class="dash-tabs" aria-label="Режим дашборда">
        <button
          type="button"
          :aria-pressed="view === 'summary'"
          @click="navigate({ view: 'summary' })"
          >Сводка</button
        >
        <button
          type="button"
          :aria-pressed="view === 'journey'"
          @click="navigate({ view: 'journey' })"
          >Путь клиента</button
        >
      </nav>
      <div class="dash-filters">
        <button type="button" class="dash-outline period-button" aria-label="Период">
          <q-icon name="calendar_today" size="17px" />{{ periodLabel
          }}<q-icon name="expand_more" size="18px" />
          <q-menu v-model="periodOpen" anchor="bottom right" self="top right">
            <form class="dash-page dash-period-form" @submit.prevent="applyDates">
              <label>Начало периода<input v-model="dateDraft.start" type="date" required /></label>
              <label>Конец периода<input v-model="dateDraft.end" type="date" required /></label>
              <div
                ><button type="button" class="dash-outline" @click="resetDates">Сегодня</button>
                <button class="dash-primary" type="submit">Применить</button></div
              >
            </form>
          </q-menu>
        </button>
        <label class="dash-branch">
          <q-icon name="storefront" size="18px" />
          <select
            :value="filters.branch"
            aria-label="Филиал"
            @change="changeBranch($event.target.value)"
          >
            <option value="">Все филиалы</option>
            <option v-for="branch in overview?.branches || []" :key="branch" :value="branch">{{
              branch
            }}</option>
          </select>
        </label>
      </div>
    </header>

    <p v-if="pageError" class="dash-error dash-card" role="alert"
      >{{ pageError }}
      <button class="dash-outline" type="button" @click="reload">Повторить</button></p
    >
    <p v-if="!overview && !pageError" class="dash-card dash-empty" role="status"
      >Загружаем дашборд…</p
    >

    <template v-if="overview && view === 'summary'">
      <section class="dash-kpis" aria-label="Показатели автосервиса">
        <button
          v-for="tile in summaryTiles"
          :key="tile.key"
          type="button"
          class="dash-card dash-kpi"
          @click="openMetric(tile.key)"
        >
          <span class="dash-icon"><q-icon :name="tile.icon" size="24px" /></span>
          <span class="dash-kpi-text">
            <span>{{ tile.title }}</span>
            <strong v-if="tile.value !== null">{{
              tile.key === 'payments' ? money(tile.value) : tile.value
            }}</strong>
            <strong v-else class="dash-na">{{ tile.description }}</strong>
            <small v-if="tile.note">{{ tile.note }}</small>
          </span>
        </button>
      </section>

      <div class="dash-middle">
        <section class="dash-card">
          <h2>Требуют внимания</h2>
          <div class="dash-attention">
            <button
              v-for="[key, label, icon] in queues"
              :key="key"
              type="button"
              class="dash-attention-row"
              @click="openQueue(key)"
            >
              <span class="dash-icon dash-icon--small"><q-icon :name="icon" size="18px" /></span>
              <span>{{ label }}</span
              ><strong>{{ overview.attention[key] ?? queueUnavailable(key) }}</strong>
              <q-icon name="chevron_right" size="19px" />
            </button>
          </div>
        </section>

        <section class="dash-card dash-workload">
          <div class="dash-section-title"
            ><h2>Загрузка мастеров</h2>
            <RouterLink v-if="auth.canAccess('schedule')" class="dash-link" :to="scheduleRoute">
              Открыть расписание <q-icon name="chevron_right" size="18px" />
            </RouterLink>
          </div>
          <WorkloadChart :bars="overview.capacity" />
        </section>
      </div>

      <div class="dash-bottom">
        <section class="dash-card">
          <h2>Ремонт и выдача</h2>
          <div class="dash-mini">
            <button
              v-for="[key, label, icon] in repairs"
              :key="key"
              type="button"
              @click="openMetric(key)"
            >
              <q-icon :name="icon" size="21px" /><span>{{ label }}</span
              ><strong>{{ overview.totals[key] ?? '—' }}</strong>
            </button>
          </div>
          <p class="dash-muted">Данные CRM · {{ format(overview.now) }}</p>
          <p class="dash-muted">Альфа-Авто 6 · {{ accountingStatus }}</p>
        </section>
        <section class="dash-card">
          <h2>Обращения</h2>
          <div class="dash-mini">
            <button
              v-for="[key, label, icon] in channels"
              :key="key"
              type="button"
              @click="openMetric(key)"
            >
              <q-icon :name="icon" size="21px" /><span>{{ label }}</span>
              <strong v-if="overview.totals[key] !== null">{{ overview.totals[key] }}</strong>
              <small v-else>{{ sourceLabel[overview.sources[key].status] || 'Нет данных' }}</small>
              <small v-if="overview.sources[key].updated_at && overview.sources[key].stale">{{
                format(overview.sources[key].updated_at)
              }}</small>
            </button>
          </div>
        </section>
        <section class="dash-card">
          <h2>Филиалы</h2>
          <table class="dash-branches">
            <thead
              ><tr><th>Филиал</th><th>Визиты</th><th>Оплачено</th></tr></thead
            >
            <tbody
              ><tr v-for="row in overview.branch_rows" :key="row.branch">
                <th scope="row"
                  ><button type="button" class="dash-link" @click="changeBranch(row.branch)">{{
                    row.branch
                  }}</button></th
                >
                <td>{{ row.visits ?? '—' }}</td
                ><td>{{ row.paid === null ? '—' : money(row.paid) }}</td>
              </tr></tbody
            >
          </table>
          <p v-if="!overview.branch_rows.length" class="dash-empty">Нет доступных филиалов</p>
        </section>
      </div>
    </template>

    <template v-if="overview && view === 'journey'">
      <div v-if="queue" class="dash-crumb">
        <button class="dash-link" type="button" @click="navigate({ view: 'journey' })"
          >Путь клиента</button
        >
        <q-icon name="chevron_right" size="16px" /> Требуют внимания
      </div>
      <section v-if="!queue" class="dash-kpis dash-kpis--journey" aria-label="Этапы пути клиента">
        <button
          v-for="[key, label, icon] in stages"
          :key="key"
          type="button"
          class="dash-card dash-kpi"
          :aria-pressed="stage === key"
          @click="navigate({ view: 'journey', stage: stage === key ? '' : key })"
        >
          <span class="dash-icon"><q-icon :name="icon" size="24px" /></span>
          <span class="dash-kpi-text"
            ><span>{{ label }}</span
            ><strong>{{ overview.funnel[key] }}</strong></span
          >
        </button>
      </section>
      <div class="dash-journey-grid" :class="{ 'dash-journey-grid--queue': queue }">
        <section class="dash-card dash-journey-list">
          <h2>{{ queue ? 'Требуют внимания' : 'Клиенты в работе' }}</h2>
          <div v-if="queue" class="dash-queue-tab" aria-label="Очереди">
            <button
              v-for="[key, label, icon] in queues"
              :key="key"
              type="button"
              :aria-pressed="queue === key"
              @click="openQueue(key)"
            >
              <q-icon :name="icon" size="18px" /><span>{{ label }}</span>
              <strong>{{ overview.attention[key] ?? '—' }}</strong>
            </button>
          </div>
          <label class="dash-search">
            <q-icon name="search" size="21px" />
            <input
              v-model="search"
              type="search"
              placeholder="Имя, номер или авто"
              aria-label="Поиск клиента или заказа"
            />
          </label>
          <nav v-if="!queue" class="dash-tabs dash-modes" aria-label="Фильтр обращений">
            <button
              v-for="[key, label] in modes"
              :key="key"
              type="button"
              :aria-pressed="mode === key"
              @click="navigate({ view: 'journey', mode: key, stage })"
              >{{ label }}</button
            >
          </nav>
          <div class="dash-table-header"
            ><span>Клиент</span><span>Этап</span><span>Следующее действие</span
            ><span>Ответственный</span></div
          >
          <ul class="dash-journey-rows">
            <li
              v-for="row in rows"
              :key="row.item_key || row.key"
              :class="{ 'dash-row--selected': current?.key === row.key }"
            >
              <button
                type="button"
                class="dash-row"
                :aria-label="`Открыть обращение: ${row.client}`"
                @click="choose(row, true)"
              >
                <span
                  ><strong>{{ row.client }}</strong
                  ><small>{{
                    [row.vehicle || row.plate, row.branch].filter(Boolean).join(' · ')
                  }}</small></span
                >
                <span
                  ><span class="dash-badge">{{ row.status || stageName(row.stage) }}</span></span
                >
                <span
                  >{{ row.action || '—' }}<small v-if="row.due_at">{{ format(row.due_at) }}</small
                  ><small v-if="row.overdue" class="dash-overdue">Просрочено</small></span
                >
                <span>{{ row.responsible || '—' }}</span>
                <q-icon name="chevron_right" size="17px" />
              </button>
              <button
                v-if="queue && canAssign && row.open"
                type="button"
                class="dash-outline dash-row-assign"
                @click="startAction(row)"
                >Назначить действие</button
              >
            </li>
          </ul>
          <p v-if="!rows.length" class="dash-empty">{{
            listBusy
              ? 'Загружаем обращения…'
              : queue && overview.attention[queue] === null
                ? queueUnavailable(queue)
                : 'Обращения не найдены'
          }}</p>
          <button
            v-if="rows.length < listTotal"
            type="button"
            class="dash-outline"
            :disabled="listBusy"
            @click="loadList(true)"
            >Показать ещё</button
          >
        </section>

        <aside v-if="queue && actionTarget && !actionDialog" class="dash-card dash-desktop-side">
          <JourneyAction
            :draft="actionDraft"
            :employees="employees"
            :name="actionTarget.client"
            :saving="mutationBusy"
            :error="mutationError"
            @save="saveAction"
          />
        </aside>
        <aside v-else class="dash-card dash-desktop-side">
          <CustomerJourney
            v-if="current"
            :customer="current"
            :timezone="timezone"
            :can-assign="canAssign"
            @expand="drawer = true"
            @assign="startAction(current)"
          />
          <p v-else class="dash-empty">Выберите обращение</p>
        </aside>
      </div>
    </template>

    <q-dialog
      v-model="drawer"
      position="right"
      full-height
      :maximized="$q.screen.width <= 660"
      @hide="onDrawerClosed"
    >
      <div class="dash-page dash-drawer" role="region" aria-label="Карточка клиента">
        <div class="dash-dialog-top"
          ><button class="dash-link" type="button" @click="drawer = false"
            ><q-icon name="arrow_back" size="18px" /> К списку</button
          >
          <button
            class="dash-icon-button"
            type="button"
            aria-label="Закрыть карточку"
            @click="drawer = false"
            ><q-icon name="close" size="22px"
          /></button>
        </div>
        <CustomerJourney
          :customer="current"
          :timezone="timezone"
          expanded
          :can-assign="canAssign"
          :can-merge="auth.isOwner"
          @assign="startAction(current, true)"
          @merge="openMerge"
          @milestone="startMilestone"
        />
      </div>
    </q-dialog>
    <q-dialog v-model="actionDialog" @hide="onToolClosed">
      <div class="dash-page dash-popover" role="region" aria-label="Назначение действия">
        <button
          class="dash-icon-button dash-dialog-close"
          type="button"
          aria-label="Закрыть назначение"
          @click="actionDialog = false"
          ><q-icon name="close" size="22px"
        /></button>
        <JourneyAction
          v-if="actionTarget"
          :draft="actionDraft"
          :employees="employees"
          :name="actionTarget.client"
          :saving="mutationBusy"
          :error="mutationError"
          @save="saveAction"
        />
      </div>
    </q-dialog>
    <q-dialog v-model="promiseDialog" @hide="onToolClosed">
      <div class="dash-page dash-popover">
        <form class="dash-action-form" @submit.prevent="saveMilestone('promise')">
          <h2>Срок выдачи</h2>
          <label class="dash-field"
            >Дата и время<input v-model="promiseDue" type="datetime-local" required
          /></label>
          <p v-if="mutationError" class="dash-error" role="alert">{{ mutationError }}</p>
          <button class="dash-primary" type="submit" :disabled="mutationBusy">Сохранить</button>
        </form>
      </div>
    </q-dialog>
    <q-dialog v-model="mergeDialog" @hide="onToolClosed">
      <div class="dash-page dash-popover">
        <h2>Привязать событие</h2>
        <label class="dash-field"
          >Клиент, телефон или заказ<input v-model="mergeQuery" type="search"
        /></label>
        <button class="dash-outline" type="button" @click="searchMerge">Найти</button>
        <p v-if="mutationError" class="dash-error" role="alert">{{ mutationError }}</p>
        <ul class="dash-plain-list">
          <li v-for="item in mergeRows" :key="item.key">
            <span
              >{{ item.client }} ·
              {{
                item.order_number
                  ? `Заказ №${item.order_number}`
                  : item.key.startsWith('call:')
                    ? 'Звонок'
                    : 'Авито'
              }}
              · {{ format(item.last_at) }}</span
            >
            <button
              class="dash-outline"
              type="button"
              :disabled="mutationBusy"
              @click="saveMerge(item)"
              >Связать</button
            >
          </li>
        </ul>
      </div>
    </q-dialog>
    <q-dialog
      v-model="metricDialog"
      position="right"
      full-height
      :maximized="$q.screen.width <= 660"
    >
      <div class="dash-page dash-drawer" role="region" aria-label="Детализация показателя">
        <div class="dash-section-title"
          ><h2>{{ metricNames[metric] }}</h2>
          <button
            class="dash-icon-button"
            type="button"
            aria-label="Закрыть детализацию"
            @click="metricDialog = false"
            ><q-icon name="close" size="22px"
          /></button>
        </div>
        <p class="dash-muted">{{ metricPeriod }} · {{ filters.branch || 'Все филиалы' }}</p>
        <template v-if="metric === 'payments'">
          <p v-if="overview?.totals.orders_amount != null" class="dash-muted"
            >Сумма созданных заказов за период · {{ money(overview.totals.orders_amount) }}</p
          >
          <p v-if="metricSource?.status !== 'available'" class="dash-muted">{{
            sourceLabel[metricSource?.status] || ''
          }}</p>
          <label v-if="auth.isOwner" class="dash-field"
            >Импорт журнала оплат из Альфа-Авто
            <input
              type="file"
              accept=".json,application/json"
              :disabled="metricBusy"
              @change="importPayments"
            />
          </label>
        </template>
        <RouterLink
          v-if="metric === 'visits' && auth.canAccess('schedule')"
          class="dash-link"
          :to="scheduleRoute"
          >Перейти в расписание</RouterLink
        >
        <p v-if="metricError" class="dash-error" role="alert">{{ metricError }}</p>
        <ul class="dash-plain-list">
          <li v-for="item in metricRows" :key="item.id ?? item.key">
            <div
              ><strong>{{ item.title || item.client }}</strong>
              <small>{{
                [item.branch, format(item.at), item.status, item.arrived ? 'Приехал' : '']
                  .filter(Boolean)
                  .join(' · ')
              }}</small>
              <small v-if="item.text">{{ item.text }}</small>
            </div>
            <strong v-if="item.amount != null">{{ money(item.amount) }}</strong>
            <button
              v-if="item.case || item.key"
              type="button"
              class="dash-outline"
              @click="openMetricCase(item.case || item.key)"
              >Открыть</button
            >
            <RouterLink
              v-else-if="item.order_id"
              class="dash-outline"
              :to="{ name: 'crm', query: { order: item.order_id } }"
              >Заказ</RouterLink
            >
          </li>
        </ul>
        <p v-if="!metricRows.length && !metricError" class="dash-empty">{{
          metricBusy ? 'Загружаем…' : 'Записей за выбранный период нет'
        }}</p>
        <button
          v-if="metricRows.length < metricTotal"
          type="button"
          class="dash-outline"
          :disabled="metricBusy"
          @click="loadMetric(true)"
          >Показать ещё</button
        >
      </div>
    </q-dialog>
    <p v-if="notice" class="dash-notice" role="status">{{ notice }}</p>
  </main>
</template>

<script setup>
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQuasar } from 'quasar'
import { dashboardApi } from '@/api/dashboard.js'
import { useAuthStore } from '@/stores/auth.js'
import WorkloadChart from '@/components/dashboard/WorkloadChart.vue'
import CustomerJourney from '@/components/dashboard/CustomerJourney.vue'
import JourneyAction from '@/components/dashboard/JourneyAction.vue'
import {
  asServiceInput,
  dateTime,
  displayError,
  money,
  queues,
  serviceTime,
  sourceLabel,
  stageName,
  stages
} from '@/components/dashboard/labels.js'
import '@/css/dashboard.css'

const route = useRoute()
const router = useRouter()
const $q = useQuasar()
const auth = useAuthStore()
const overview = ref(null)
const pageError = ref('')
const notice = ref('')
const view = computed(() => (route.query.view === 'journey' ? 'journey' : 'summary'))
const queue = computed(() =>
  queues.some(([key]) => key === route.query.queue) ? route.query.queue : ''
)
const stage = computed(() =>
  stages.some(([key]) => key === route.query.stage) ? route.query.stage : ''
)
const modes = [
  ['all', 'Все клиенты'],
  ['attention', 'Требуют внимания'],
  ['no_action', 'Нет следующего действия']
]
const mode = computed(() =>
  modes.some(([key]) => key === route.query.mode) ? route.query.mode : 'all'
)
const optional = key => (typeof route.query[key] === 'string' ? route.query[key] : '')
const filters = computed(() => ({
  start: optional('start'),
  end: optional('end'),
  branch: optional('branch')
}))
const timezone = computed(() => overview.value?.timezone || 'Europe/Moscow')
const format = value => dateTime(value, timezone.value)
const prettyDate = value =>
  value
    ? new Intl.DateTimeFormat('ru-RU', {
        day: 'numeric',
        month: 'long',
        timeZone: 'UTC'
      }).format(new Date(`${value}T00:00:00Z`))
    : ''
const periodLabel = computed(() => {
  if (!overview.value) return 'Сегодня'
  const { start, end, today } = overview.value
  return start !== end
    ? `${prettyDate(start)} — ${prettyDate(end)}`
    : start === today
      ? `Сегодня, ${prettyDate(start)}`
      : prettyDate(start)
})
const scheduleRoute = computed(() => ({
  name: 'schedule',
  query: {
    date: overview.value?.start,
    branch: filters.value.branch || undefined,
    mechanics:
      filters.value.branch || !auth.isOwner ? overview.value?.mechanic_ids.join(',') : undefined
  }
}))
const repairs = [
  ['working', 'В работе', 'build'],
  ['approval', 'На согласовании', 'schedule'],
  ['ready', 'Готовы к выдаче', 'check_circle_outline']
]
const channels = [
  ['avito', 'Авито', 'chat_bubble_outline'],
  ['calls', 'Звонки', 'headset_mic']
]
const metricNames = {
  payments: 'Фактические оплаты',
  visits: 'Записи на визит',
  working: 'Машины в работе',
  delivery: 'Просроченная выдача',
  approval: 'На согласовании',
  ready: 'Готовы к выдаче',
  avito: 'Входящие сообщения Авито',
  calls: 'Входящие звонки'
}
const accountingStatus = computed(() =>
  overview.value?.sources.payments.updated_at
    ? `Оплаты обновлены ${format(overview.value.sources.payments.updated_at)}`
    : 'Не подключено'
)
const summaryTiles = computed(() => {
  const { totals, sources, now } = overview.value
  const stamp = `На ${format(now)}`
  return [
    {
      key: 'payments',
      title: 'Оплачено',
      icon: 'payments',
      value: totals.paid,
      description: sourceLabel[sources.payments.status],
      note: sources.payments.updated_at ? `Альфа-Авто · ${format(sources.payments.updated_at)}` : ''
    },
    {
      key: 'visits',
      title:
        overview.value.start === overview.value.today && overview.value.start === overview.value.end
          ? 'Визиты сегодня'
          : 'Визиты за период',
      icon: 'calendar_today',
      value: totals.visits,
      description: 'Нет доступа'
    },
    {
      key: 'working',
      title: 'Машин в работе',
      icon: 'directions_car',
      value: totals.working,
      description: 'Нет доступа',
      note: stamp
    },
    {
      key: 'delivery',
      title: 'Выдача просрочена',
      icon: 'warning_amber',
      value: totals.delivery,
      description: 'Нет доступа',
      note: stamp
    }
  ]
})
const queueUnavailable = key =>
  sourceLabel[overview.value?.sources[key === 'callbacks' ? 'calls' : key]?.status] || 'Нет доступа'
const canAssign = computed(() => auth.canAccess('tasks') && auth.canManageTasks)
const periodOpen = ref(false)
const dateDraft = reactive({ start: '', end: '' })
const search = ref('')
const rows = ref([])
const listBusy = ref(false)
const listTotal = ref(0)
const current = ref(null)
const drawer = ref(false)
const actionDialog = ref(false)
const promiseDialog = ref(false)
const mergeDialog = ref(false)
const metricDialog = ref(false)
const promiseDue = ref('')
const mergeQuery = ref('')
const mergeRows = ref([])
const actionTarget = ref(null)
const actionDraft = reactive({ kind: 'callback', assignee: '', due: '' })
const employees = ref([])
const mutationError = ref('')
const mutationBusy = ref(false)
const metric = ref('')
const metricRows = ref([])
const metricTotal = ref(0)
const metricSource = ref(null)
const metricBusy = ref(false)
const metricError = ref('')
const metricPeriod = computed(() =>
  ['working', 'delivery', 'approval', 'ready'].includes(metric.value)
    ? `На ${format(overview.value?.now)}`
    : periodLabel.value
)
let summaryRun = 0
let listRun = 0
let currentRun = 0
let metricRun = 0
let searchTimer
let operationKey = ''
let nextTool = null
let returnToCard = false
function showTool(dialog) {
  if (drawer.value) {
    nextTool = dialog
    drawer.value = false
    returnToCard = true
  } else dialog.value = true
}
function onDrawerClosed() {
  const dialog = nextTool
  nextTool = null
  if (dialog) dialog.value = true
}
function onToolClosed() {
  if (returnToCard && current.value) drawer.value = true
  returnToCard = false
}

function navigate({
  view: nextView = view.value,
  queue: nextQueue,
  stage: nextStage,
  mode: nextMode,
  ...changes
}) {
  return router.replace({
    name: 'dashboard',
    query: {
      ...filters.value,
      ...changes,
      view: nextView === 'journey' ? nextView : undefined,
      queue: nextQueue || undefined,
      stage: nextStage || undefined,
      mode: nextMode === 'all' ? undefined : nextMode
    }
  })
}
function changeBranch(branch) {
  return navigate({
    view: view.value,
    queue: queue.value,
    stage: stage.value,
    mode: mode.value,
    branch
  })
}
function applyDates() {
  periodOpen.value = false
  navigate({
    view: view.value,
    queue: queue.value,
    stage: stage.value,
    mode: mode.value,
    ...dateDraft
  })
}
function resetDates() {
  Object.assign(dateDraft, { start: '', end: '' })
  applyDates()
}
function openQueue(key) {
  actionTarget.value = null
  navigate({ view: 'journey', queue: key })
}
async function reload() {
  const run = ++summaryRun
  pageError.value = ''
  try {
    const data = await dashboardApi.summary(filters.value)
    if (run !== summaryRun) return
    overview.value = data
    Object.assign(dateDraft, { start: data.start, end: data.end })
  } catch (error) {
    if (run !== summaryRun) return
    overview.value = null
    pageError.value = displayError(error)
  }
}
async function loadList(append = false) {
  if (view.value !== 'journey') return
  const run = ++listRun
  listBusy.value = true
  try {
    const data = await dashboardApi.list({
      ...filters.value,
      queue: queue.value,
      stage: stage.value,
      mode: mode.value,
      query: search.value.trim(),
      offset: append ? rows.value.length : 0
    })
    if (run !== listRun) return
    rows.value = append ? [...rows.value, ...data.items] : data.items
    listTotal.value = data.total
    if (!drawer.value && !rows.value.some(row => row.key === current.value?.key)) {
      if (rows.value.length && $q.screen.width > 960) await choose(rows.value[0])
      else current.value = null
    }
  } catch (error) {
    if (run === listRun) pageError.value = displayError(error)
  } finally {
    if (run === listRun) listBusy.value = false
  }
}
async function choose(row, openOnMobile = false) {
  const run = ++currentRun
  try {
    const data = await dashboardApi.detail(row.key, {
      ...filters.value,
      call_id: row.source_type === 'call' ? row.source_ref : undefined
    })
    if (run !== currentRun) return
    current.value = data
    if (openOnMobile && $q.screen.width <= 960) drawer.value = true
  } catch (error) {
    if (run === currentRun) pageError.value = displayError(error)
  }
}
function openMetric(key) {
  metric.value = key
  metricRows.value = []
  metricSource.value = null
  metricTotal.value = 0
  metricDialog.value = true
  loadMetric()
}
async function loadMetric(append = false) {
  const run = ++metricRun
  metricError.value = ''
  metricBusy.value = true
  try {
    const data = await dashboardApi.metric(metric.value, {
      ...filters.value,
      offset: append ? metricRows.value.length : 0
    })
    if (run !== metricRun) return
    metricRows.value = append ? [...metricRows.value, ...data.items] : data.items
    metricTotal.value = data.total
    metricSource.value = data.source
  } catch (error) {
    if (run === metricRun) metricError.value = displayError(error)
  } finally {
    if (run === metricRun) metricBusy.value = false
  }
}
async function openMetricCase(key) {
  metricDialog.value = false
  await choose({ key })
  if (current.value?.key === key) drawer.value = true
}
async function startAction(row, forceModal = false) {
  actionTarget.value = row
  mutationError.value = ''
  employees.value = []
  operationKey = crypto.randomUUID()
  Object.assign(actionDraft, { kind: 'callback', assignee: '', due: '' })
  if (forceModal || !queue.value || $q.screen.width <= 960) showTool(actionDialog)
  try {
    const staff = await dashboardApi.staff({ ...filters.value, branch: row.branch })
    if (actionTarget.value?.key !== row.key) return
    employees.value = staff
    actionDraft.assignee = staff.some(person => person.id === row.responsible_id)
      ? row.responsible_id
      : ''
  } catch (error) {
    mutationError.value = displayError(error)
  }
}
async function saveAction() {
  const due = serviceTime(actionDraft.due, timezone.value)
  if (!due || !actionTarget.value) {
    mutationError.value = 'Укажите дату и время по часовому поясу сервиса.'
    return
  }
  const key = actionTarget.value.key
  await mutate(async () => {
    await dashboardApi.action(
      key,
      {
        kind: actionDraft.kind,
        assignee_id: actionDraft.assignee,
        due_at: due,
        operation_key: operationKey
      },
      filters.value
    )
    actionDialog.value = false
    actionTarget.value = null
    notice.value = 'Действие сохранено в задачнике'
    await Promise.all([choose({ key }), reload(), loadList()])
  })
}
async function mutate(fn) {
  if (mutationBusy.value) return
  mutationBusy.value = true
  mutationError.value = ''
  try {
    await fn()
  } catch (error) {
    mutationError.value = displayError(error)
  } finally {
    mutationBusy.value = false
  }
}
function startMilestone(kind) {
  if (kind === 'promise') {
    promiseDue.value = asServiceInput(current.value.promised_at, timezone.value)
    mutationError.value = ''
    showTool(promiseDialog)
  } else saveMilestone(kind)
}
async function saveMilestone(kind) {
  await mutate(async () => {
    const key = current.value.key
    const promised_at = kind === 'promise' ? serviceTime(promiseDue.value, timezone.value) : null
    if (kind === 'promise' && !promised_at) {
      mutationError.value = 'Укажите корректные дату и время.'
      return
    }
    await dashboardApi.milestone(key, { kind, promised_at }, filters.value)
    promiseDialog.value = false
    notice.value = {
      arrival: 'Приезд отмечен',
      promise: 'Срок выдачи сохранён',
      handover: 'Выдача отмечена'
    }[kind]
    await Promise.all([choose({ key }), reload(), loadList()])
  })
  if (mutationError.value && kind !== 'promise') notice.value = mutationError.value
}
function openMerge() {
  showTool(mergeDialog)
  mergeQuery.value = current.value.phone || ''
  mergeRows.value = []
  mutationError.value = ''
  searchMerge()
}
async function searchMerge() {
  const key = current.value?.key
  if (!key) return
  await mutate(async () => {
    const data = await dashboardApi.list({
      branch: current.value.branch,
      query: mergeQuery.value,
      limit: 50,
      link_to: key
    })
    mergeRows.value = data.items
  })
}
async function saveMerge(item) {
  await mutate(async () => {
    const result = await dashboardApi.merge(current.value.key, { source: item.key }, filters.value)
    mergeDialog.value = false
    notice.value = 'События связаны'
    await Promise.all([choose({ key: result.key }), reload(), loadList()])
  })
}
async function importPayments(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file) return
  metricBusy.value = true
  metricError.value = ''
  try {
    await dashboardApi.importPayments(JSON.parse(await file.text()))
    notice.value = 'Журнал оплат загружен'
    await Promise.all([reload(), loadMetric()])
  } catch (error) {
    metricError.value = displayError(error)
  } finally {
    metricBusy.value = false
  }
}
watch(
  () => [filters.value.start, filters.value.end, filters.value.branch].join('|'),
  () => {
    currentRun++
    current.value = null
    actionTarget.value = null
    reload()
  },
  { immediate: true }
)
watch(
  () =>
    [
      view.value,
      filters.value.start,
      filters.value.end,
      filters.value.branch,
      queue.value,
      stage.value,
      mode.value
    ].join('|'),
  () => {
    listRun++
    rows.value = []
    listTotal.value = 0
    loadList()
  },
  { immediate: true }
)
watch(search, () => {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(() => loadList(), 220)
})
watch(
  () => route.query.case,
  key => {
    if (typeof key === 'string' && /^(order|call|avito):[1-9]\d*$/.test(key))
      choose({ key }).then(() => {
        if (current.value) drawer.value = true
      })
  },
  { immediate: true }
)
onBeforeUnmount(() => clearTimeout(searchTimer))
</script>
