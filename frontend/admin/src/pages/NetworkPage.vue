<template>
  <main class="network">
    <header
      ><h1>{{ route.meta.title }}</h1>
      <q-btn
        v-if="directory"
        color="primary"
        rounded
        no-caps
        label="Добавить филиал"
        @click="edit()"
        :disable="busy || !data"
      />
    </header>
    <form v-if="!directory" @submit.prevent="load(0)" class="bar">
      <q-input
        outlined
        dense
        bg-color="white"
        v-model="query"
        placeholder="Клиент, телефон, авто, VIN или номер заказа"
        clearable
      />
      <q-input outlined dense bg-color="white" v-model="branch" placeholder="Филиал" clearable />
      <q-btn color="primary" type="submit" label="Найти" no-caps :loading="busy" />
    </form>
    <q-linear-progress v-if="busy" indeterminate />
    <div v-if="error" role="alert" class="tile"
      >{{ error }} <q-btn flat label="Повторить" @click="load(offset)"
    /></div>
    <template v-else-if="data">
      <p v-if="!data.items.length" class="tile">{{
        directory ? 'Добавьте первый филиал и назначьте сотрудников' : 'Заказы не найдены'
      }}</p>
      <div class="cards">
        <button
          v-for="row in data.items"
          :key="row.id"
          type="button"
          class="tile"
          @click="directory ? edit(row) : open(row)"
        >
          <template v-if="directory"
            ><small>{{ row.active ? 'Открыт для записи' : 'Неактивен' }}</small
            ><h2>{{ row.name }}</h2> <p>{{ row.city }}, {{ row.address }}</p
            ><p>{{ row.hours }} · {{ row.phone }}</p>
            <b
              >Мастеров {{ row.mechanics.length }} · Постов {{ row.posts }} · Подъёмников
              {{ row.lifts }}</b
            ></template
          >
          <template v-else
            ><small>№{{ row.number }} · {{ states[row.status] || row.status }}</small>
            <h2>{{ row.full_name || 'Без клиента' }}</h2
            ><p>{{ row.phone }}</p
            ><p>{{ row.make }} {{ row.model }} {{ row.license_plate }}</p>
            <b>{{ row.branch || 'Без филиала' }} · {{ money(row.total_amount) }}</b>
            <p>{{ date(row.scheduled_at) }}</p></template
          >
        </button>
      </div>
      <footer v-if="offset || data.more"
        ><q-btn flat label="Назад" :disable="!offset" @click="load(offset - 30)" />{{
          offset + 1
        }}–{{ offset + data.items.length
        }}<q-btn flat label="Дальше" :disable="!data.more" @click="load(offset + 30)"
      /></footer>
    </template>
    <q-dialog v-model="shown" position="right" full-height :persistent="saving">
      <section class="sheet"
        ><header
          ><h2>{{ directory ? 'Филиал' : 'Заказ №' + current.number }}</h2
          ><q-btn flat round icon="close" aria-label="Закрыть" v-close-popup :disable="saving"
        /></header>
        <form v-if="directory" @submit.prevent="save">
          <div class="fields">
            <q-input
              v-for="(label, key) in fields"
              :key="key"
              outlined
              dense
              :label="label"
              v-model="current[key]"
              :readonly="key === 'name' && !!current.id"
              :required="['name', 'address', 'city', 'timezone'].includes(key)"
            />
            <q-input
              v-for="(label, key) in counts"
              :key="key"
              outlined
              dense
              type="number"
              min="0"
              max="500"
              v-model.number="current[key]"
              :label="label"
            />
          </div>
          <q-select
            v-for="(label, key) in people"
            :key="key"
            class="q-mt-md"
            outlined
            v-model="current[key]"
            :options="data[key]"
            multiple
            use-chips
            emit-value
            map-options
            option-label="name"
            option-value="id"
            :label="label"
          />
          <q-checkbox v-model="current.active" label="Активный филиал" />
          <p
            >После добавления первого филиала сотрудники получают доступ к заказам по назначенным
            точкам. Для записи закрепите мастеров. Название сохранится в истории и не меняется.</p
          >
          <q-btn color="primary" no-caps type="submit" label="Сохранить филиал" :loading="saving" />
        </form>
        <template v-else>
          <h2>{{ current.full_name }} · {{ current.phone }}</h2
          ><p
            >{{ current.make }} {{ current.model }} {{ current.license_plate }} {{ current.vin }}</p
          >
          <q-btn
            flat
            color="primary"
            no-caps
            label="Открыть в CRM"
            :to="{ name: 'crm', query: { order: current.id } }"
          />
          <q-linear-progress v-if="loadingDetail" indeterminate />
          <template v-if="detail">
            <h2>Согласование работ</h2>
            <article v-for="o in detail.offers" :key="o.id"
              ><b
                >Версия {{ o.version }} · {{ states[o.state] }} ·
                {{ money(o.details.total / 100) }}</b
              >
              <p>{{ o.details.description }}</p
              ><p v-for="(l, i) in o.details.lines" :key="i"
                >{{ l.name }} · {{ money(l.kopecks / 100) }}</p
              >{{ o.details.deadline }} {{ o.decided ? date(o.decided) : '' }}</article
            >
            <form v-if="!['done', 'cancelled'].includes(current.status)" @submit.prevent="send">
              <q-input
                outlined
                v-model.trim="proposal.description"
                label="Что нужно сделать и почему"
                required
              />
              <div class="line" v-for="(l, i) in proposal.lines" :key="i"
                ><q-input
                  dense
                  outlined
                  v-model.trim="l.name"
                  label="Работа или запчасть"
                  required /><q-input
                  outlined
                  dense
                  v-model.number="l.price"
                  type="number"
                  min=".01"
                  step=".01"
                  label="Сумма, ₽"
                  required /><q-btn
                  flat
                  icon="close"
                  aria-label="Убрать"
                  :disable="proposal.lines.length === 1"
                  @click="proposal.lines.splice(i, 1)"
              /></div>
              <q-btn
                flat
                no-caps
                label="+ Ещё позиция"
                @click="proposal.lines.push({ name: '', price: null })"
              />
              <q-input
                outlined
                dense
                v-model.trim="proposal.deadline"
                label="Срок ремонта"
                required
              />
              <p
                >Дополнительно {{ money(lines.reduce((s, l) => s + l.kopecks, 0) / 100) }}. Новая
                версия заменит предыдущее предложение.</p
              >
              <q-btn
                color="primary"
                label="Отправить в кабинет"
                type="submit"
                no-caps
                :loading="saving"
              />
            </form>
            <h2>История изменений</h2>
            <article v-for="ev in detail.events" :key="ev.id"
              ><b
                >{{ date(ev.occurred_at) }} ·
                {{ ev.actor_id ? 'Сотрудник №' + ev.actor_id : 'Система или клиент' }}</b
              >
              <p v-for="(v, k) in ev.changes" :key="k"
                >{{ labels[k] || k }} · {{ value(k, v[0]) }} → {{ value(k, v[1]) }}</p
              ></article
            >
          </template>
        </template>
        <p v-if="warning" role="alert" class="text-negative">{{ warning }}</p>
      </section>
    </q-dialog>
  </main>
