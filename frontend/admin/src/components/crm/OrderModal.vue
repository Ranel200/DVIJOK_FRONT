<template>
  <BaseModal
    :model-value="modelValue"
    size="panel"
    :title="modalTitle"
    title-uppercase
    persistent
    @update:model-value="emit('update:modelValue', $event)"
  >
    <template v-if="isView" #title-after>
      <BaseChoice
        :model-value="null"
        :options="readonlyStatusOptions"
        shape="pill"
        variant="glass"
        :block="false"
        :disable="true"
        gap="10px"
      />
    </template>
    <template v-else #before>
      <BaseChoice
        v-model="draft.status"
        :options="statusOptions"
        shape="pill"
        variant="glass"
        :block="false"
        gap="10px"
      />
    </template>

    <div
      class="order-form"
      :class="{ 'order-form--readonly': isView, 'order-form--schedule': isSchedule }"
    >
      <div
        class="order-form__col order-form__col--main"
        :class="{ 'order-form__col--view': isView || isSchedule }"
      >
        <BaseScrollbar
          v-if="isView || isSchedule"
          ref="viewScrollbarRef"
          track-position="start"
          class="order-form__view-body"
          content-class="order-form__view-scroll"
        >
          <OrderClientFields
            :draft="draft"
            :source-options="sourceOptions"
            :readonly="isView"
            :required="!isView && !isEdit"
            :hide-appointment="isSchedule"
            :lock-client="Boolean(initialClient || draft.clientId)"
            block-class="order-form__block--client"
          />
          <div v-if="mode === 'create' && !initialClient">
            <button type="button" class="text-primary" v-if="draft.clientId" @click="resetClient"
              >Выбрать другого клиента</button
            >
            <button type="button" class="text-primary" v-else @click="lookupClient"
              >Найти по телефону или имени</button
            >
            <p v-if="lookupInfo" role="status">{{ lookupInfo }}</p>
            <button
              type="button"
              class="block q-py-xs text-primary"
              v-for="match in matches"
              :key="match.id"
              @click="selectClient(match)"
            >
              {{ match.full_name }} · {{ match.phone }} · №{{ match.id }}
            </button>
          </div>
          <BaseSelect
            v-if="cars.length && !isView"
            :model-value="draft.vehicleId"
            :options="carOptions"
            placeholder="Автомобиль клиента"
            block
            @update:model-value="chooseCar"
          />
          <OrderCarFields
            :draft="draft"
            :readonly="isView || Boolean(draft.vehicleId)"
            :required="!isView && !isEdit"
          />
        </BaseScrollbar>

        <template v-else>
          <OrderClientFields
            :draft="draft"
            :source-options="sourceOptions"
            :required="!isEdit"
            block-class="order-form__block--client"
          />

          <OrderLinesFields
            :draft="draft"
            :line-draft="lineDraft"
            :service-options="serviceOptions"
            :master-options="masterOptions"
            @add="addLine"
            @remove="removeLine"
          />
        </template>
      </div>

      <div class="order-form__col" :class="rightColClass">
        <div v-if="isView" class="order-docs">
          <h2 class="order-docs__title">Документы клиента</h2>

          <div v-if="!isDoneStatus" class="order-docs__placeholder order-docs__glass">
            Здесь будут документы клиента
          </div>

          <template v-else-if="viewDocuments.length">
            <div class="order-docs__list">
              <div
                v-for="doc in viewDocuments"
                :key="doc.id"
                class="order-docs__card order-docs__glass"
              >
                <div class="order-docs__card-main">
                  <PdfIcon :size="56" :color="doc.color" class="order-docs__pdf" />
                  <div class="order-docs__info">
                    <p class="order-docs__name">{{ doc.title }}</p>
                    <p class="order-docs__meta">{{ doc.meta }}</p>
                    <p class="order-docs__date">{{ doc.date }}</p>
                  </div>
                </div>
                <div class="order-docs__card-actions">
                  <button
                    type="button"
                    class="order-docs__icon-btn"
                    aria-label="Скачать"
                    :disabled="documentsBusy"
                    @click="downloadDocument(doc)"
                  >
                    <img src="/admin/icons/crm/docs/download.svg" alt="" width="18" height="19" />
                  </button>
                  <button
                    type="button"
                    class="order-docs__icon-btn"
                    aria-label="Печать"
                    :disabled="documentsBusy"
                    @click="printDocument(doc)"
                  >
                    <PrinterIcon :size="22" />
                  </button>
                  <button
                    type="button"
                    class="order-docs__icon-btn"
                    aria-label="Удалить"
                    :disabled="documentsBusy"
                    @click="deleteDocument(doc)"
                  >
                    <svg
                      width="20"
                      height="22"
                      viewBox="0 0 20 22"
                      fill="none"
                      xmlns="http://www.w3.org/2000/svg"
                    >
                      <path
                        d="M3.75 22C3.0625 22 2.47396 21.7606 1.98438 21.2819C1.49479 20.8032 1.25 20.2278 1.25 19.5556V3.66667H0V1.22222H6.25V0H13.75V1.22222H20V3.66667H18.75V19.5556C18.75 20.2278 18.5052 20.8032 18.0156 21.2819C17.526 21.7606 16.9375 22 16.25 22H3.75ZM16.25 3.66667H3.75V19.5556H16.25V3.66667ZM6.25 17.1111H8.75V6.11111H6.25V17.1111ZM11.25 17.1111H13.75V6.11111H11.25V17.1111Z"
                        fill="#B60000"
                      />
                    </svg>
                  </button>
                </div>
              </div>
            </div>

            <div class="order-docs__footer">
              <button
                type="button"
                class="order-docs__action order-docs__glass"
                :disabled="documentsBusy"
                @click="printAllDocuments"
              >
                <PrinterIcon :size="22" />
                <span>Напечатать все</span>
              </button>
              <button
                type="button"
                class="order-docs__action order-docs__glass"
                :disabled="documentsBusy"
                @click="downloadDocumentsArchive"
              >
                <img src="/admin/icons/crm/docs/archive.svg" alt="" width="18" height="18" />
                <span>Скачать пакетом</span>
              </button>
            </div>
          </template>

          <template v-else>
            <button
              type="button"
              class="order-docs__upload order-docs__glass"
              :disabled="documentsBusy"
              @click="pickDocuments"
            >
              Загрузить документы
            </button>

            <input
              ref="documentsInputRef"
              type="file"
              class="order-docs__file-input"
              accept=".pdf,.html,.htm,.jpg,.jpeg,.png,.webp,.gif"
              multiple
              @change="onDocumentsPicked"
            />

            <div class="order-docs__divider">
              <span class="order-docs__divider-line" />
              <span class="order-docs__divider-text">или</span>
              <span class="order-docs__divider-line" />
            </div>

            <button
              type="button"
              class="order-docs__generate order-docs__glass"
              :disabled="documentsBusy"
              @click="generateDocuments"
            >
              Сгенерировать документы
            </button>
          </template>

          <template v-if="viewServiceLines.length">
            <h2 class="order-docs__title">Детали заказа</h2>
            <div class="order-view-services">
              <div
                v-for="line in viewServiceLines"
                :key="line.key"
                class="order-view-services__row order-docs__glass"
              >
                <div class="order-view-services__main">
                  <span class="order-view-services__name">{{ line.name }}</span>
                  <span v-if="line.master" class="order-view-services__master">
                    Мастер: {{ line.master }}
                  </span>
                </div>
                <span v-if="line.price !== null" class="order-view-services__price">
                  {{ formatCrmMoney(line.price) }} ₽
                </span>
              </div>
            </div>
            <div v-if="viewServicesTotal !== null" class="order-view-services__total">
              Итого: {{ formatCrmMoney(viewServicesTotal) }} ₽
            </div>
          </template>
        </div>

        <template v-else-if="isSchedule">
          <div class="order-form__week-nav">
            <button
              type="button"
              class="order-form__week-btn order-docs__glass"
              @click="scheduleFilter.prevWeek()"
            >
              <ArrowIcon direction="left" :size="14" />
              <span>Пред. Неделя</span>
            </button>

            <div class="order-form__week-period order-docs__glass">
              {{ scheduleFilter.weekLabel }}
            </div>

            <button
              type="button"
              class="order-form__week-btn order-docs__glass"
              @click="scheduleFilter.nextWeek()"
            >
              <span>След. Неделя</span>
              <ArrowIcon direction="right" :size="14" />
            </button>

            <div class="order-form__week-legend">
              <span class="order-form__week-legend-label">Сегодня</span>
              <span class="order-form__week-legend-square" />
            </div>
          </div>
          <ScheduleCalendarTable
            v-if="modelValue"
            compact
            selectable
            :allowed-mechanic-ids="allowedMechanicIds"
            class="order-form__calendar"
            @select-available="onSelectAvailable"
          />

          <div class="order-form__appointment">
            <span class="order-form__appointment-label">Запись</span>
            <div class="order-form__appointment-fields">
              <BaseInput v-model="draft.date" mask="##.##.####" placeholder="Дата" block />
              <BaseInput v-model="draft.time" mask="##:##" placeholder="Время" block />
              <BaseSelect
                v-model="draft.appointmentMasterId"
                :options="appointmentMasterOptions"
                placeholder="Мастер"
                block
              />
            </div>
          </div>

          <OrderLinesFields
            :draft="draft"
            :line-draft="lineDraft"
            :service-options="serviceOptions"
            :master-options="masterOptions"
            wide
            @add="addLine"
            @remove="removeLine"
          />
        </template>

        <OrderCarFields v-else :draft="draft" :required="!isEdit" />

        <AvitoHistory
          v-if="modelValue && isView && order?.id && auth.canAccess('avito')"
          :order-id="Number(order.id)"
        />
        <p v-if="saveError" class="text-negative" role="alert">{{ saveError }}</p>
        <div v-if="!readOnlyView" class="order-form__actions">
          <template v-if="isView">
            <BaseButton
              v-if="order?.status !== 'done' && canCancel"
              color="blue2"
              size="lg"
              :loading="saving"
              @click="emit('cancel-order')"
            >
              Отменить заказ
            </BaseButton>
            <BaseButton
              v-if="auth.isOwner && order?.status !== 'done' && !order?.documents?.length"
              color="red"
              size="lg"
              @click="emit('delete', props.order)"
            >
              Удалить заказ
            </BaseButton>
            <BaseButton color="blue2" size="lg" @click="emit('edit')">
              Редактировать заказ
            </BaseButton>
          </template>
          <template v-else>
            <BaseButton color="red" size="lg" @click="emit('update:modelValue', false)">
              Отмена
            </BaseButton>
            <BaseButton color="green" size="lg" :loading="saving" @click="onSave">
              {{ isEdit ? 'Сохранить изменения' : 'Создать заказ' }}
            </BaseButton>
          </template>
        </div>
      </div>
    </div>
  </BaseModal>
