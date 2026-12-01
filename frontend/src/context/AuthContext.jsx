import { useEffect, useState } from 'react'
import api from '../services/api'
import { AuthContext } from './auth-context'

export function AuthProvider({ children }) {
  const [admin, setAdmin] = useState(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let active = true
    api.get('/auth/me')
      .then(({ data }) => {
        if (active) setAdmin(data.admin)
      })
      .catch((error) => {
        if (active && error.response?.status !== 401) setAdmin(null)
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [])

  const login = async (credentials) => {
    const { data } = await api.post('/auth/login', credentials)
    setAdmin(data.admin)
    return data.admin
  }

  const register = async (details) => {
    const { data } = await api.post('/auth/register', details)
    setAdmin(data.admin)
    return data.admin
  }

  const logout = async () => {
    await api.post('/auth/logout')
    setAdmin(null)
  }

  return <AuthContext.Provider value={{ admin, loading, login, register, logout }}>{children}</AuthContext.Provider>
}