</template>
<script setup>
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { http } from '@dvijok/shared/api/http.js'
const route = useRoute(),
  directory = computed(() => route.name === 'branches')
const states = {
  pending: 'Ожидает решения',
  superseded: 'Заменено',
  accepted: 'Согласовано',
  rejected: 'Отказ',
  cancelled: 'Отменён',
  done: 'Завершён',
  new: 'Новый',
  primary: 'Первичная запись',
  secondary: 'Повторная запись',
  in_progress: 'В работе',
  diagnostics: 'Диагностика',
  agreement: 'Согласование',
  approval: 'Согласование',
  waiting: 'Ожидание'
}
const labels = {
  scheduled_at: 'Время',
  mechanic_id: 'Мастер',
  client_id: 'Клиент',
  vehicle_id: 'Автомобиль',
  source: 'Источник',
  branch: 'Филиал',
  status: 'Статус'
}
const fields = {
    name: 'Название',
    city: 'Город',
    address: 'Адрес',
    phone: 'Телефон',
    hours: 'Режим работы',
    holidays: 'Выходные',
    timezone: 'Часовой пояс',
    external_id: 'Код подразделения 1С'
  },
  counts = { posts: 'Посты', lifts: 'Подъёмники' },
  people = { staff: 'Сотрудники с доступом', mechanics: 'Мастера расписания' }
const offset = ref(0),
  data = ref(),
  query = ref(''),
  branch = ref(''),
  busy = ref(false),
  error = ref(''),
  shown = ref(false),
  saving = ref(false),
  warning = ref(''),
  current = ref({}),
  detail = ref(),
  proposal = ref({}),
  loadingDetail = ref(false)