</template>

<script setup>
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { createFormValidation } from '@/composables/useFormValidation.js'
import AvitoHistory from '@/components/avito/AvitoHistory.vue'
import { useAuthStore } from '@/stores/auth.js'
import OrderCarFields from '@/components/crm/OrderCarFields.vue'
import OrderClientFields from '@/components/crm/OrderClientFields.vue'
import OrderLinesFields from '@/components/crm/OrderLinesFields.vue'
import ScheduleCalendarTable from '@/components/schedule/ScheduleCalendarTable.vue'
import ArrowIcon from '@/components/ui/ArrowIcon.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseChoice from '@/components/ui/BaseChoice.vue'
import BaseInput from '@/components/ui/BaseInput.vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import BaseScrollbar from '@/components/ui/BaseScrollbar.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import PdfIcon from '@/components/ui/PdfIcon.vue'
import PrinterIcon from '@/components/ui/PrinterIcon.vue'
import { crmApi } from '@/api/index.js'
import {
  CRM_STATUS_LIST,
  ORDER_SOURCE_OPTIONS,
  formatCrmMoney,
  formatCrmOrderNumber
} from '@/constants/crm.js'
import { useScheduleFilterStore } from '@/stores/scheduleFilter.js'
import { formatRuDateNumeric } from '@/utils/formatDateRu.js'

