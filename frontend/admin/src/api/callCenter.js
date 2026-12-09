import { http } from '@dvijok/shared/api/http.js'

const base = '/call-center'
const call = id => `${base}/calls/${id}`

export const callCenterApi = {
  list(filters) {
    const params = new URLSearchParams()
    for (const [key, value] of Object.entries(filters)) {
      if (Array.isArray(value)) value.forEach(item => params.append(key, item))
      else if (value !== '' && value != null) params.set(key, value)
    }
    return http.get(`${base}/calls?${params}`)
  },
  meta: () => http.get(`${base}/meta`),
  detail: id => http.get(call(id)),
  searchClients: query => http.get(`${base}/clients`, { params: { query } }),
  linkClient: (id, client_id) => http.put(`${call(id)}/client`, { client_id }),
  createClient: (id, name) => http.post(`${call(id)}/client`, { name }),
  savePhone(clientId, phoneId, data) {
    const path = `${base}/clients/${clientId}/phones`
    return phoneId === null ? http.post(path, data) : http.put(`${path}/${phoneId}`, data)
  },
  callback: (id, data) => http.put(`${call(id)}/callback`, data),
  result: (id, data) => http.post(`${call(id)}/callback/result`, data),
  tags: (id, tags) => http.put(`${call(id)}/tags`, { tags }),
  linkOrder: (id, order_id) => http.put(`${call(id)}/order`, { order_id }),
  book: (id, draft) => http.post(`${call(id)}/order`, draft),
  order: id => http.get(`${call(id)}/order`),
  recording: id => http.raw(`${call(id)}/recording`),
  reanalyze: id => http.post(`${call(id)}/reanalyze`),
  telephony: () => http.get(`${base}/telephony`),
  saveTelephony: sip_domain => http.put(`${base}/telephony`, { sip_domain }),
  importCalls: calls => http.post(`${base}/import`, { calls }),
  rotateKey: () => http.post(`${base}/telephony/key`)
}
