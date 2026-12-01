import { useEffect, useState } from 'react'
import { Aperture, ArrowRight, CalendarDays, Check, Image, LoaderCircle, LogOut, Plus, TriangleAlert } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import api from '../services/api'
import { useAuth } from '../context/useAuth'

function formatDate(value) {
  if (!value) return 'Date to be announced'
  return new Date(`${value}T12:00:00`).toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'long',
    day: 'numeric',
  })
}

export default function AdminDashboard() {
  const { admin, logout } = useAuth()
  const navigate = useNavigate()
  const [events, setEvents] = useState([])
  const [summary, setSummary] = useState({
    total_events: 0,
    total_photos: 0,
    processing_photos: 0,
    processed_photos: 0,
    failed_photos: 0,
  })
  const [loading, setLoading] = useState(true)
  const [errorMessage, setErrorMessage] = useState('')
  const [signingOut, setSigningOut] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    api.get('/events', { signal: controller.signal })
      .then(({ data }) => {
        setEvents(data.events)
        setSummary(data.summary)
      })
      .catch((error) => {
        if (!controller.signal.aborted) {
          setErrorMessage(error.response?.data?.error || 'Could not load your events. Please refresh.')
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    if (loading || summary.processing_photos === 0) return undefined

    let active = true
    const refresh = () => {
      api.get('/events')
        .then(({ data }) => {
          if (!active) return
          setEvents(data.events)
          setSummary(data.summary)
        })
        .catch((error) => {
          if (active) {
            setErrorMessage(error.response?.data?.error || 'Could not refresh photo processing progress.')
          }
        })
    }
    const interval = window.setInterval(refresh, 3000)
    return () => {
      active = false
      window.clearInterval(interval)
    }
  }, [loading, summary.processing_photos])

  const signOut = async () => {
    setSigningOut(true)
    try {
      await logout()
      navigate('/login', { replace: true })
    } catch (error) {
      setErrorMessage(error.response?.data?.error || 'Could not sign out. Please try again.')
      setSigningOut(false)
    }
  }

  return (
    <main className="workspace">
      <header className="workspace-nav">
        <Link className="wordmark" to="/"><span className="brand-icon"><Aperture size={18} /></span><span>pixel<span className="wordmark-ai">ai</span></span></Link>
        <div className="workspace-nav-right">
          <span className="admin-greeting">{admin?.name}</span>
          <button className="quiet-button" type="button" onClick={signOut} disabled={signingOut} aria-label="Sign out"><LogOut size={16} /><span>Sign out</span></button>
        </div>
      </header>

      <section className="workspace-content">
        <div className="dashboard-heading">
          <div><span className="eyebrow">YOUR EVENT STUDIO</span><h1>Good things happen here.</h1><p>Bring your event together, then give everyone a way to find their moments.</p></div>
          <Link className="primary-button" to="/events/new"><Plus size={17} /> Create an event</Link>
        </div>

        {errorMessage && <p className="form-alert" role="alert">{errorMessage}</p>}

        <div className="stats-grid">
          <article className="stat-card"><span className="stat-icon"><CalendarDays size={18} /></span><span className="stat-value">{loading ? '—' : summary.total_events}</span><span className="stat-label">Events</span></article>
          <article className="stat-card"><span className="stat-icon"><Image size={18} /></span><span className="stat-value">{loading ? '—' : summary.total_photos}</span><span className="stat-label">Photos uploaded</span></article>
          <article className="stat-card"><span className="stat-icon"><LoaderCircle size={18} /></span><span className="stat-value">{loading ? '—' : summary.processing_photos}</span><span className="stat-label">In processing</span></article>
          <article className="stat-card"><span className="stat-icon"><Check size={18} /></span><span className="stat-value">{loading ? '—' : summary.processed_photos}</span><span className="stat-label">Processed</span></article>
          <article className="stat-card"><span className="stat-icon"><TriangleAlert size={18} /></span><span className={`stat-value ${summary.failed_photos ? 'failed-count' : ''}`}>{loading ? '—' : summary.failed_photos}</span><span className="stat-label">Need attention</span></article>
        </div>

        <section className="event-list-section">
          <div className="list-heading"><div><span className="eyebrow">YOUR COLLECTION</span><h2>Your events</h2></div><span className="list-count">{events.length} {events.length === 1 ? 'event' : 'events'}</span></div>
          {loading ? (
            <div className="empty-panel">Loading your events…</div>
          ) : events.length === 0 ? (
            <div className="empty-panel empty-create"><span className="empty-icon"><CalendarDays size={22} /></span><h3>Your next event starts here.</h3><p>Create an event to get a private, shareable link for your guests.</p><Link className="text-link" to="/events/new">Create your first event <ArrowRight size={15} /></Link></div>
          ) : (
            <div className="event-list">
              {events.map((event) => (
                <Link className="event-row" key={event.id} to={`/events/${event.id}`}>
                  <span className="event-date-icon"><CalendarDays size={18} /></span>
                  <span className="event-row-main"><strong>{event.name}</strong><small>{formatDate(event.event_date)}</small></span>
                  <span className={`event-state ${event.is_active ? 'is-active' : 'is-inactive'}`}><span />{event.is_active ? 'Guest link active' : 'Guest link paused'}</span>
                  <ArrowRight className="event-row-arrow" size={16} />
                </Link>
              ))}
            </div>
          )}
        </section>
        <p className="milestone-note">Photos are processed in the background. Guests can search event photos with a selfie after the organizer enables face processing.</p>
      </section>
    </main>
  )
}
