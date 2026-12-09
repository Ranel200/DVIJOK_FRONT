<template>
  <div
    class="schedule-calendar"
    :class="{ 'schedule-calendar--compact': compact }"
    :style="columnVars"
  >
    <div
      v-if="mobile && weekDays.length"
      class="schedule-calendar__days"
      role="group"
      aria-label="День недели"
    >
      <button
        v-for="day in weekDays"
        :key="day.date"
        type="button"
        :aria-label="day.label"
        :aria-pressed="day.date === selectedDay?.date"
        @click="selectedDate = day.date"
      >
        <span>{{ day.label.split(',')[0] }}</span>
        <strong>{{ Number(day.date.slice(-2)) }}</strong>
      </button>
    </div>
    <div class="schedule-calendar__panel">
      <div class="schedule-calendar__head">
        <div
          class="schedule-calendar__grid schedule-calendar__grid--head"
          :style="gridTemplateStyle"
        >
          <div class="schedule-calendar__time-head" />
          <div
            v-for="day in visibleDays"
            :key="`head-${day.date}`"
            class="schedule-calendar__day-head"
            :class="{ 'schedule-calendar__day-head--today': day.isToday }"
          >
            <span class="schedule-calendar__day-head-label">{{ day.label }}</span>
          </div>
        </div>
      </div>

      <div class="schedule-calendar__body">
        <div class="schedule-calendar__table-wrap">
          <div
            v-if="todayIndex >= 0"
            class="schedule-calendar__today-overlay"
            :style="gridTemplateStyle"
            aria-hidden="true"
          >
            <div class="schedule-calendar__today-bg" :style="{ gridColumn: todayIndex + 2 }" />
          </div>

          <div class="schedule-calendar__grid" :style="gridTemplateStyle">
            <template v-for="(slot, timeIndex) in timeRows" :key="slot.time">
              <div class="schedule-calendar__time" :style="{ gridRow: `span ${slot.rows.length}` }">
                {{ slot.time }}
              </div>

              <template
                v-for="(row, rowIndex) in slot.rows"
                :key="`${slot.time}-${row.employeeId}`"
              >
                <div
                  v-for="block in row.blocks"
                  :key="block.id"
                  class="schedule-calendar__day-cell"
                  :class="{ 'schedule-calendar__day-cell--stacked': rowIndex > 0 }"
                >
                  <div
                    class="schedule-calendar__block"
                    :class="[
                      `schedule-calendar__block--${block.status}`,
                      {
                        'schedule-calendar__block--clickable':
                          selectable && block.status === 'available'
                      },
                      {
                        'schedule-calendar__block--selected': isSelected(
                          block,
                          block.dayDate,
                          slot.time
                        )
                      }
                    ]"
                    :style="
                      blockStyle(block, isSelected(block, block.dayDate, slot.time))
                    "
                    :role="isSelectableSlot(block) ? 'button' : undefined"
                    :tabindex="isSelectableSlot(block) ? 0 : undefined"
                    :aria-label="
                      isSelectableSlot(block) ? 'Свободный слот — быстрая запись' : undefined
                    "
                    @click="onAvailableClick(block, block.dayDate, slot.time)"
                    @keydown.enter.prevent="
                      onAvailableClick(block, block.dayDate, slot.time)
                    "
                    @keydown.space.prevent="
                      onAvailableClick(block, block.dayDate, slot.time)
                    "
                  >
                    <span
                      v-if="block.status === 'unavailable'"
                      class="schedule-calendar__icon schedule-calendar__icon--lock"
                      aria-hidden="true"
                    />
                    <span
                      v-else-if="block.status === 'available'"
                      class="schedule-calendar__icon schedule-calendar__icon--unlock"
                      aria-hidden="true"
                    />
                    <template v-else-if="compact">
                      <span class="schedule-calendar__brand">{{ block.brand }}</span>
                      <span class="schedule-calendar__plate">{{ block.plate }}</span>
                      <span class="schedule-calendar__meta">{{ block.serviceName }}</span>
                      <span class="schedule-calendar__meta">
                        {{ formatSurnameInitial(block.clientName) }}
                      </span>
                    </template>
                    <template v-else>
                      <div class="schedule-calendar__head-row">
                        <span class="schedule-calendar__brand">{{ block.brand }}</span>
                        <span
                          class="schedule-calendar__marker"
                          :style="{ backgroundColor: block.markerColor || '#7A82A0' }"
                          aria-hidden="true"
                        />
                      </div>
                      <span class="schedule-calendar__plate">{{ block.plate }}</span>
                      <span class="schedule-calendar__meta">Клиент: {{ block.clientName }}</span>
                      <span class="schedule-calendar__meta schedule-calendar__meta--service">
                        Услуга: {{ block.serviceName }}
                      </span>
                    </template>
                  </div>
                </div>
              </template>

              <div
                v-if="timeIndex < timeRows.length - 1"
                class="schedule-calendar__divider"
                aria-hidden="true"
              />
            </template>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { storeToRefs } from 'pinia'
