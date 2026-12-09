<template>
  <div v-if="customer" class="customer">
    <header>
      <div>
        <h2>{{ customer.client }}</h2>
        <p>{{ [customer.vehicle, customer.branch].filter(Boolean).join(' · ') }}</p>
      </div>
      <RouterLink v-if="customer.order_id" class="dash-outline" :to="orderRoute(customer.order_id)">
        Заказ №{{ customer.order_number }}
      </RouterLink>
    </header>
    <div class="next-step">
      <div
        ><small>Текущий статус</small
        ><strong>{{ customer.status || stageName(customer.stage) }}</strong></div
      >
      <div
        ><small>Ответственный</small
        ><strong>{{ customer.responsible || 'Не назначен' }}</strong></div
      >
      <div>
        <small>Следующее действие</small><strong>{{ customer.action || 'Не назначено' }}</strong>
        <span v-if="customer.due_at">{{ time(customer.due_at) }}</span>
      </div>
    </div>

    <nav v-if="expanded" class="dash-tabs" aria-label="Разделы карточки">
      <button
        v-for="section in sections"
        :key="section.key"
        type="button"
        :aria-pressed="tab === section.key"
        @click="tab = section.key"
      >
        {{ section.label }}
      </button>
    </nav>

    <ol v-if="tab === 'history' || !expanded" class="timeline" aria-label="История обращения">
      <li v-for="event in history" :key="event.id">
        <time :datetime="event.at">{{ time(event.at) }}</time>
        <div class="timeline-event">
          <RouterLink v-if="event.ref" :to="eventRoute(event)">{{ event.title }}</RouterLink>
          <strong v-else>{{ event.title }}</strong>
          <a
            v-if="expanded && event.type === 'call' && phoneLink(event.phone)"
            class="event-call-link"
            :href="phoneLink(event.phone)"
            >Перезвонить по этому звонку</a
          >
          <p v-if="event.text">{{ event.text }}</p>
          <p v-if="event.scheduled_at">{{ time(event.scheduled_at) }}</p>
          <div v-if="expanded && (event.recording || event.tags?.length)" class="recording">
            <button
              v-if="event.recording && audioId !== event.ref"
              type="button"
              class="dash-outline"
              @click="listen(event.ref)"
              >Прослушать</button
            >
            <audio v-if="audioId === event.ref && audioUrl" controls :src="audioUrl" />
            <span v-for="tag in event.tags || []" :key="tag">{{ tag }}</span>
          </div>
        </div>
      </li>
    </ol>
    <ul v-else-if="tab === 'orders'" class="detail-list">
      <li v-for="order in customer.orders" :key="order.id">
        <RouterLink :to="orderRoute(order.id)">Заказ №{{ order.number }}</RouterLink
        ><span>{{ order.status }}</span>
      </li>
      <li v-if="!customer.orders.length">Связанных заказов пока нет</li>
    </ul>
    <ul v-else class="detail-list">
      <li v-for="contact in customer.contacts" :key="contact.phone">
        <a :href="phoneLink(contact.phone)">{{ contact.phone }}</a>
        <span>{{
          [contact.name, contact.label, contact.primary ? 'Основной' : '']
            .filter(Boolean)
            .join(' · ')
        }}</span>
      </li>
      <li v-if="!customer.contacts.length">Телефоны не указаны</li>
    </ul>
    <p v-if="audioError" class="dash-error" role="alert">{{ audioError }}</p>

    <div class="customer-actions">
      <a
        v-if="phoneLink(customer.callback_phone)"
        class="dash-primary"
        :href="phoneLink(customer.callback_phone)"
        >Перезвонить</a
      >
      <button
        v-else-if="expanded && chatLink"
        class="dash-outline"
        type="button"
        @click="$router.push(chatLink)"
        >Открыть чат</button
      >
      <button v-else-if="expanded" class="dash-outline" type="button" @click="tab = 'contacts'"
        >Открыть контакты</button
      >
      <button v-if="!expanded" class="dash-outline" type="button" @click="$emit('expand')"
        >Открыть карточку</button
      >
      <button
        v-if="canAssign && customer.open"
        class="dash-outline"
        type="button"
        @click="$emit('assign')"
        >Создать задачу</button
      >
      <template v-if="expanded">
        <button v-if="canMerge" class="dash-outline" type="button" @click="$emit('merge')"
          >Привязать событие</button
        >
        <template v-if="customer.order_id && customer.open">
          <button
            v-if="!customer.arrived_at"
            class="dash-outline"
            type="button"
            @click="$emit('milestone', 'arrival')"
            >Отметить приезд</button
          >
          <button class="dash-outline" type="button" @click="$emit('milestone', 'promise')">
            {{ customer.promised_at ? 'Изменить срок выдачи' : 'Указать срок выдачи' }}
          </button>
          <button
            v-if="customer.status === 'Готов к выдаче'"
            class="dash-outline"
            type="button"
            @click="$emit('milestone', 'handover')"
            >Отметить выдачу</button
          >
        </template>
      </template>
    </div>
    <p v-if="expanded && customer.promised_at" class="promised"
      >Срок выдачи · {{ time(customer.promised_at) }}</p
    >
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { callCenterApi } from '@/api/callCenter.js'
import { dateTime, stageName } from './labels.js'

