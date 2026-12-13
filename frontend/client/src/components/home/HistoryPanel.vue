<template>
  <BookingFlow
    v-if="moving"
    :service-id="moving.shopId"
    :service-name="moving.serviceName"
    :reschedule="moving"
    @close="moving = null"
    @complete="refresh"
  />
  <div v-else class="history-panel">
    <p v-if="notice" role="alert"
      >{{ notice }} <button type="button" @click="loadOffers">Обновить</button></p
    >
    <section v-for="o in offers" :key="o.id" class="offer">
      <strong>Дополнительные работы · №{{ o.number }} · Версия {{ o.version }}</strong>
      <p>{{ o.details.description }}</p>
      <p v-for="(line, index) in o.details.lines" :key="index"
        >{{ line.name }} · {{ rub(line.kopecks) }}</p
      >
      <p>Срок ремонта · {{ o.details.deadline }}</p>
      <b>Доплата {{ rub(o.details.total) }}</b>
      <div v-if="o.state === 'pending' && !o.closed" class="q-mt-sm">
        <q-btn no-caps rounded color="primary" :disable="busy" @click="decide(o, 'accepted')"
          >Согласовать</q-btn
        >
        <q-btn flat no-caps :disable="busy" @click="decide(o, 'rejected')">Отказаться</q-btn>
      </div>
      <p v-else
        >{{ states[o.state] || 'Заказ закрыт' }}
        {{ o.decided ? new Date(o.decided).toLocaleString('ru-RU') : '' }}</p
      >
    </section>
    <p v-if="loading">Загружаем историю…</p>
    <button v-else-if="failed" type="button" @click="load">История недоступна. Повторить</button>
    <p v-else-if="!items.length">Пока нет визитов</p>
    <template v-for="(section, index) in sections" :key="sectionKey(section, index)">
      <h2 v-if="section.label" class="history-panel__month">{{ section.label }}</h2>

      <div class="history-panel__list">
        <HistoryCard
          v-for="item in section.items"
          :key="item.id"
          :title="item.title"
          :status="item.status"
          :car-brand="item.carBrand"
          :car-plate="item.carPlate"
          :service-name="item.serviceName"
          :service-address="item.serviceAddress"
          :master="item.master"
          :datetime="item.datetime"
          :amount="item.amount"
          :order-number="item.orderNumber"
          :order-ready="item.orderReady"
          @open-order="onOpenOrder(item)"
        >
          <button
            v-if="item.canReschedule || (item.status === 'cancelled' && item.shopId)"
            type="button"
            class="q-mt-sm text-primary"
            @click="moving = item"
          >
            {{ item.canReschedule ? 'Перенести запись' : 'Записаться снова' }}
          </button>
          <button
            v-if="item.canReschedule"
            type="button"
            class="q-ml-md text-negative"
            :disabled="busy"
            @click="cancel(item)"
            >Отменить запись</button
          >
        </HistoryCard>
      </div>
    </template>
    <button v-if="more && !loading && !failed" type="button" @click="load">Загрузить ещё</button>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { historyApi } from '@/api/index.js'
import HistoryCard from '@/components/home/HistoryCard.vue'

import BookingFlow from '@/components/home/BookingFlow.vue'

import { http } from '@dvijok/shared/api/http.js'
const offers = ref([]),
  busy = ref(false),
  notice = ref('')
const states = { accepted: 'Согласовано', rejected: 'Отказ', superseded: 'Заменено новой версией' }
const rub = k => (k / 100).toLocaleString('ru-RU', { style: 'currency', currency: 'RUB' })
async function loadOffers() {
  notice.value = ''
  try {
    offers.value = await http.get('/network/my/offers')
  } catch {
    notice.value = 'Не удалось загрузить согласования'
  }
}
onMounted(loadOffers)
async function decide(o, choice) {
  if (
    busy.value ||
    !window.confirm(
      (choice === 'accepted' ? 'Согласовать' : 'Отклонить') +
        ' работы на ' +
        rub(o.details.total) +
        '?'
    )
  )
    return
  busy.value = true
  try {
    await http.post('/network/my/offers/' + o.id + '/' + choice, {})
    await loadOffers()
  } catch {
    notice.value = 'Не удалось подтвердить решение. Проверьте актуальную версию.'
  } finally {
    busy.value = false
  }
}
async function cancel(item) {
  if (busy.value) return
  const reason = window.prompt('Отменить запись на ' + item.datetime + '? Укажите причину')?.trim()
  if (!reason) return
  busy.value = true
  try {
    await http.post('/network/my/orders/' + item.id + '/cancel', { reason })
    refresh()
    await loadOffers()
  } catch {
    notice.value = 'Не удалось отменить запись. Обновите историю.'
  } finally {
    busy.value = false
  }
}
const moving = ref(null)
function refresh() {
  moving.value = null
  items.value = []
  more.value = false
  void load()
}
const items = ref([])

const sections = computed(() => {
  const activeItems = []
  const byMonth = new Map()

  for (const item of items.value) {
    if (!['completed', 'cancelled'].includes(item.status)) {
      activeItems.push(item)
      continue
    }

    const label = item.monthLabel || ''
    if (!byMonth.has(label)) byMonth.set(label, [])
    byMonth.get(label).push(item)
  }

  const result = []
  if (activeItems.length) {
    result.push({ label: '', items: activeItems })
  }
  for (const [label, monthItems] of byMonth) {
    result.push({ label, items: monthItems })
  }
  return result
})

function sectionKey(section, index) {
  return section.label || `active-${index}`
}

async function onOpenOrder(item) {
  if (!item.orderReady) return

  const preview = window.open('about:blank', '_blank')
  if (preview) preview.opener = null

  try {
    const response = await historyApi.document(item.id)
    const documentBlob = await response.blob()
    const documentUrl = URL.createObjectURL(documentBlob)

    if (preview) {
      preview.location.replace(documentUrl)
    } else {
      const link = document.createElement('a')
      link.href = documentUrl
      link.target = '_blank'
      link.rel = 'noopener noreferrer'
      link.click()
    }

    window.setTimeout(() => URL.revokeObjectURL(documentUrl), 60_000)
  } catch (error) {
    preview?.close()
    throw error
  }
}

const more = ref(false)
const loading = ref(true)
const failed = ref(false)
async function load() {
  loading.value = true
  failed.value = false
  try {
    const data = await historyApi.list({ offset: items.value.length })
    items.value.push(...(data.items || []))
    more.value = data.more
  } catch {
    failed.value = true
  } finally {
    loading.value = false
  }
}
onMounted(load)
</script>

<style scoped lang="scss">
.offer {
  background: white;
  padding: 18px;
  border-radius: 16px;
  overflow-wrap: anywhere;
  color: #102154;
  margin-bottom: 12px;
}
.history-panel {
  display: flex;
  flex-direction: column;
  gap: 15px;
  padding: 25px 15px;
}

.history-panel__month {
  margin: 0;
  font-weight: 600;
  font-size: 14px;
  line-height: 17px;
  color: var(--dvijok-text-secondary);
  text-transform: uppercase;
}

.history-panel__list {
  display: flex;
  flex-direction: column;
  gap: 15px;
}
</style>