import { useQuasar } from 'quasar'
import { scheduleApi } from '@/api/index.js'
import { useScheduleFilterStore } from '@/stores/scheduleFilter.js'
import { formatWeekdayDay } from '@/utils/formatDateRu.js'
import { formatSurnameInitial } from '@/utils/name.js'

const props = defineProps({
  allowedMechanicIds: { type: Array, default: null },
  compact: {
    type: Boolean,
    default: false
  },
  /** Разрешает выбор свободного слота (клик / клавиатура) */
  selectable: {
    type: Boolean,
    default: false
  }
})

const emit = defineEmits(['select-available'])

const COL = {
  time: 48,
  timeGap: 20,
  dayPad: 5
}

const COMPACT_COL = {
  time: 16,
  timeGap: 8,
  dayPad: 5
}

const columnVars = computed(() => {
  const col = props.compact ? COMPACT_COL : COL
  return {
    '--schedule-cal-time': `${col.time}px`,
    '--schedule-cal-time-col': `${col.time + col.timeGap - col.dayPad}px`,
    '--schedule-cal-day-pad': `${col.dayPad}px`
  }
})

const $q = useQuasar()
const mobile = computed(() => $q.screen.width < 768)
const selectedDate = ref(null)
const gridTemplateStyle = computed(() => ({
  gridTemplateColumns: `var(--schedule-cal-time-col) repeat(${mobile.value ? 1 : 7}, minmax(0, 1fr))`
}))

const scheduleFilter = useScheduleFilterStore()
const { weekStart } = storeToRefs(scheduleFilter)

const times = ref([])
const daysData = ref([])
const selectedSlot = ref(null)

const today = new Date()
today.setHours(0, 0, 0, 0)

const weekDays = computed(() =>
  daysData.value.map(day => {
    const date = new Date(`${day.date}T00:00:00`)
    return {
      date: day.date,
      label: formatWeekdayDay(date),
      isToday: date.getTime() === today.getTime(),
      slots: day.slots
    }
  })
)

const selectedDay = computed(
  () =>
    weekDays.value.find(day => day.date === selectedDate.value) ||
    weekDays.value.find(day => day.isToday) ||
    weekDays.value[0]
)
const visibleDays = computed(() => {
  if (!mobile.value) return weekDays.value
  return selectedDay.value ? [selectedDay.value] : []
})
const todayIndex = computed(() => visibleDays.value.findIndex(day => day.isToday))

function emptyCell(dayDate, time, employeeId = '__empty__') {
  return {
    id: `${employeeId}-${dayDate}-${time}-empty`,
    employeeId,
    dayDate,
    time,
    color: 'var(--dvijok-text-secondary)',
    status: 'unavailable'
  }
}

const timeRows = computed(() =>
  times.value.map(time => {
    const employeeIds = []
    const seen = new Set()

    for (const day of visibleDays.value) {
      for (const block of day.slots[time] || []) {
        if (
          !seen.has(block.employeeId) &&
          (props.allowedMechanicIds === null ||
            props.allowedMechanicIds.includes(Number(block.employeeId)))
        ) {
          seen.add(block.employeeId)
          employeeIds.push(block.employeeId)
        }
      }
    }

    const rows = employeeIds
      .map(employeeId => ({
        employeeId,
        blocks: visibleDays.value.map(day => {
          const block = (day.slots[time] || []).find(item => item.employeeId === employeeId)
          return block
            ? { ...block, dayDate: day.date, time }
            : emptyCell(day.date, time, employeeId)
        })
      }))
      .filter(row => row.blocks.some(block => block.status !== 'unavailable'))

    if (rows.length === 0) {
      rows.push({
        employeeId: '__empty__',
        blocks: visibleDays.value.map(day => emptyCell(day.date, time))
      })
    }

    return { time, rows }
  })
)

function blockStyle(block, selected = false) {
  if (block.status === 'unavailable') return null
  if (selected) {
    return {
      backgroundColor: `color-mix(in srgb, ${block.color} 45%, black)`,
      color: block.color
    }
  }
  return {
    backgroundColor: `color-mix(in srgb, ${block.color} 22%, white)`,
    color: block.color
  }
}

function isSelectableSlot(block) {
  return props.selectable && block.status === 'available'
}

