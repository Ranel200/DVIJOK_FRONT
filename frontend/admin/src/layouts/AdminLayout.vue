<template>
  <q-layout view="lHh Lpr lFf" class="admin-layout">
    <AdminSidebar v-model="menuOpen" />

    <q-page-container>
      <router-view />
    </q-page-container>

    <q-footer v-if="$q.screen.width < 768" class="admin-mobile-footer">
      <nav class="admin-mobile-nav" aria-label="Основная навигация">
        <router-link
          v-for="item in quickNavigation"
          :key="item.to.name"
          :to="item.to"
          class="admin-mobile-nav__item"
          exact-active-class="admin-mobile-nav__item--active"
        >
          <q-icon v-if="item.materialIcon" :name="item.materialIcon" size="21px" aria-hidden="true" />
          <img v-else :src="item.icon" alt="" />
          <span>{{ item.label }}</span>
        </router-link>
        <button
          type="button"
          class="admin-mobile-nav__item"
          :class="{ 'admin-mobile-nav__item--active': menuOpen }"
          :aria-expanded="menuOpen"
          @click="menuOpen = !menuOpen"
        >
          <q-icon name="more_horiz" size="21px" aria-hidden="true" />
          <span>Ещё</span>
        </button>
      </nav>
    </q-footer>
  </q-layout>
</template>

<script setup>
import { computed, ref } from 'vue'
import AdminSidebar from '@/components/layout/AdminSidebar.vue'
import { adminNavigation } from '@/constants/navigation.js'
import { useAuthStore } from '@/stores/auth.js'

const authStore = useAuthStore()
const menuOpen = ref(false)
const quickRoutes = ['dashboard', 'schedule', 'crm']
const quickNavigation = computed(() =>
  adminNavigation.filter(
    item => quickRoutes.includes(item.to.name) && authStore.canAccess(item.to.name)
  )
)
</script>

<style scoped lang="scss">
.admin-mobile-footer {
  background: var(--dvijok-bg-dark);
}

.admin-mobile-nav {
  display: flex;
  min-height: var(--admin-mobile-nav-height);
  padding: 4px 8px calc(4px + env(safe-area-inset-bottom, 0px));
}

.admin-mobile-nav__item {
  display: flex;
  flex: 1;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  min-width: 0;
  min-height: 44px;
  gap: 4px;
  padding: 4px 2px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--dvijok-white);
  font: inherit;
  font-size: 11px;
  text-decoration: none;
  cursor: pointer;
}

.admin-mobile-nav__item--active {
  background: var(--dvijok-blue-primary);
}

.admin-mobile-nav__item img {
  width: 21px;
  height: 21px;
}
</style>