const props = defineProps({
  modelValue: {
    type: Boolean,
    default: false
  },
  mode: {
    type: String,
    default: 'create',
    validator: value => ['create', 'edit', 'view'].includes(value)
  },
  order: {
    type: Object,
    default: null
  },
  orderNumber: {
    type: Number,
    default: 0
  },
  readOnlyView: Boolean,
  canCancel: Boolean,
  initialClient: { type: Object, default: null },
  allowedMechanicIds: { type: Array, default: null },
  allowedMasterUserIds: { type: Array, default: null },
  saveError: { type: String, default: '' },
  saving: {
    type: Boolean,
    default: false
  },
  variant: {
    type: String,
    default: 'default',
    validator: value => ['default', 'schedule'].includes(value)
  }
})

const emit = defineEmits([
  'update:modelValue',
  'save',
  'edit',
  'delete',
  'cancel-order',
  'documents-changed'
])

const auth = useAuthStore()
const scheduleFilter = useScheduleFilterStore()
const form = createFormValidation()
const draft = reactive(createEmptyDraft())
const cars = ref([])
const matches = ref([])
const lookupInfo = ref('')
let lookupSeq = 0
function resetClient() {
  lookupSeq++
  lookupInfo.value = ''
  cars.value = []
  matches.value = []
  Object.assign(draft, { clientId: null, clientName: '', phone: '', email: '' })
  chooseCar(null)
}
async function lookupClient() {
  const query = draft.phone.replace(/\D/g, '').length > 1 ? draft.phone : draft.clientName.trim()
  const seq = ++lookupSeq
  matches.value = []
  if (!query) {
    lookupInfo.value = 'Введите телефон или имя'
    return
  }
  lookupInfo.value = 'Ищем клиентов…'
  try {
    const data = await crmApi.findCustomers(query)
    if (seq !== lookupSeq) return
    matches.value = data.items.filter(item => item.is_active)
    lookupInfo.value = matches.value.length ? 'Выберите клиента' : 'Совпадений нет'
  } catch {
    if (seq === lookupSeq) lookupInfo.value = 'Ошибка поиска. Попробуйте ещё раз.'
  }
}
async function selectClient(match) {
  const seq = ++lookupSeq
  try {
    const client = await crmApi.customer(match.id)
    if (seq !== lookupSeq) return
    resetClient()
    Object.assign(draft, {
      clientId: client.id,
      clientName: client.full_name,
      phone: client.phone,
      email: client.email || ''
    })
    cars.value = client.vehicles || []
  } catch {
    if (seq === lookupSeq) lookupInfo.value = 'Не удалось загрузить карточку'
  }
}
const carOptions = computed(() => [
  { value: '', label: 'Добавить автомобиль' },
  ...cars.value.map(car => ({
    value: car.id,
    label: [car.make, car.model, car.license_plate].filter(Boolean).join(' ')
  }))
])
function chooseCar(id) {
  const car = cars.value.find(item => item.id === id)
  Object.assign(draft, {
    vehicleId: id,
    plate: car?.license_plate || '',
    brand: car?.make || '',
    model: car?.model || '',
    year: String(car?.year || ''),
    color: car?.color || '',
    vin: car?.vin || '',
    mileage: String(car?.mileage ?? '')
  })
}
const lineDraft = reactive(emptyLine())
const serviceOptions = ref([])
const masterOptions = ref([])
const localDocuments = ref([])
const documentsInputRef = ref(null)
const documentsBusy = ref(false)

