<template>
  <div v-if="bars?.length" class="capacity">
    <div class="y-axis" aria-hidden="true">
      <span v-for="tick in ticks" :key="tick">{{ tick }}</span>
    </div>
    <div class="plot">
      <div class="plot-grid" aria-hidden="true"><span v-for="tick in ticks" :key="tick" /></div>
      <div class="series" :class="{ 'series--wide': bars.length > 12 }">
        <div v-for="bar in bars" :key="bar.label" class="column">
          <div
            class="stack"
            role="img"
            :aria-label="`${bar.label} · занято ${hours(bar.busy_minutes)} ч, свободно ${hours(bar.free_minutes)} ч`"
            :title="`${bar.label} · занято ${hours(bar.busy_minutes)} ч, свободно ${hours(bar.free_minutes)} ч`"
          >
            <div class="free" :style="{ height: percent(bar.free_minutes) }">
              <span v-if="bar.free_minutes > scale * 0.11">{{ hours(bar.free_minutes) }}</span>
            </div>
            <div class="busy" :style="{ height: percent(bar.busy_minutes) }">
              <span v-if="bar.busy_minutes > scale * 0.11">{{ hours(bar.busy_minutes) }}</span>
            </div>
          </div>
          <span class="time">{{ bar.label }}</span>
        </div>
      </div>
    </div>
    <div class="legend"><span>Занято, ч</span><span>Свободно, ч</span></div>
  </div>
  <p v-else class="dash-empty">{{
    bars ? 'На этот период нет рабочего времени' : 'Нет доступа к расписанию'
  }}</p>
</template>

<script setup>
import { computed } from 'vue'
const props = defineProps({ bars: { type: Array, default: null } })
const scale = computed(() => {
  const maximum = Math.max(
    1,
    ...(props.bars || []).map(bar => (bar.busy_minutes + bar.free_minutes) / 60)
  )
  return Math.ceil(maximum / 4) * 4 * 60
})
const ticks = computed(() => [1, 0.75, 0.5, 0.25, 0].map(value => (value * scale.value) / 60))
const percent = value => `${(value / scale.value) * 100}%`
const hours = value =>
  new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 1 }).format(value / 60)
</script>

<style scoped>
.capacity {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  column-gap: 9px;
  row-gap: 6px;
  margin-top: 12px;
}
.y-axis {
  height: 171px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  text-align: right;
  font-size: 11px;
  color: #53658b;
}
.plot {
  position: relative;
  min-width: 0;
  overflow-x: auto;
}
.plot-grid {
  position: absolute;
  inset: 5px 0 auto;
  height: 160px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
}
.plot-grid span {
  border-top: 1px solid #dfe5f4;
}
.series {
  display: flex;
  gap: clamp(5px, 1.65vw, 22px);
  min-width: max(100%, 265px);
  height: 195px;
  align-items: flex-start;
  position: relative;
  padding-inline: 5px;
}
.series--wide {
  min-width: max(100%, 980px);
}
.column {
  flex: 1;
  min-width: 25px;
  text-align: center;
}
.stack {
  height: 165px;
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
  width: 100%;
  max-width: 64px;
  margin: auto;
}
.stack > div {
  display: grid;
  place-items: center;
  font-size: 11px;
  font-weight: 650;
}
.stack span {
  line-height: 1;
}
.free {
  background: #c8d5fa;
  color: #142a64;
  border-radius: 6px 6px 0 0;
}
.busy {
  background: #1c52dd;
  color: white;
}
.busy:first-child {
  border-radius: 6px 6px 0 0;
}
.time {
  font-size: 11px;
  white-space: nowrap;
  color: #53658b;
}
.legend {
  grid-column: 2;
  display: flex;
  justify-content: center;
  flex-wrap: wrap;
  gap: 7px 21px;
  font-size: 12px;
}
.legend span::before {
  content: '';
  display: inline-block;
  vertical-align: middle;
  width: 9px;
  height: 9px;
  border-radius: 100%;
  margin-right: 6px;
  background: #1c52dd;
}
.legend span:last-child::before {
  background: #c8d5fa;
}
</style>
