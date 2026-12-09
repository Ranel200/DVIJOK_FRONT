import { http } from '@dvijok/shared/api/http.js'

const base = '/avito'
const chat = id => `${base}/chats/${id}`
const profile = id => `${base}/profiles/${id}`

export const avitoApi = {
  profiles: () => http.get(`${base}/profiles`),
  employees: () => http.get(`${base}/employees`),
  mechanics: () => http.get(`${base}/mechanics`),
  saveProfile: (id, data) =>
    id ? http.put(profile(id), data) : http.post(`${base}/profiles`, data),
  connect: id => http.post(`${profile(id)}/connect`),
  pull: (id, data) => http.post(`${profile(id)}/pull`, data),
  importHistory: (id, chats) => http.post(`${profile(id)}/import`, { chats }),
  list: params => http.get(`${base}/chats`, { params }),
  detail: (id, before) => http.get(chat(id), { params: { before } }),
  state: (id, action) => http.put(`${chat(id)}/state`, { action }),
  branch: (id, branch) => http.put(`${chat(id)}/branch`, { branch }),
  send: (id, text, operation_key) => http.post(`${chat(id)}/messages`, { text, operation_key }),
  retry: (id, messageId) => http.post(`${chat(id)}/messages/${messageId}/retry`),
  clients: query => http.get(`${base}/clients`, { params: { query } }),
  createClient: (id, data) => http.post(`${chat(id)}/client`, data),
  linkClient: (id, client_id) => http.put(`${chat(id)}/client`, { client_id }),
  linkOrder: (id, order_id) => http.put(`${chat(id)}/order`, { order_id }),
  book: (id, data) => http.post(`${chat(id)}/order`, data),
  clientHistory: id => http.get(`${base}/history/clients/${id}`),
  orderHistory: id => http.get(`${base}/history/orders/${id}`)
}