const viewScrollbarRef = ref(null)

const isView = computed(() => props.mode === 'view')
const isEdit = computed(() => props.mode === 'edit')
const isSchedule = computed(() => props.variant === 'schedule' && !isView.value)
const isDoneStatus = computed(() => draft.status === 'done')

const rightColClass = computed(() => {
  if (isView.value) return 'order-form__col--side'
  if (isSchedule.value) return 'order-form__col--schedule'
  return 'order-form__col--car'
})

const viewDocuments = computed(() => localDocuments.value)
const appointmentMasterOptions = computed(() =>
  props.allowedMasterUserIds === null
    ? masterOptions.value
    : masterOptions.value.filter(option =>
        props.allowedMasterUserIds.includes(Number(option.value))
      )
)

const viewServiceLines = computed(() => {
  if (draft.lines.length) {
    return draft.lines.map((line, index) => {
      const service = serviceOptions.value.find(
        item => String(item.value) === String(line.serviceId)
      )
      const master = masterOptions.value.find(item => String(item.value) === String(line.masterId))
      return {
        key: `line-${line.serviceId || index}-${index}`,
        name: service?.label || (line.serviceId ? `Услуга №${line.serviceId}` : 'Услуга'),
        master: master?.label || '',
        price: line.price === '' || line.price == null ? null : lineTotal(line)
      }
    })
  }

  return (props.order?.services || []).map((name, index) => ({
    key: `service-${index}`,
    name,
    master: '',
    price: null
  }))
})

const viewServicesTotal = computed(() => {
  const pricedLines = viewServiceLines.value.filter(line => line.price !== null)
  return pricedLines.length ? pricedLines.reduce((sum, line) => sum + line.price, 0) : null
})

const modalTitle = computed(() =>
  formatCrmOrderNumber(props.order?.number || props.orderNumber || 0)
)

const statusOptions = computed(() =>
  CRM_STATUS_LIST.map(({ value, label, color, bg }) => ({
    value,
    label,
    activeColor: color,
    activeBg: bg
  }))
)

const readonlyStatusOptions = computed(() => {
  const current = CRM_STATUS_LIST.find(item => item.value === draft.status) || CRM_STATUS_LIST[0]
  return [
    {
      value: current.value,
      label: current.label
    }
  ]
})

const sourceOptions = ORDER_SOURCE_OPTIONS

watch(
  () => [props.modelValue, props.mode, props.order],
  async ([open]) => {
    if (!open) return

    lookupSeq++
    matches.value = []
    lookupInfo.value = ''
    cars.value = []
    const clientId = props.initialClient?.clientId
    if (clientId && props.mode === 'create') {
      crmApi
        .customer(clientId)
        .then(result => {
          if (props.initialClient?.clientId === clientId) cars.value = result.vehicles || []
        })
        .catch(() => {
          cars.value = []
        })
    }
    form.reset()
    localDocuments.value = Array.isArray(props.order?.documents) ? [...props.order.documents] : []

    if (props.mode === 'create') {
      Object.assign(draft, createEmptyDraft(), props.initialClient || {})
    } else if (props.order) {
      Object.assign(draft, draftFromOrder(props.order))
    }
    Object.assign(lineDraft, emptyLine())

    if (!serviceOptions.value.length || !masterOptions.value.length) {
      const [services, employees] = await Promise.all([crmApi.services(), crmApi.employees()])
      serviceOptions.value = (services || []).map(item => ({
        value: item.id,
        label: item.title,
        price: item.price == null ? null : Number(item.price)
      }))
      masterOptions.value = (employees || []).map(item => ({
        value: item.id,
        label: item.name
      }))
    }

    await nextTick()
    viewScrollbarRef.value?.update()
  }
)

