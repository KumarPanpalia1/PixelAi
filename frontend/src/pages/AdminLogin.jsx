import { useState } from 'react'
import { Aperture, ArrowLeft, ArrowRight, LoaderCircle } from 'lucide-react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/useAuth'

function getErrorMessage(error) {
  return error.response?.data?.error || 'We could not reach PixelAi. Please try again.'
}

export default function AdminLogin({ mode = 'login' }) {
  const isRegister = mode === 'register'
  const { admin, loading, login, register } = useAuth()
  const navigate = useNavigate()
  const [form, setForm] = useState({ name: '', email: '', password: '' })
  const [errorMessage, setErrorMessage] = useState('')
  const [submitting, setSubmitting] = useState(false)

  if (!loading && admin) return <Navigate to="/dashboard" replace />

  const onChange = (event) => {
    setForm((current) => ({ ...current, [event.target.name]: event.target.value }))
  }

  const onSubmit = async (event) => {
    event.preventDefault()
    setErrorMessage('')
    setSubmitting(true)
    try {
      if (isRegister) {
        await register(form)
      } else {
        await login({ email: form.email, password: form.password })
      }
      navigate('/dashboard', { replace: true })
    } catch (error) {
      setErrorMessage(getErrorMessage(error))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <main className="account-page">
      <Link to="/" className="account-back"><ArrowLeft size={15} /> Back to PixelAi</Link>
      <section className="account-card">
        <Link className="wordmark account-brand" to="/">
          <span className="brand-icon"><Aperture size={18} /></span>
          <span>pixel<span className="wordmark-ai">ai</span></span>
        </Link>
        <span className="eyebrow">{isRegister ? 'FOR THE PEOPLE BEHIND THE CAMERA' : 'YOUR EVENT WORKSPACE'}</span>
        <h1>{isRegister ? 'Start with a moment.' : 'Welcome back.'}</h1>
        <p className="account-intro">
          {isRegister
            ? 'Create an organizer account to set up and share your first event.'
            : 'Sign in to pick up where you left off.'}
        </p>
        {errorMessage && <p className="form-alert" role="alert">{errorMessage}</p>}
        <form className="account-form" onSubmit={onSubmit}>
          {isRegister && (
            <label>
              Your name
              <input name="name" value={form.name} onChange={onChange} autoComplete="name" maxLength={100} required />
            </label>
          )}
          <label>
            Email address
            <input name="email" type="email" value={form.email} onChange={onChange} autoComplete="email" maxLength={254} required />
          </label>
          <label>
            Password
            <input
              name="password"
              type="password"
              value={form.password}
              onChange={onChange}
              autoComplete={isRegister ? 'new-password' : 'current-password'}
              minLength={isRegister ? 12 : 1}
              required
            />
            {isRegister && <span className="field-note">Use at least 12 characters.</span>}
          </label>
          <button className="primary-button account-submit" type="submit" disabled={submitting}>
            {submitting ? <><LoaderCircle className="spin" size={17} /> One moment…</> : <>{isRegister ? 'Create organizer account' : 'Sign in'} <ArrowRight size={16} /></>}
          </button>
        </form>
        <p className="account-switch">
          {isRegister ? 'Already have an account?' : 'New to PixelAi?'}{' '}
          <Link to={isRegister ? '/login' : '/register'}>{isRegister ? 'Sign in' : 'Create an account'}</Link>
        </p>
        <p className="privacy-note">Your event links are private by default. Share them only with the people you choose.</p>
      </section>
    </main>
  )
}
