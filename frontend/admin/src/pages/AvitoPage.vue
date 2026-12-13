<template>
  <div class="avito-page">
    <AdminHeader title="Авито" gap="12px">
      <template v-if="auth.isOwner" #trailing>
        <BaseButton color="blue2" size="sm" @click="openDrawer('profiles')"
          >Профили Авито</BaseButton
        >
      </template>
    </AdminHeader>
    <BaseButton
      class="mobile-filters"
      color="blue2"
      size="sm"
      :aria-expanded="filtersOpen"
      @click="filtersOpen = !filtersOpen"
      >Фильтры</BaseButton
    >
    <div class="filters" :class="{ 'filters--open': filtersOpen }">
      <BaseSelect
        v-model="filters.profile_id"
        :options="profileOptions"
        placeholder="Профили Авито"
        block
      />
      <BaseSelect
        v-model="filters.branch"
        :options="branchOptions"
        placeholder="Все филиалы"
        block
      />
      <BaseSelect
        v-model="filters.status"
        :options="statusOptions"
        placeholder="Все диалоги"
        block
      />
    </div>

    <p v-if="pageError" class="error" role="alert">{{ pageError }}</p>

    <div class="inbox" :class="{ 'inbox--chat': mobileChat }">
      <section class="pane journal" aria-label="Диалоги Авито">
        <BaseField v-model="filters.query" placeholder="Поиск по диалогам" block>
          <template #prepend><q-icon name="search" size="21px" /></template>
        </BaseField>
        <BaseTabs v-model="tab" :options="tabs" />
        <p v-if="loading && !rows.length" class="empty" role="status">Загружаем диалоги…</p>
        <p v-else-if="!rows.length" class="empty">{{
          profiles.length
            ? 'Диалоги не найдены'
            : 'Добавьте профиль Авито, чтобы загрузить переписку.'
        }}</p>
        <div class="rows">
          <button
            v-for="row in rows"
            :key="row.id"
            type="button"
            class="row"
            :class="{ selected: row.id === selectedId }"
            :aria-pressed="row.id === selectedId"
            @click="choose(row.id)"
          >
            <span class="avatar" aria-hidden="true">{{ initial(row) }}</span>
            <span class="row-content">
              <strong>{{ row.participant }}</strong>
              <span class="preview">{{ row.last_text || row.item_title }}</span>
              <small v-if="row.branch" class="muted">{{ row.branch }}</small>
            </span>
            <span class="row-meta">
              <time v-if="row.last_at" :datetime="row.last_at">{{ listTime(row.last_at) }}</time>
              <span class="badge">{{ statusLabel(row) }}</span>
              <span v-if="row.unread" class="unread" aria-label="Непрочитанный" />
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

      <section class="pane thread" aria-label="Переписка">
        <BaseButton
          class="mobile-back"
          text
          color="blue1"
          icon="arrow_back"
          size="sm"
          @click="mobileChat = false"
          >К диалогам</BaseButton
        >
        <p v-if="loadingChat" class="empty" role="status">Загружаем переписку…</p>
        <p v-else-if="!chat" class="empty">Выберите диалог</p>
        <template v-else>
          <header class="thread-header">
            <span class="avatar large" aria-hidden="true">{{ initial(chat) }}</span>
            <div class="identity">
              <h2>{{ chat.participant }}</h2>
              <p v-if="chat.item_title">Объявление: {{ chat.item_title }}</p>
              <p class="muted"
                >{{ chat.profile_name
                }}<template v-if="chat.operator"> · {{ chat.operator }}</template></p
              >
            </div>
            <div class="actions">
              <BaseButton v-if="canCrm && !chat.client" color="blue2" size="sm" @click="openLink"
                >Привязать клиента</BaseButton
              >
              <BaseButton
                v-if="chat.status !== 'operator' || chat.operator_id !== Number(auth.user?.id)"
                color="blue1"
                size="sm"
                :disable="busy"
                @click="changeState('take')"
                >Взять диалог</BaseButton
              >
              <BaseButton
                v-if="chat.status === 'operator' && chat.bot_enabled"
                color="blue2"
                size="sm"
                :disable="busy"
                @click="changeState('resume')"
                >Возобновить автоответы</BaseButton
              >
            </div>
          </header>
          <div class="thread-context">
            <BaseSelect
              v-if="chat.branches.length > 1 || !chat.branch"
              :model-value="chat.branch"
              :options="chatBranchOptions"
              placeholder="Выберите филиал"
              :disable="chat.order_linked"
              @update:model-value="setBranch"
            />
            <span v-else class="muted">{{ chat.branch }}</span>
            <template v-if="canCrm && chat.client">
              <BaseButton text color="blue1" size="sm" @click="openDrawer('client')">{{
                chat.client.name
              }}</BaseButton>
              <BaseButton v-if="chat.order" text color="blue1" size="sm" @click="showOrder"
                >Заказ №{{ chat.order.number }}</BaseButton
              >
              <template v-if="chat.client">
                <BaseButton
                  v-if="canBook"
                  color="blue2"
                  size="sm"
                  :disable="!chat.branch || chat.booking_mechanic_ids?.length === 0"
                  @click="openBooking"
                  >{{ chat.order ? 'Новая запись' : 'Записать в сервис' }}</BaseButton
                >
                <span
                  v-if="canBook && chat.branch && chat.booking_mechanic_ids?.length === 0"
                  class="muted"
                >
                  Назначьте мастеров филиалу в профиле Авито
                </span>
                <BaseButton
                  v-if="chat.orders.length"
                  text
                  color="blue1"
                  size="sm"
                  @click="openDrawer('order')"
                  >Связать с заказом</BaseButton
                >
              </template>
            </template>
          </div>
          <div class="divider"
            ><span>{{ botLabel }}</span></div
          >

          <div ref="timeline" class="timeline" role="log" aria-label="Сообщения диалога">
            <BaseButton
              v-if="chat.has_older"
              text
              color="blue1"
              size="sm"
              :loading="loadingOlder"
              @click="loadOlder"
              >Предыдущие сообщения</BaseButton
            >
            <p v-if="!chat.messages.length" class="empty">Сообщений пока нет</p>
            <template v-for="(message, index) in chat.messages" :key="message.id">
              <div
                v-if="index === 0 || day(message.sent_at) !== day(chat.messages[index - 1].sent_at)"
                class="divider"
                ><span>{{ day(message.sent_at) }}</span></div
              >
              <article class="bubble" :class="{ outgoing: message.direction === 'outgoing' }">
                <strong v-if="message.direction === 'outgoing'">{{ message.author }}</strong>
                <p>{{ message.text }}</p>
                <footer
                  ><time :datetime="message.sent_at">{{ clock(message.sent_at) }}</time>
                  <span
                    v-if="message.direction === 'outgoing'"
                    :class="{ error: ['failed', 'uncertain'].includes(message.status) }"
                  >
                    {{ delivery[message.status] || message.status }}
                  </span>
                  <BaseButton
                    v-if="message.status === 'failed' && message.origin === 'operator'"
                    text
                    color="blue1"
                    size="sm"
                    :disable="busy"
                    @click="operate(() => avitoApi.retry(chat.id, message.id))"
                    >Повторить</BaseButton
                  >
                </footer>
              </article>
            </template>
          </div>

          <form class="composer" @submit.prevent="send">
            <BaseField v-model="reply" placeholder="Написать сообщение…" block />
            <BaseButton
              color="blue1"
              size="sm"
              type="submit"
              :disable="!reply.trim() || !chat.connected"
              :loading="sending"
              >Отправить</BaseButton
            >
            <p v-if="sendError" class="error" role="alert">{{ sendError }}</p>
            <p v-else-if="!chat.connected" class="muted"
              >Подключите профиль Авито, чтобы отправлять ответы.</p
            >
          </form>
        </template>
      </section>
    </div>

    <BaseModal v-model="drawerOpen" size="drawer" persistent>
      <AvitoProfiles v-if="drawer === 'profiles'" @changed="reloadProfiles" />
      <div v-else class="drawer">
        <h2>{{ drawerTitles[drawer] }}</h2>
        <template v-if="drawer === 'link'">
          <form class="drawer" @submit.prevent="searchClients">
            <BaseField v-model="clientQuery" placeholder="Введите имя или телефон" block />
            <BaseButton color="blue2" type="submit" size="sm" :loading="busy">Найти</BaseButton>
          </form>
          <p v-if="!candidates.length" class="muted"
            >Выберите существующего клиента или создайте карточку.</p
          >
          <div v-for="client in candidates" :key="client.id" class="match">
            <div
              ><strong>{{ client.name }}</strong
              ><p v-if="client.phone" class="muted">{{ client.phone }}</p></div
            >
            <BaseButton color="blue2" size="sm" :disable="busy" @click="linkClient(client.id)"
              >Привязать</BaseButton
            >
          </div>
          <BaseButton color="blue1" size="sm" @click="openNewClient">Создать клиента</BaseButton>
        </template>
        <form v-else-if="drawer === 'new'" class="drawer" @submit.prevent="createClient">
          <BaseField v-model="newClient.name" label="Имя клиента" required block />
          <BaseField v-model="newClient.phone" label="Телефон, если известен" type="tel" block />
          <BaseButton
            color="blue1"
            size="sm"
            type="submit"
            :loading="busy"
            :disable="!newClient.name.trim()"
            >Создать и привязать</BaseButton
          >
        </form>
        <template v-else-if="drawer === 'client' && chat.client">
          <strong>{{ chat.client.name }}</strong>
          <p v-if="chat.client.phone">{{ chat.client.phone }}</p>
          <AvitoHistory :client-id="chat.client.id" />
        </template>
        <form v-else-if="drawer === 'order'" class="drawer" @submit.prevent="linkOrder">
          <BaseSelect
            v-model="orderId"
            :options="orderOptions"
            placeholder="Выберите заказ клиента"
            block
          />
          <BaseButton color="blue1" size="sm" type="submit" :loading="busy" :disable="!orderId"
            >Связать</BaseButton
          >
        </form>
        <p v-if="drawerError" class="error" role="alert">{{ drawerError }}</p>
      </div>
    </BaseModal>

    <OrderModal
      v-model="orderOpen"
      variant="schedule"
      :initial-client="bookingClient"
      :allowed-mechanic-ids="bookingMechanicIds"
      :allowed-master-user-ids="bookingMasterUserIds"
      :saving="busy"
      :save-error="orderError"
      @save="saveBooking"
    />
    <OrderModal v-model="orderViewOpen" mode="view" :order="viewOrder" read-only-view />
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { avitoApi } from '@/api/avito.js'
import { crmApi } from '@/api/index.js'
import { useAuthStore } from '@/stores/auth.js'
import AdminHeader from '@/components/layout/AdminHeader.vue'
import AvitoHistory from '@/components/avito/AvitoHistory.vue'
import AvitoProfiles from '@/components/avito/AvitoProfiles.vue'
import OrderModal from '@/components/crm/OrderModal.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseField from '@/components/ui/BaseField.vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import BaseTabs from '@/components/ui/BaseTabs.vue'