watch(
  () => lineDraft.serviceId,
  serviceId => {
    const selected = serviceOptions.value.find(item => item.value === serviceId)
    lineDraft.price = selected?.price == null ? '' : String(selected.price)
  }
)

function emptyLine() {
  return {
    serviceId: '',
    price: '',
    discount: '',
    masterId: ''
  }
}

function onSelectAvailable({ date, time, employeeId, employeeUserId }) {
  if (!date || !time) return
  draft.date = formatRuDateNumeric(date)
  draft.time = time
  if (employeeUserId != null && employeeUserId !== '') {
    draft.appointmentMasterId = employeeUserId
    lineDraft.masterId = employeeUserId
  } else if (employeeId != null && employeeId !== '' && employeeId !== '__empty__') {
    lineDraft.masterId = employeeId
  }
}

function createEmptyDraft() {
  return {
    clientId: null,
    vehicleId: null,
    operationKey: crypto.randomUUID(),
    status: 'new',
    clientName: '',
    phone: '',
    email: '',
    description: '',
    date: '',
    time: '',
    appointmentMasterId: '',
    source: '',
    markerId: '',
    lines: [],
    plate: '',
    brand: '',
    model: '',
    year: '',
    color: '',
    vin: '',
    mileage: ''
  }
}

function splitCarBrand(carBrand) {
  const parts = String(carBrand || '')
    .trim()
    .split(/\s+/)
    .filter(Boolean)
  return {
    brand: parts[0] || '',
    model: parts.slice(1).join(' ')
  }
}

function draftFromOrder(order) {
  const fromBrand = splitCarBrand(order.carBrand)
  return {
    ...createEmptyDraft(),
    status: order.status || 'new',
    clientName: order.clientName || '',
    phone: order.phone || '',
    email: order.email || '',
    description: order.description || '',
    date: order.date || '',
    time: order.time || '',
    appointmentMasterId: order.appointmentMasterId || '',
    source: order.source || '',
    markerId: order.markerId || '',
    lines:
      Array.isArray(order.lines) && order.lines.length
        ? order.lines.map(line => ({
            serviceId: line.serviceId || '',
            price: line.price != null ? String(line.price) : '',
            discount: line.discount != null ? String(line.discount) : '',
            masterId: line.masterId || ''
          }))
        : [],
    plate: order.plate || '',
    brand: order.brand || fromBrand.brand,
    model: order.model || fromBrand.model,
    year:
      order.year != null && order.year !== ''
        ? String(order.year)
        : order.carYear != null
          ? String(order.carYear)
          : '',
    color: order.color || '',
    vin: order.vin || '',
    mileage: order.mileage != null && order.mileage !== '' ? String(order.mileage) : ''
  }
}

function addLine() {
  if (!lineDraft.serviceId && lineDraft.price === '' && !lineDraft.masterId) return
  draft.lines.push({
    serviceId: lineDraft.serviceId,
    price: lineDraft.price,
    discount: lineDraft.discount,
    masterId: lineDraft.masterId
  })
  Object.assign(lineDraft, emptyLine())
}

function removeLine(index) {
  draft.lines.splice(index, 1)
}

function lineTotal(line) {
  const price = Number(line.price) || 0
  const discount = Math.min(100, Math.max(0, Number(line.discount) || 0))
  return Math.max(0, Math.round(price * (1 - discount / 100)))
}

async function refreshOrderDocuments() {
  if (!props.order?.id) return
  const order = await crmApi.getOrder(props.order.id)
  localDocuments.value = Array.isArray(order?.documents) ? order.documents : []
  emit('documents-changed', order)
}

function pickDocuments() {
  const input = documentsInputRef.value
  if (!input) return
  input.value = ''
  input.click()
}

async function onDocumentsPicked(event) {
  const files = Array.from(event.target?.files || [])
  if (!props.order?.id || !files.length) return
  documentsBusy.value = true
  try {
    await crmApi.uploadDocuments(props.order.id, files)
    await refreshOrderDocuments()
  } finally {
    documentsBusy.value = false
    event.target.value = ''
  }
}

async function generateDocuments() {
  if (!props.order?.id) return
  documentsBusy.value = true
  try {
    await crmApi.generateDocuments(props.order.id)
    await refreshOrderDocuments()
  } finally {
    documentsBusy.value = false
  }
}

function responseFilename(response, fallback) {
  const disposition = response.headers.get('content-disposition') || ''
  const encoded = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1]
  if (encoded) {
    try {
      return decodeURIComponent(encoded)
    } catch {}
  }
  return fallback
}