function isSelected(block, date, time) {
  if (!props.selectable || !props.compact || block.status !== 'available' || !selectedSlot.value) {
    return false
  }
  return (
    selectedSlot.value.date === date &&
    selectedSlot.value.time === time &&
    selectedSlot.value.employeeId === block.employeeId
  )
}

function onAvailableClick(block, date, time) {
  if (!isSelectableSlot(block) || !date || !time) return
  if (props.compact) {
    selectedSlot.value = {
      date,
      time,
      employeeId: block.employeeId
    }
  }
  emit('select-available', {
    date,
    time,
    employeeId: block.employeeId,
    employeeUserId: block.employeeUserId ?? null,
    employeeName: block.employeeName || '',
    color: block.color
  })
}

function toWeekStartIso(date) {
  const d = date instanceof Date ? date : new Date(date)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

async function loadCalendar() {
  const data = await scheduleApi.calendar({ weekStart: toWeekStartIso(weekStart.value) })
  times.value = data.times || []
  daysData.value = data.days || []
  selectedSlot.value = null
}

watch(weekStart, loadCalendar, { immediate: true })

defineExpose({ reload: loadCalendar })
</script>

<style scoped lang="scss">
.schedule-calendar__days {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  gap: 4px;
  margin-bottom: 8px;
}

.schedule-calendar__days button {
  display: grid;
  place-content: center;
  min-height: 44px;
  padding: 4px 1px;
  border: 1px solid var(--dvijok-text-secondary);
  border-radius: 8px;
  background: var(--dvijok-white);
  color: var(--dvijok-bg-dark);
  font: inherit;
  font-size: 12px;
  cursor: pointer;
}

.schedule-calendar__days button[aria-pressed='true'] {
  border-color: var(--dvijok-bg-dark);
  background: var(--dvijok-bg-dark);
  color: var(--dvijok-white);
}

.schedule-calendar {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
  padding: 0 20px 20px;
}

.schedule-calendar--compact {
  padding: 0;
  border-radius: 10px;
  position: relative;
  isolation: isolate;
  overflow: hidden;
  background: rgba(255, 255, 255, 0.08);
  backdrop-filter: blur(10px);
  -webkit-backdrop-filter: blur(10px);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.14);

  &::before {
    content: '';
    position: absolute;
    inset: 0;
    z-index: 4;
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

  .schedule-calendar__panel {
    background-color: transparent;
  }

  .schedule-calendar__time-head,
  .schedule-calendar__day-head,
  .schedule-calendar__time {
    background-color: transparent;
  }

  .schedule-calendar__time {
    box-shadow: none;
    color: var(--dvijok-white);
    justify-content: center;
    writing-mode: vertical-rl;
    transform: rotate(180deg);
    white-space: nowrap;
  }

  .schedule-calendar__day-head {
    color: var(--dvijok-white);
  }

  .schedule-calendar__today-bg,
  .schedule-calendar__day-head--today::before {
    background-color: var(--dvijok-today);
    border-color: var(--dvijok-today);
  }

  .schedule-calendar__day-cell {
    padding: 5px var(--schedule-cal-day-pad);
  }

  .schedule-calendar__block {
    min-height: 58px;
    padding: 5px;
  }

  .schedule-calendar__brand,
  .schedule-calendar__plate,
  .schedule-calendar__meta {
    font-size: 10px;
    line-height: 12px;
  }
}

.schedule-calendar__panel {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
  overflow: hidden;
  box-sizing: border-box;
  background-color: var(--dvijok-white);
  border-radius: 10px;
}

.schedule-calendar__head {
  flex-shrink: 0;
  padding: 0 10px;
}

.schedule-calendar__body {
  flex: 1;
  min-height: 0;
  overflow-x: hidden;
  overflow-y: auto;
  scrollbar-width: none;
  -ms-overflow-style: none;
}

.schedule-calendar__body::-webkit-scrollbar {
  width: 0;
  height: 0;
  display: none;
}

.schedule-calendar__table-wrap {
  position: relative;
  width: 100%;
  padding: 0 10px 5px;
  box-sizing: border-box;
}

.schedule-calendar__today-overlay,
.schedule-calendar__grid {
  display: grid;
  width: 100%;
  min-width: 0;
}

.schedule-calendar__today-overlay {
  position: absolute;
  top: 0;
  bottom: 5px;
  left: 10px;
  right: 10px;
  width: auto;
  min-width: 0;
  pointer-events: none;
  z-index: 0;
}

.schedule-calendar__today-bg {
  grid-row: 1 / -1;
  box-sizing: border-box;
  background-color: var(--dvijok-choice-active);
  border: 1px solid var(--dvijok-today);
  border-top: none;
  border-radius: 0 0 8px 8px;
}

.schedule-calendar__grid {
  position: relative;
  z-index: 1;
}

.schedule-calendar__time-head,
.schedule-calendar__day-head {
  position: relative;
  box-sizing: border-box;
  background-color: var(--dvijok-white);
}

.schedule-calendar__day-head {
  padding: 5px var(--schedule-cal-day-pad) 20px;
  font-weight: 600;
  font-size: 14px;
  line-height: 17px;
  color: var(--dvijok-link-hover);
  text-align: center;
}

.schedule-calendar__day-head--today::before {
  content: '';
  position: absolute;
  inset: 0;
  box-sizing: border-box;
  background-color: var(--dvijok-choice-active);
  border: 1px solid var(--dvijok-today);
  border-bottom: none;
  border-radius: 8px 8px 0 0;
  pointer-events: none;
}

.schedule-calendar__day-head-label {
  position: relative;
  z-index: 1;
}

.schedule-calendar__time-head {
  padding-top: 5px;
}

.schedule-calendar__time-head,
.schedule-calendar__time {
  width: var(--schedule-cal-time);
}

.schedule-calendar__time {
  display: flex;
  align-items: center;
  justify-content: flex-start;
  font-weight: 600;
  font-size: 12px;
  line-height: 15px;
  color: var(--dvijok-text-secondary);
  position: sticky;
  left: 10px;
  z-index: 2;
  background-color: var(--dvijok-white);
  box-shadow: -10px 0 0 var(--dvijok-white);
}

.schedule-calendar__day-cell {
  display: flex;
  flex-direction: column;
  min-width: 0;
  padding: 10px var(--schedule-cal-day-pad);
}

.schedule-calendar__day-cell--stacked {
  padding-top: 0;
}

.schedule-calendar__block {
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: stretch;
  justify-content: center;
  min-width: 0;
  min-height: 84px;
  padding: 10px;
  box-sizing: border-box;
  border-radius: 8px;
  border: 1px solid;
}

.schedule-calendar__block--unavailable {
  align-items: center;
  background-color: var(--dvijok-white);
  border-color: var(--dvijok-text-secondary);
}

.schedule-calendar__block--available,
.schedule-calendar__block--busy {
  border-color: var(--dvijok-white);
}

.schedule-calendar__block--available {
  align-items: center;
}

.schedule-calendar__block--clickable {
  cursor: pointer;

  &:hover {
    filter: brightness(0.97);
  }

  &:focus-visible {
    outline: 2px solid var(--dvijok-blue-primary);
    outline-offset: 2px;
  }
}

.schedule-calendar--compact .schedule-calendar__block--selected {
  .schedule-calendar__icon--unlock {
    background-color: #fff;
  }
}

.schedule-calendar__head-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  width: 100%;
  min-width: 0;
}