const auth = useAuthStore()
const route = useRoute()
const canCrm = computed(() => auth.canAccess('crm'))
const canBook = computed(() => canCrm.value && auth.canAccess('schedule'))
const tabs = [
  { value: 'all', label: 'Все' },
  { value: 'unread', label: 'Непрочитанные' },
  { value: 'operator', label: 'Нужен оператор' }
]
const statusNames = {
  bot: 'Бот',
  operator: 'У оператора',
  needs_operator: 'Нужен оператор',
  closed: 'Закрыт'
}
const statusOptions = [
  { value: '', label: 'Все диалоги' },
  ...Object.entries(statusNames).map(([value, label]) => ({ value, label }))
]
const delivery = {
  sent: 'Отправлено',
  queued: 'В очереди',
  sending: 'Отправляется',
  failed: 'Авито отклонил отправку',
  uncertain: 'Проверяем доставку',
  cancelled: 'Отменено',
  simulated: 'Демо · без отправки'
}
const drawerTitles = {
  link: 'Привязать клиента',
  new: 'Создать клиента',
  order: 'Связать с заказом',
  client: 'История клиента'
}

const profiles = ref([])
const filters = reactive({ profile_id: '', branch: '', status: '', query: '' })
const tab = ref('all')
const rows = ref([])
const hasMore = ref(false)
const loading = ref(false)
const loadingChat = ref(false)
const loadingOlder = ref(false)
const selectedId = ref(null)
const chat = ref(null)
const filtersOpen = ref(false)
const mobileChat = ref(false)
const timeline = ref(null)
const reply = ref('')
const sending = ref(false)
const busy = ref(false)
const pageError = ref('')
const sendError = ref('')
const drawerError = ref('')
const drawer = ref('')
const drawerOpen = ref(false)
const clientQuery = ref('')
const candidates = ref([])
const newClient = reactive({ name: '', phone: '' })
const orderId = ref('')
const orderOpen = ref(false)
const orderViewOpen = ref(false)
const bookingClient = ref(null)
const bookingMechanicIds = ref(null)
const bookingMasterUserIds = ref(null)
const viewOrder = ref(null)
const orderError = ref('')
const pendingKeys = new Map()
let searchTimer
let pollTimer
let listRun = 0
let chatRun = 0