async function downloadDocument(doc) {
  if (!props.order?.id || !doc?.id) return
  documentsBusy.value = true
  try {
    const response = await crmApi.downloadDocument(props.order.id, doc.id)
    const url = URL.createObjectURL(await response.blob())
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = responseFilename(response, doc.title || `document-${doc.id}`)
    document.body.appendChild(anchor)
    anchor.click()
    anchor.remove()
    URL.revokeObjectURL(url)
  } finally {
    documentsBusy.value = false
  }
}

async function downloadDocumentsArchive() {
  if (!props.order?.id) return
  documentsBusy.value = true
  try {
    const response = await crmApi.downloadDocumentsArchive(props.order.id)
    const url = URL.createObjectURL(await response.blob())
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = responseFilename(response, `order-${props.order.id}-documents.zip`)
    document.body.appendChild(anchor)
    anchor.click()
    anchor.remove()
    URL.revokeObjectURL(url)
  } finally {
    documentsBusy.value = false
  }
}

async function deleteDocument(doc) {
  if (!props.order?.id || !doc?.id) return
  const title = doc.title || 'этот документ'
  if (!window.confirm(`Удалить «${title}»? Это действие нельзя отменить.`)) return
  documentsBusy.value = true
  try {
    await crmApi.deleteDocument(props.order.id, doc.id)
    await refreshOrderDocuments()
  } catch (error) {
    window.alert(error?.data?.message || error?.message || 'Не удалось удалить документ')
  } finally {
    documentsBusy.value = false
  }
}

async function printDocument(doc) {
  if (!props.order?.id || !doc?.id) return
  const popup = window.open('', '_blank')
  if (!popup) return
  documentsBusy.value = true
  try {
    const response = await crmApi.downloadDocument(props.order.id, doc.id)
    const url = URL.createObjectURL(await response.blob())
    popup.location.href = url
    window.setTimeout(() => {
      popup.print()
      window.setTimeout(() => URL.revokeObjectURL(url), 30_000)
    }, 700)
  } catch (error) {
    popup.close()
    throw error
  } finally {
    documentsBusy.value = false
  }
}

async function printAllDocuments() {
  if (!props.order?.id || !viewDocuments.value.length) return
  const popup = window.open('', '_blank')
  if (!popup) return
  documentsBusy.value = true
  const urls = []
  try {
    for (const doc of viewDocuments.value) {
      const response = await crmApi.downloadDocument(props.order.id, doc.id)
      urls.push({
        url: URL.createObjectURL(await response.blob()),
        type: response.headers.get('content-type') || ''
      })
    }
    const pages = urls
      .map(item =>
        item.type.startsWith('image/')
          ? `<img src="${item.url}" style="display:block;max-width:100%;page-break-after:always">`
          : `<iframe src="${item.url}" style="display:block;width:100%;height:100vh;border:0;page-break-after:always"></iframe>`
      )
      .join('')
    popup.document.open()
    popup.document.write(
      `<!doctype html><html><head><title>Документы заказа</title></head><body>${pages}</body></html>`
    )
    popup.document.close()
    window.setTimeout(() => {
      popup.print()
      window.setTimeout(() => urls.forEach(item => URL.revokeObjectURL(item.url)), 30_000)
    }, 1000)
  } catch (error) {
    popup.close()
    urls.forEach(item => URL.revokeObjectURL(item.url))
    throw error
  } finally {
    documentsBusy.value = false
  }
}

function onSave() {
  if (props.saving || !form.validate()) return

  const lines = draft.lines.map(line => ({
    serviceId: line.serviceId,
    price: line.price === '' ? 0 : Number(line.price),
    discount: line.discount === '' ? 0 : Number(line.discount),
    masterId: line.masterId || null
  }))
  const services = lines
    .map(line => serviceOptions.value.find(item => item.value === line.serviceId)?.label)
    .filter(Boolean)
  const masterNames = lines
    .map(line => masterOptions.value.find(item => item.value === line.masterId)?.label)
    .filter(Boolean)
  const amount = lines.reduce((sum, line) => sum + lineTotal(line), 0)

  emit('save', {
    ...(!props.order?.id && {
      operationKey: draft.operationKey,
      clientId: draft.clientId || null,
      vehicleId: draft.vehicleId || null
    }),
    id: props.order?.id || null,
    number: props.order?.number || 0,
    status: draft.status,
    clientName: draft.clientName.trim(),
    phone: draft.phone,
    email: draft.email.trim(),
    description: draft.description.trim(),
    date: draft.date,
    time: draft.time,
    reserveSlot: Boolean(draft.date || draft.time),
    appointmentMasterId: draft.appointmentMasterId || null,
    source: draft.source,
    markerId: draft.markerId || null,
    lines,
    amount,
    services,
    master: masterNames[0] || '',
    masters: masterNames.join(', '),
    plate: draft.plate.trim(),
    brand: draft.brand.trim(),
    model: draft.model.trim(),
    year: draft.year.trim(),
    color: draft.color.trim(),
    vin: draft.vin.trim(),
    mileage: draft.mileage === '' ? null : Number(draft.mileage)
  })
}
</script>

