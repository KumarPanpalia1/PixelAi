import axios from 'axios'

let csrfToken = null
let csrfRequest = null
const apiBaseUrl = import.meta.env.VITE_API_BASE_URL || '/api'

const api = axios.create({
  baseURL: apiBaseUrl,
  timeout: 5000,
  withCredentials: true,
  headers: {
    Accept: 'application/json',
  },
})

api.interceptors.request.use(async (config) => {
  if (['get', 'head', 'options'].includes(config.method?.toLowerCase())) {
    return config
  }

  if (!csrfToken) {
    csrfRequest ||= api.get('/auth/csrf')
      .then(({ data }) => {
        csrfToken = data.csrf_token
      })
      .finally(() => {
        csrfRequest = null
      })
    await csrfRequest
  }

  config.headers.set('X-CSRF-Token', csrfToken)
  return config
})

api.interceptors.response.use((response) => {
  if (['/auth/login', '/auth/register'].includes(response.config.url)) {
    csrfToken = response.data.csrf_token
  } else if (response.config.url === '/auth/logout') {
    csrfToken = null
  }
  return response
})

export function getApiAssetUrl(path) {
  return `${apiBaseUrl.replace(/\/+$/, '')}/${path.replace(/^\/+/, '')}`
}

export function getHealth(config = {}) {
  return api.get('/health', config)
}

export default api