const lines = computed(() =>
  proposal.value.lines.map(l => ({ name: l.name, kopecks: Math.round(l.price * 100) }))
)
const money = n => Number(n).toLocaleString('ru-RU', { style: 'currency', currency: 'RUB' })
const date = d => (d ? new Date(d).toLocaleString('ru-RU') : 'Время не назначено')
const value = (k, v) => (v == null ? '—' : k === 'scheduled_at' ? date(v) : states[v] || v)
const message = e => e.data?.message || 'Проверьте данные и соединение'
let seq = 0
async function load(n = 0) {
  const id = ++seq
  offset.value = n
  busy.value = true
  error.value = ''
  try {
    const result = await http.get(directory.value ? '/network/branches' : '/network/search', {
      params: { offset: n, q: query.value || '', branch: branch.value || '' }
    })
    if (id === seq) data.value = result
  } catch (e) {
    if (id === seq) error.value = message(e)
  } finally {
    if (id === seq) busy.value = false
  }
}
watch(
  () => route.name,
  () => {
    shown.value = false
    data.value = null
    load()
  },
  { immediate: true }
)
function edit(row) {
  warning.value = ''
  current.value = row
    ? JSON.parse(JSON.stringify(row))
    : { staff: [], mechanics: [], active: true, timezone: 'Europe/Moscow', posts: 0, lifts: 0 }
  shown.value = true
}
async function save() {
  if (saving.value) return
  saving.value = true
  warning.value = ''
  const { id, ...body } = current.value
  try {
    await http.post('/network/branches' + (id ? '?branch_id=' + id : ''), body)
    shown.value = false
    await load()
  } catch (e) {
    warning.value = message(e)
  } finally {
    saving.value = false
  }
}
async function open(row) {
  current.value = row
  shown.value = true
  detail.value = null
  warning.value = ''
  loadingDetail.value = true
  proposal.value = { description: '', lines: [{ name: '', price: null }], deadline: '' }
  try {
    const result = await http.get('/network/orders/' + row.id)
    if (current.value.id === row.id) detail.value = result
  } catch (e) {
    warning.value = message(e)
  } finally {
    loadingDetail.value = false
  }
}
async function send() {
  if (saving.value) return
  saving.value = true
  try {
    await http.post('/network/orders/' + current.value.id + '/offers', {
      ...proposal.value,
      lines: lines.value,
      previous: detail.value.offers[0]?.version || 0
    })
    await open(current.value)
  } catch (e) {
    warning.value = message(e)
  } finally {
    saving.value = false
  }
}
</script>
<style scoped>
.network,
.sheet {
  color: #102154;
  padding: 24px;
  overflow: auto;
  overflow-wrap: anywhere;
}
.network {
  height: 100dvh;
  padding-bottom: 110px;
}
header,
footer,
.line,
.bar {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 16px;
}
header {
  justify-content: space-between;
}
.bar > *:first-child,
.line > *:first-child {
  flex: 1;
}
h1 {
  font-size: 32px;
  line-height: 1.2;
  font-weight: 750;
  margin: 0;
}
h2 {
  font-size: 20px;
  line-height: 1.3;
  font-weight: 700;
  margin: 14px 0;
}
.cards,
.fields {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 290px), 1fr));
  gap: 14px;
}
.fields {
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 210px), 1fr));
}
.tile,
.sheet {
  background: white;
  border-radius: 18px;
  text-align: left;
  border: 0;
}
.tile {
  padding: 20px;
  color: inherit;
  cursor: pointer;
}
.tile:hover,
.tile:focus-visible {
  box-shadow: inset 0 0 0 2px #2356ed;
}
small {
  font-size: 14px;
  color: #1742ce;
}
.sheet {
  width: min(590px, 100vw);
  max-width: 100vw;
}
article {
  background: #edf1ff;
  padding: 14px;
  border-radius: 12px;
  margin: 12px 0;
}
p {
  margin: 8px 0;
}
.line {
  display: grid;
  grid-template-columns: 1fr 32% 36px;
  margin: 12px 0;
}
@media (max-width: 700px) {
  .network,
  .sheet {
    padding: 14px 14px 110px;
  }
  .bar {
    display: grid;
  }
  h1 {
    font-size: 24px;
  }
}
</style>
