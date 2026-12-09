<template>
  <form class="dash-action-form" @submit.prevent="$emit('save')">
    <h2>Назначить действие</h2>
    <p v-if="name" class="dash-muted">{{ name }}</p>
    <label
      >Действие
      <select v-model="draft.kind" required>
        <option v-for="action in actions" :key="action.value" :value="action.value">{{
          action.label
        }}</option>
      </select>
    </label>
    <label
      >Ответственный
      <select v-model="draft.assignee" required>
        <option value="" disabled>Выберите сотрудника</option>
        <option v-for="person in employees" :key="person.id" :value="person.id">{{
          person.name
        }}</option>
      </select>
    </label>
    <label
      >Срок
      <input v-model="draft.due" type="datetime-local" required />
    </label>
    <p v-if="error" class="dash-error" role="alert">{{ error }}</p>
    <button class="dash-primary" type="submit" :disabled="saving || !draft.assignee || !draft.due">
      {{ saving ? 'Сохраняем…' : 'Сохранить' }}
    </button>
  </form>
</template>

<script setup>
import { actions } from './labels.js'
defineProps({
  draft: { type: Object, required: true },
  employees: { type: Array, required: true },
  name: { type: String, default: '' },
  error: { type: String, default: '' },
  saving: Boolean
})
defineEmits(['save'])
</script>

<style scoped>
.dash-action-form,
.dash-action-form label {
  display: grid;
  gap: 7px;
}
.dash-action-form {
  gap: 16px;
}
.dash-action-form h2,
.dash-action-form p {
  margin: 0;
}
.dash-action-form label {
  font-weight: 600;
}
.dash-action-form input,
.dash-action-form select {
  width: 100%;
}
</style>