.schedule-calendar__head-row .schedule-calendar__brand {
  min-width: 0;
  flex: 1;
}

.schedule-calendar__marker {
  flex-shrink: 0;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  border: 1px solid #fff;
  box-sizing: border-box;
}

.schedule-calendar__icon {
  display: block;
  flex-shrink: 0;
  mask-repeat: no-repeat;
  mask-position: center;
  mask-size: contain;
  -webkit-mask-repeat: no-repeat;
  -webkit-mask-position: center;
  -webkit-mask-size: contain;
}

.schedule-calendar__icon--lock {
  width: 13px;
  height: 15px;
  background-color: var(--dvijok-text-secondary);
  mask-image: url('/admin/icons/schedule/lock.svg');
  -webkit-mask-image: url('/admin/icons/schedule/lock.svg');
}

.schedule-calendar__icon--unlock {
  width: 17px;
  height: 14px;
  background-color: currentColor;
  mask-image: url('/admin/icons/schedule/unlock.svg');
  -webkit-mask-image: url('/admin/icons/schedule/unlock.svg');
}

.schedule-calendar__brand,
.schedule-calendar__plate {
  font-weight: 700;
  color: inherit;
  overflow-wrap: anywhere;
  word-break: break-word;
}

.schedule-calendar__brand {
  font-size: 14px;
  line-height: 17px;
}

.schedule-calendar__plate {
  font-size: 11px;
  line-height: 13px;
}

.schedule-calendar__meta {
  font-weight: 500;
  font-size: 12px;
  line-height: 15px;
  color: inherit;
  overflow-wrap: anywhere;
  word-break: break-word;
}

.schedule-calendar__meta--service {
  font-weight: 400;
}

.schedule-calendar__divider {
  grid-column: 1 / -1;
  width: calc(100% + 20px);
  margin: 0 -10px;
  border: none;
  border-top: 1px dashed var(--dvijok-text-secondary);
  box-sizing: border-box;
}
</style>