const profileOptions = computed(() => [
  { value: '', label: 'Все профили Авито' },
  ...profiles.value.map(item => ({ value: item.id, label: item.name }))
])
const branchOptions = computed(() => {
  const relevant = profiles.value.filter(
    profile => !filters.profile_id || profile.id === filters.profile_id
  )
  const branches = [...new Set(relevant.flatMap(profile => profile.branches))]
  return [{ value: '', label: 'Все филиалы' }, ...branches.map(value => ({ value, label: value }))]
})
const chatBranchOptions = computed(() =>
  (chat.value?.branches || []).map(value => ({ value, label: value }))
)
const orderOptions = computed(() =>
  (chat.value?.orders || []).map(order => ({ value: order.id, label: `Заказ №${order.number}` }))
)
const botLabel = computed(() => {
  if (chat.value?.status === 'operator' || chat.value?.status === 'needs_operator')
    return 'Бот на паузе'
  if (chat.value?.status === 'closed') return 'Диалог закрыт'
  return chat.value?.bot_enabled ? 'Автоответы включены' : 'Автоответы выключены'
})

const days = new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'long', year: 'numeric' })
const times = new Intl.DateTimeFormat('ru-RU', { hour: '2-digit', minute: '2-digit' })
const shortDates = new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'short' })
const day = value => days.format(new Date(value))
const clock = value => times.format(new Date(value))
const listTime = value =>
  day(value) === day(Date.now()) ? clock(value) : shortDates.format(new Date(value))
