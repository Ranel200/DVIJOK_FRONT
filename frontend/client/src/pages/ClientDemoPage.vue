<template>
  <q-page class="client-demo">
    <ClientHeader title="История обслуживания" subtitle="Демо-кабинет автовладельца" />

    <div class="client-demo__content">
      <AppBlock title="BMW 320i" subtitle="2018 · Т 375 СТ 00 · 78 840 км">
        <p>Пример истории обслуживания с тестовыми заказами и документами.</p>
      </AppBlock>

      <section v-for="visit in demoVisits" :key="visit.orderNumber" class="client-demo__visit">
        <h2>{{ visit.month }}</h2>
        <HistoryCard
          :title="visit.title"
          status="completed"
          car-brand="BMW 320i"
          car-plate="Т 375 СТ 00"
          service-name="Движок · Демо"
          service-address=""
          :master="visit.master"
          :datetime="visit.datetime"
          :amount="visit.amount"
          :order-number="visit.orderNumber"
          order-ready
          @open-order="openDocument(visit.file)"
        />
      </section>

      <RouterLink class="client-demo__login" :to="{ name: 'login' }">
        Войти в свой кабинет
      </RouterLink>
    </div>
  </q-page>
</template>

<script setup>
import ClientHeader from '@/components/layout/ClientHeader.vue'
import AppBlock from '@/components/ui/AppBlock.vue'
import HistoryCard from '@/components/home/HistoryCard.vue'
import { demoVisits } from '@/constants/demoVisits.js'

function openDocument(file) {
  window.open(`/client/demo-documents/${file}`, '_blank', 'noopener,noreferrer')
}
</script>

<style scoped lang="scss">
.client-demo__content {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 20px;
  max-width: 760px;
  margin: 0 auto;
  padding: 25px 15px;
}

.client-demo__visit h2 {
  margin: 0 0 10px;
  color: var(--dvijok-text-secondary);
  font-size: 15px;
  line-height: 1.4;
}

.client-demo__content p {
  margin: 0;
}

.client-demo__login {
  justify-self: start;
  color: var(--dvijok-link);
}
</style>
