<template>
  <section class="avito-history">
    <h3>Переписка в Авито</h3>
    <p v-if="loading">Загружаем историю…</p>
    <p v-else-if="error" role="alert">{{ error }}</p>
    <p v-else-if="!items.length">Связанных сообщений пока нет</p>
    <ul v-else>
      <li v-for="item in items" :key="item.id">
        <strong>{{ item.author }}</strong> ·
        <time :datetime="item.sent_at">{{ format(item.sent_at) }}</time>
        <p>{{ item.text }}</p>
        <RouterLink :to="{ name: 'avito', query: { chat: item.chat_id } }"
          >Открыть диалог Авито</RouterLink
        >
      </li>
    </ul>
  </section>
</template>

<script setup>
import { ref, watch } from 'vue'
import { avitoApi } from '@/api/avito.js'

const props = defineProps({
  clientId: { type: Number, default: 0 },
  orderId: { type: Number, default: 0 }
})
const items = ref([])
const loading = ref(false)
const error = ref('')
const dates = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'short', timeStyle: 'short' })
const format = date => dates.format(new Date(date))

watch(
  () => [props.clientId, props.orderId],
  async ([client, order], _, onCleanup) => {
    let current = true
    onCleanup(() => {
      current = false
    })
    items.value = []
    error.value = ''
    if (!client && !order) return
    loading.value = true
    try {
      const data = await (order ? avitoApi.orderHistory(order) : avitoApi.clientHistory(client))
      if (current) items.value = data
    } catch {
      if (current) error.value = 'Не удалось загрузить историю Авито.'
    } finally {
      if (current) loading.value = false
    }
  },
  { immediate: true }
)
</script>

<style scoped>
.avito-history {
  padding: 10px 0;
  min-width: 0;
}
.avito-history h3 {
  margin: 0 0 7px;
  font-size: 15px;
}
.avito-history ul {
  list-style: none;
  padding: 0;
  margin: 0;
}
.avito-history li {
  padding: 7px 0;
  border-top: 1px solid var(--dvijok-tab-inactive);
}
.avito-history p {
  margin: 3px 0;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.avito-history a {
  color: var(--dvijok-blue-primary);
}
</style>