const initial = row => row.participant.trim().charAt(0).toUpperCase()
const statusLabel = row =>
  row.status === 'bot' && !row.bot_enabled ? 'Бот выключен' : statusNames[row.status]
const message = error =>
  error?.data?.message || 'Не удалось выполнить действие. Попробуйте ещё раз.'

async function scrollEnd() {
  await nextTick()
  if (timeline.value) timeline.value.scrollTop = timeline.value.scrollHeight
}
async function reloadProfiles() {
  try {
    profiles.value = await avitoApi.profiles()
    await loadList()
  } catch (error) {
    pageError.value = message(error)
  }
}
async function loadList(append = false, quiet = false) {
  const run = ++listRun
  if (!quiet) {
    loading.value = true
    pageError.value = ''
  }
  try {
    const data = await avitoApi.list({
      ...filters,
      profile_id: filters.profile_id || undefined,
      tab: tab.value,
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
async function choose(id, show = true) {
  const run = ++chatRun
  selectedId.value = id
  if (show) {
    mobileChat.value = true
    filtersOpen.value = false
  }
  loadingChat.value = true
  chat.value = null
  reply.value = ''
  sendError.value = ''
  try {
    const read = await avitoApi.detail(id)
    if (run !== chatRun) return
    chat.value = read
    if (show && read.unread) {
      rows.value = rows.value.map(row => (row.id === id ? { ...row, unread: false } : row))
      void avitoApi.state(id, 'read').catch(() => {})
    }
    await scrollEnd()
  } catch (error) {
    if (run === chatRun) pageError.value = message(error)
  } finally {
    if (run === chatRun) loadingChat.value = false
  }
}
async function refreshChat(id, { move = false } = {}) {
  const next = await avitoApi.detail(id)
  if (id !== selectedId.value || !chat.value) return
  const older = chat.value.has_older && next.has_older
  const first = next.messages[0]?.id
  const extra = first
    ? chat.value.messages.slice(
        0,
        chat.value.messages.findIndex(row => row.id === first)
      )
    : []
  const preserved = extra.length && chat.value.messages.some(row => row.id === first) ? extra : []
  chat.value = {
    ...next,
    messages: [...preserved, ...next.messages],
    has_older: preserved.length ? older : next.has_older
  }
  if (move) await scrollEnd()
}
async function loadOlder() {
  if (!chat.value?.messages.length || loadingOlder.value) return
  const id = chat.value.id
  loadingOlder.value = true
  const previousHeight = timeline.value?.scrollHeight || 0
  try {
    const next = await avitoApi.detail(id, chat.value.messages[0].id)
    if (id !== selectedId.value) return
    const seen = new Set(chat.value.messages.map(item => item.id))
    chat.value.messages = [
      ...next.messages.filter(item => !seen.has(item.id)),
      ...chat.value.messages
    ]
    chat.value.has_older = next.has_older
    await nextTick()
    if (timeline.value) timeline.value.scrollTop += timeline.value.scrollHeight - previousHeight
  } catch (error) {
    pageError.value = message(error)
  } finally {
    loadingOlder.value = false
  }
}
async function operate(action, { refresh = true } = {}) {
  if (busy.value) return
  const id = selectedId.value
  busy.value = true
  drawerError.value = ''
  try {
    const result = await action()
    if (refresh) await Promise.all([loadList(), refreshChat(id)])
    return result
  } catch (error) {
    if (drawerOpen.value) drawerError.value = message(error)
    else pageError.value = message(error)
  } finally {
    busy.value = false
  }
}
async function send() {
  if (sending.value || !chat.value?.connected || !reply.value.trim()) return
  const text = reply.value.trim()
  const id = chat.value.id
  const pending = pendingKeys.get(id)
  const key = pending?.text === text ? pending.key : crypto.randomUUID()
  pendingKeys.set(id, { text, key })
  sending.value = true
  sendError.value = ''
  try {
    await avitoApi.send(id, text, key)
    pendingKeys.delete(id)
    if (selectedId.value === id && reply.value.trim() === text) reply.value = ''
    await Promise.all([loadList(), refreshChat(id, { move: true })])
  } catch (error) {
    if (selectedId.value === id) sendError.value = message(error)
  } finally {
    sending.value = false
  }
}
function changeState(action) {
  return operate(() => avitoApi.state(chat.value.id, action))
}
function setBranch(branch) {
  return operate(() => avitoApi.branch(chat.value.id, branch))
}
function openDrawer(kind) {
  drawer.value = kind
  drawerError.value = ''
  orderId.value = ''
  drawerOpen.value = true
}
function openLink() {
  clientQuery.value = chat.value.participant
  candidates.value = []
  openDrawer('link')
  void searchClients()
}
async function searchClients() {
  const found = await operate(() => avitoApi.clients(clientQuery.value), { refresh: false })
  if (found) candidates.value = found
}
async function linkClient(id) {
  if (await operate(() => avitoApi.linkClient(chat.value.id, id))) drawerOpen.value = false
}
function openNewClient() {
  Object.assign(newClient, { name: chat.value.participant, phone: '' })
  openDrawer('new')
}
async function createClient() {
  if (await operate(() => avitoApi.createClient(chat.value.id, newClient))) drawerOpen.value = false
}
async function linkOrder() {
  if (await operate(() => avitoApi.linkOrder(chat.value.id, orderId.value)))
    drawerOpen.value = false
}
function openBooking() {
  const client = chat.value.client
  bookingMechanicIds.value = chat.value.booking_mechanic_ids
  bookingMasterUserIds.value = chat.value.booking_master_user_ids
  bookingClient.value = {
    clientId: client.id,
    clientName: client.name,
    phone: client.phone,
    status: 'primary',
    source: 'avito'
  }
  orderError.value = ''
  orderOpen.value = true
}
async function saveBooking(payload) {
  if (busy.value) return
  busy.value = true
  orderError.value = ''
  const id = chat.value.id
  try {
    await avitoApi.book(id, { ...payload, previousOrderId: chat.value.order?.id || null })
    orderOpen.value = false
    await Promise.all([loadList(), refreshChat(id, { move: true })])
  } catch (error) {
    orderError.value = message(error)
  } finally {
    busy.value = false
  }
}
async function showOrder() {
  const order = await operate(() => crmApi.getOrder(chat.value.order.id), { refresh: false })
  if (order) {
    viewOrder.value = order
    orderViewOpen.value = true
  }
}
watch(
  () => filters.profile_id,
  () => {
    filters.branch = ''
  }
)
watch(
  [filters, tab],
  () => {
    clearTimeout(searchTimer)
    searchTimer = setTimeout(() => loadList(), 220)
  },
  { deep: true }
)
function openRoute(id) {
  if (typeof id === 'string' && /^\d+$/.test(id)) void choose(Number(id))
}
watch(() => route.query.chat, openRoute)
onMounted(() => {
  openRoute(route.query.chat)
  void reloadProfiles()
  pollTimer = window.setInterval(async () => {
    if (
      document.hidden ||
      loading.value ||
      loadingOlder.value ||
      busy.value ||
      sending.value ||
      drawerOpen.value ||
      orderOpen.value
    )
      return
    const view = timeline.value
    const move = Boolean(view && view.scrollHeight - view.scrollTop - view.clientHeight < 60)
    if (rows.value.length <= 30) void loadList(false, true)
    if (chat.value && !loadingChat.value) {
      try {
        await refreshChat(chat.value.id, { move })
      } catch {
        /* Leave the current thread readable during short outages. */
      }
    }
  }, 6500)
})
onBeforeUnmount(() => {
  ++listRun
  ++chatRun
  clearTimeout(searchTimer)
  clearInterval(pollTimer)
})
</script>

<style scoped>
.avito-page {
  padding: 0 20px 20px;
  color: var(--dvijok-text-primary);
}
.avito-page :deep(.admin-header) {
  padding: 18px 0 14px;
}
.filters {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 15px;
}
.inbox {
  display: grid;
  grid-template-columns: minmax(255px, 1fr) minmax(400px, 2fr);
  gap: 12px;
  min-height: 460px;
  height: calc(100dvh - 135px);
}
.pane {
  background: var(--dvijok-white);
  border-radius: 14px;
  min-height: 0;
  min-width: 0;
  padding: 14px;
}
.journal,
.thread {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.journal :deep(.base-tabs) {
  gap: 2px;
}
.journal :deep(.base-tabs__tab) {
  padding-inline: 5px;
  font-size: 13px;
}
.rows {
  min-height: 0;
  overflow-y: auto;
}
.row {
  display: flex;
  text-align: left;
  align-items: flex-start;
  gap: 10px;
  width: 100%;
  padding: 11px 8px;
  border: 0;
  border-bottom: 1px solid var(--dvijok-choice-active);
  background: transparent;
  color: inherit;
  cursor: pointer;
}
.row.selected {
  border-radius: 9px;
  background: var(--dvijok-choice-active);
}
.row-content {
  flex: 1;
  min-width: 0;
  display: grid;
  gap: 4px;
}
.preview {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.row-meta {
  display: grid;
  justify-items: end;
  gap: 4px;
  font-size: 12px;
}
.avatar {
  display: grid;
  flex: 0 0 34px;
  width: 34px;
  height: 34px;
  place-content: center;
  border-radius: 50%;
  background: var(--dvijok-choice-active);
  color: var(--dvijok-blue-primary);
  font-size: 16px;
  font-weight: 700;
}
.avatar.large {
  flex-basis: 48px;
  width: 48px;
  height: 48px;
  font-size: 23px;
}
.badge,
.divider span {
  border-radius: 18px;
  background: var(--dvijok-choice-active);
  color: var(--dvijok-bg-dark);
  padding: 3px 8px;
  font-size: 12px;
}
.unread {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--dvijok-blue-primary);
}
.muted {
  color: var(--dvijok-text-secondary);
}
.error {
  color: var(--dvijok-danger);
  overflow-wrap: anywhere;
}
.empty {
  padding: 10px;
  color: var(--dvijok-text-secondary);
}
.thread-header,
.thread-context,
.actions,
.match {
  display: flex;
  gap: 8px;
  align-items: center;
  flex-wrap: wrap;
}
.identity {
  min-width: 120px;
  flex: 1;
}
.identity h2,
.drawer h2,
.drawer p,
.identity p {
  margin: 0;
  overflow-wrap: anywhere;
}
.identity h2 {
  font-size: 23px;
  line-height: 1.15;
}
.thread-context {
  padding-inline-start: 4px;
}
.divider {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 4px 0;
}
.divider::before,
.divider::after {
  content: '';
  block-size: 1px;
  background: var(--dvijok-choice-active);
  flex: 1;
}
.timeline {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 12px;
  overflow-y: auto;
  padding: 4px 3px 8px;
}
.bubble {
  align-self: flex-start;
  max-width: min(80%, 540px);
  background: var(--dvijok-choice-active);
  border-radius: 14px 14px 14px 3px;
  padding: 8px 11px;
}
.bubble.outgoing {
  align-self: flex-end;
  background: #d7e5fc;
  border-radius: 14px 14px 3px 14px;
}
.bubble strong {
  font-size: 13px;
  color: var(--dvijok-blue-primary);
}
.bubble p {
  margin: 0;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.bubble footer {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 6px;
  font-size: 11px;
  color: var(--dvijok-text-secondary);
}
.composer {
  border-top: 1px solid var(--dvijok-choice-active);
  padding-top: 10px;
  display: grid;
  align-items: center;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 7px;
}
.composer > p {
  grid-column: 1 / -1;
  margin: 0;
}
.drawer {
  display: grid;
  gap: 12px;
}
.match {
  justify-content: space-between;
  padding: 7px;
  border: 1px solid var(--dvijok-choice-active);
  border-radius: 8px;
}
.mobile-filters,
.mobile-back {
  display: none;
}
@media (max-width: 1000px) {
  .inbox {
    grid-template-columns: minmax(0, 1fr);
  }
  .inbox--chat .journal,
  .inbox:not(.inbox--chat) .thread {
    display: none;
  }
  .mobile-filters,
  .mobile-back {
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
@media (max-width: 767px) {
  .avito-page {
    padding: 0 9px 10px;
  }
  .filters {
    grid-template-columns: minmax(0, 1fr);
  }
  .inbox {
    height: calc(100dvh - 195px);
    min-height: 0;
  }
  .pane {
    padding: 9px;
  }
  .actions {
    width: 100%;
  }
  .bubble {
    max-width: 89%;
  }
  .identity h2 {
    font-size: 20px;
  }
}
</style>