const props = defineProps({
  customer: { type: Object, default: null },
  timezone: { type: String, default: 'Europe/Moscow' },
  expanded: Boolean,
  canAssign: Boolean,
  canMerge: Boolean
})
defineEmits(['expand', 'assign', 'merge', 'milestone'])
const sections = [
  { key: 'history', label: 'История' },
  { key: 'orders', label: 'Заказы' },
  { key: 'contacts', label: 'Контакты' }
]
const tab = ref('history')
const audioId = ref(null)
const audioUrl = ref('')
const audioError = ref('')
let playback = 0
const time = value => dateTime(value, props.timezone)
const history = computed(() => (props.customer?.history || []).slice(props.expanded ? 0 : -5))
const orderRoute = id => ({ name: 'crm', query: { order: id } })
const eventRoute = event =>
  event.type === 'call'
    ? { name: 'call-center', query: { call: event.ref } }
    : event.type === 'avito'
      ? { name: 'avito', query: { chat: event.ref } }
      : orderRoute(event.ref)
const chatLink = computed(() => {
  const event = props.customer?.history.find(item => item.type === 'avito')
  return event ? eventRoute(event) : null
})
function phoneLink(phone) {
  const clean = phone?.replace(/[^+\d]/g, '')
  return clean && /^\+?\d{7,18}$/.test(clean) ? `tel:${clean}` : ''
}
function clearAudio() {
  playback++
  if (audioUrl.value) URL.revokeObjectURL(audioUrl.value)
  audioId.value = null
  audioUrl.value = ''
  audioError.value = ''
}
async function listen(id) {
  clearAudio()
  const run = playback
  try {
    const response = await callCenterApi.recording(id)
    const blob = await response.blob()
    if (run !== playback) return
    audioUrl.value = URL.createObjectURL(blob)
    audioId.value = id
  } catch {
    if (run === playback) audioError.value = 'Не удалось загрузить запись звонка.'
  }
}
watch(
  () => props.customer?.key,
  () => {
    tab.value = 'history'
    clearAudio()
  }
)
onBeforeUnmount(clearAudio)
</script>

<style scoped>
.customer {
  display: grid;
  gap: 15px;
  min-width: 0;
  align-content: start;
}
.customer h2 {
  margin: 0;
  font-size: clamp(19px, 2vw, 29px);
  line-height: 1.15;
  font-weight: 750;
}
.customer header {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}
.customer header p {
  margin: 4px 0 0;
  color: #526284;
}
.next-step {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  padding: 11px;
  border-radius: 9px;
  background: #ecf1ff;
  gap: 9px;
}
.next-step > div {
  display: grid;
  align-content: start;
  min-width: 0;
  padding-inline: 4px;
}
.next-step small,
.next-step span,
.promised {
  color: #526284;
}
.timeline,
.detail-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 8px;
}
.timeline li {
  display: grid;
  grid-template-columns: minmax(60px, auto) minmax(0, 1fr);
  gap: 10px;
  align-items: start;
}
.timeline time {
  position: relative;
  color: #526284;
  font-size: 12px;
  padding: 8px 11px 6px 0;
}
.timeline time::after {
  content: '';
  position: absolute;
  right: 0;
  top: 13px;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #2359df;
}
.timeline-event,
.detail-list li {
  padding: 7px 9px;
  background: #f7f9ff;
  border: 1px solid #dce5fc;
  border-radius: 8px;
  overflow-wrap: anywhere;
}
.timeline-event a,
.detail-list a {
  font-weight: 650;
  color: #12368a;
  text-underline-offset: 3px;
}
.event-call-link {
  display: block;
  font-size: 12px;
  margin-top: 3px;
}
.timeline-event p {
  margin: 3px 0;
  font-size: 13px;
  white-space: pre-wrap;
  color: #415475;
}
.detail-list li {
  display: flex;
  justify-content: space-between;
  gap: 14px;
  align-items: center;
}
.recording,
.customer-actions {
  display: flex;
  gap: 7px;
  align-items: center;
  flex-wrap: wrap;
}
.recording {
  margin-top: 5px;
}
.recording span {
  padding: 2px 6px;
  background: #e2ebff;
  border-radius: 20px;
  font-size: 11px;
}
.recording audio {
  max-width: 100%;
}
.promised {
  margin: 0;
}
@media (max-width: 560px) {
  .next-step {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .next-step > div:last-child {
    grid-column: 1 / -1;
  }
  .customer-actions > * {
    flex: 1 1 max-content;
  }
}
</style>