<style scoped lang="scss">
.order-form {
  --dvijok-form-block-title: var(--dvijok-white);
  --dvijok-form-label: var(--dvijok-text-secondary);

  display: flex;
  flex-direction: row;
  align-items: stretch;
  justify-content: space-between;
  gap: 50px;
  width: 100%;
  height: 100%;
  min-height: 0;
}

.order-form--readonly {
  pointer-events: none;
}

.order-form--readonly .order-form__actions,
.order-form--readonly .order-docs,
.order-form--readonly .order-form__view-body {
  pointer-events: auto;
}

.order-form--readonly .order-form__view-body :deep(.order-form__view-scroll .base-input),
.order-form--readonly .order-form__view-body :deep(.order-form__view-scroll .base-select),
.order-form--readonly .order-form__view-body :deep(.order-form__view-scroll .base-field__label),
.order-form--readonly
  .order-form__view-body
  :deep(.order-form__view-scroll .order-client-fields__label),
.order-form--readonly
  .order-form__view-body
  :deep(.order-form__view-scroll .order-car-fields__label) {
  pointer-events: none;
}

.order-form__col {
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 15px;
  overflow: auto;
  scrollbar-width: none;

  &::-webkit-scrollbar {
    display: none;
  }
}

.order-form__col--main {
  flex: 1 1 auto;
}

.order-form__col--view {
  overflow: hidden;
}

.order-form__view-body {
  flex: 1;
  min-height: 0;
  width: 100%;
  gap: 12px;
  --base-scrollbar-thumb: #093095;
}

.order-form__view-body :deep(.order-form__view-scroll) {
  display: flex;
  flex-direction: column;
  gap: 30px;
}

.order-form__col--car,
.order-form__col--side {
  flex: 0 1 500px;
  max-width: 500px;
  margin-left: auto;
  align-items: flex-end;
}

.order-form--schedule .order-form__col--main {
  flex: 0 0 500px;
  max-width: 500px;
}

.order-form__col--schedule {
  flex: 1 1 auto;
  max-width: none;
  min-width: 0;
  overflow: auto;
  align-items: stretch;
}

.order-form__week-nav {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 16px;
  width: 100%;
  flex-shrink: 0;
}

.order-form__week-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  flex-shrink: 0;
  padding: 8px 15px;
  border-radius: 10px;
  color: var(--dvijok-white);
  font-size: 12px;
  font-weight: 600;
  line-height: 15px;
  cursor: pointer;
  white-space: nowrap;
}

.order-form__week-period {
  display: flex;
  align-items: center;
  padding: 8px 15px;
  min-width: 196px;
  border-radius: 10px;
  color: var(--dvijok-white);
  font-size: 12px;
  font-weight: 600;
  line-height: 15px;
  text-align: left;
  justify-content: flex-start;
  box-sizing: border-box;
  white-space: nowrap;
}

.order-form__week-legend {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-left: auto;
  flex-shrink: 0;
}

.order-form__week-legend-label {
  color: var(--dvijok-white);
  font-size: 13px;
  font-weight: 400;
  line-height: 16px;
}

.order-form__week-legend-square {
  width: 25px;
  height: 25px;
  border-radius: 5px;
  border: 1px solid var(--dvijok-today);
  background: var(--dvijok-today);
}

.order-form__col--schedule :deep(.order-form__calendar) {
  flex: 0 0 250px;
  height: 250px;
  min-height: 0;
  max-height: 250px;
  width: 100%;
}

.order-form__appointment {
  display: grid;
  grid-template-columns: max-content 1fr;
  align-items: center;
  gap: 15px;
  width: 100%;
  flex-shrink: 0;
}

.order-form__appointment-label {
  color: var(--dvijok-text-secondary);
  font-size: 12px;
  font-weight: 600;
  line-height: 15px;
  white-space: nowrap;
}

.order-form__appointment-fields {
  display: flex;
  align-items: stretch;
  gap: 10px;
  min-width: 0;
}

.order-form__appointment-fields > * {
  flex: 1;
  min-width: 0;
}

.order-form__appointment-fields :deep(.base-input .q-field__control) {
  padding: 10px 15px;
}

.order-form__col--schedule :deep(.order-form__details) {
  flex-shrink: 0;
  width: 100%;
}

.order-form--schedule .order-form__view-body :deep(.order-client-fields),
.order-form--schedule .order-form__view-body :deep(.order-car-fields) {
  max-width: none;
}

