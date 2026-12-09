import { http } from '@dvijok/shared/api/http.js'

const base = '/dashboard'
const journey = key => `${base}/journeys/${key}`
const query = values =>
  Object.fromEntries(Object.entries(values).filter(([, value]) => value !== '' && value != null))

export const dashboardApi = {
  summary: filters => http.get(`${base}/summary`, { params: query(filters) }),
  list: filters => http.get(`${base}/journeys`, { params: query(filters) }),
  detail: (key, filters) => http.get(journey(key), { params: query(filters) }),
  metric: (key, filters) => http.get(`${base}/metrics/${key}`, { params: query(filters) }),
  staff: filters => http.get(`${base}/staff`, { params: query(filters) }),
  action: (key, data, filters) =>
    http.post(`${journey(key)}/actions`, data, { params: query(filters) }),
  milestone: (key, data, filters) =>
    http.put(`${journey(key)}/milestone`, data, { params: query(filters) }),
  merge: (key, data, filters) =>
    http.post(`${journey(key)}/merge`, data, { params: query(filters) }),
  importPayments: data => http.post(`${base}/accounting/import`, data)
}
