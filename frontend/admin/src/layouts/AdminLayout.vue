<template>
  <q-layout view="lHh Lpr lFf" class="admin-layout">
    <AdminSidebar :mobile="mobile" v-model="menuOpen" />

    <q-page-container>
      <router-view />
    </q-page-container>

    <q-footer v-if="mobile" class="admin-mobile-footer">
      <nav class="admin-mobile-nav" aria-label="Основная навигация">
        <router-link
          v-for="item in quickNavigation"
          :key="item.to.name"
          :to="item.to"
          class="admin-mobile-nav__item"
          exact-active-class="admin-mobile-nav__item--active"
          @click="menuOpen = false"
        >
          <img :src="item.icon" alt="" />
          <span>{{ item.label }}</span>
        </router-link>
        <button
          type="button"
          class="admin-mobile-nav__item"
          :class="{ 'admin-mobile-nav__item--active': menuOpen }"
          :aria-expanded="menuOpen"
          aria-controls="admin-menu"
          @click="menuOpen = !menuOpen"
        >
          <span class="admin-mobile-nav__dots" aria-hidden="true">···</span>
          <span>Ещё</span>
        </button>
      </nav>
    </q-footer>
  </q-layout>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useQuasar } from 'quasar'
import AdminSidebar from '@/components/layout/AdminSidebar.vue'
import { adminNavigation } from '@/constants/navigation.js'
import { useAuthStore } from '@/stores/auth.js'

const $q = useQuasar()
const authStore = useAuthStore()
const mobile = computed(() => $q.screen.width < 768)
const menuOpen = ref(false)
const quickRoutes = ['schedule', 'crm', 'tasks']
const quickNavigation = computed(() =>
  adminNavigation.filter(
    item => quickRoutes.includes(item.to.name) && authStore.canAccess(item.to.name)
  )
)

watch(mobile, () => {
  menuOpen.value = false
})
</script>

<style scoped lang="scss">
.admin-mobile-footer {
  background: var(--dvijok-bg-dark);
}

.admin-mobile-nav {
  display: flex;
  min-height: var(--admin-mobile-nav-height);
  padding: 4px 8px max(4px, env(safe-area-inset-bottom));
  align-items: stretch;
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

.admin-mobile-nav__dots {
  height: 21px;
  font-size: 24px;
  line-height: 21px;
}
</style>