.order-form__actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 20px;
  margin-top: auto;
  flex-shrink: 0;
  width: 100%;
}

.order-docs {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 15px;
  width: 100%;
  min-height: 0;
}

.order-docs__file-input {
  display: none;
}

.order-docs__title {
  margin: 0;
  color: var(--dvijok-white);
  font-size: 16px;
  font-weight: 600;
  line-height: normal;
  text-transform: uppercase;
}

.order-view-services {
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: 100%;
}

.order-view-services__row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 15px;
  width: 100%;
  min-height: 52px;
  padding: 10px 12px;
  border-radius: 8px;
  box-sizing: border-box;
}

.order-view-services__main {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.order-view-services__name,
.order-view-services__price {
  color: var(--dvijok-white);
  font-size: 13px;
  font-weight: 700;
  line-height: normal;
}

.order-view-services__name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.order-view-services__master {
  color: #a4acc7;
  font-size: 12px;
  line-height: normal;
}

.order-view-services__price {
  flex-shrink: 0;
  white-space: nowrap;
}

.order-view-services__total {
  align-self: flex-end;
  color: var(--dvijok-white);
  font-size: 13px;
  font-weight: 700;
}

.order-docs__glass {
  position: relative;
  isolation: isolate;
  overflow: hidden;
  border: none;
  background: rgba(255, 255, 255, 0.08);
  backdrop-filter: blur(10px);
  -webkit-backdrop-filter: blur(10px);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.14);

  &::before {
    content: '';
    position: absolute;
    inset: 0;
    z-index: 1;
    border-radius: inherit;
    padding: 1px;
    background: linear-gradient(
      135deg,
      rgba(255, 255, 255, 0.5) 0%,
      rgba(255, 255, 255, 0) 22%,
      rgba(255, 255, 255, 0) 78%,
      rgba(255, 255, 255, 0.4) 100%
    );
    -webkit-mask:
      linear-gradient(#fff 0 0) content-box,
      linear-gradient(#fff 0 0);
    mask:
      linear-gradient(#fff 0 0) content-box,
      linear-gradient(#fff 0 0);
    -webkit-mask-composite: xor;
    mask-composite: exclude;
    pointer-events: none;
  }

  > * {
    position: relative;
    z-index: 2;
  }
}

.order-docs__placeholder {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: 120px;
  border-radius: 8px;
  box-sizing: border-box;
  color: var(--dvijok-white);
  font-weight: 700;
  font-size: 13px;
  line-height: 16px;
  text-align: center;
}

.order-docs__upload {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  min-height: 180px;
  padding: 30px;
  border-radius: 8px;
  box-sizing: border-box;
  color: var(--dvijok-white);
  font-weight: 700;
  font-size: 13px;
  line-height: normal;
  cursor: pointer;
}

.order-docs__divider {
  display: flex;
  align-items: center;
  gap: 15px;
  width: 100%;
}

.order-docs__divider-line {
  flex: 1;
  height: 1px;
  background: #7a82a0;
  opacity: 0.6;
}

.order-docs__divider-text {
  color: #7a82a0;
  font-size: 12px;
  font-weight: 600;
  line-height: normal;
}

.order-docs__generate,
.order-docs__action {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  width: 100%;
  padding: 15px 30px;
  border-radius: 10px;
  box-sizing: border-box;
  color: var(--dvijok-white);
  font-size: 14px;
  font-weight: 600;
  line-height: normal;
  cursor: pointer;
  white-space: nowrap;
}

.order-docs__list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  width: 100%;
}

.order-docs__card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  width: 100%;
  padding: 10px;
  border-radius: 8px;
  box-sizing: border-box;
}

.order-docs__card-main {
  display: flex;
  align-items: center;
  gap: 30px;
  min-width: 0;
}

.order-docs__pdf {
  flex-shrink: 0;
}

.order-docs__info {
  display: flex;
  flex-direction: column;
  gap: 5px;
  min-width: 0;
}

.order-docs__name {
  margin: 0;
  color: var(--dvijok-white);
  font-size: 13px;
  font-weight: 700;
  line-height: normal;
}

.order-docs__meta,
.order-docs__date {
  margin: 0;
  color: #7a82a0;
  font-size: 12px;
  line-height: normal;
}

.order-docs__meta {
  font-weight: 600;
}

.order-docs__date {
  font-weight: 400;
}

.order-docs__card-actions {
  display: flex;
  align-items: center;
  gap: 30px;
  flex-shrink: 0;
}

.order-docs__icon-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 0;
  border: none;
  background: transparent;
  color: var(--dvijok-white);
  cursor: pointer;
}

.order-docs__footer {
  display: flex;
  align-items: stretch;
  gap: 20px;
  width: 100%;
}

.order-docs__footer .order-docs__action {
  flex: 1;
}
</style>
