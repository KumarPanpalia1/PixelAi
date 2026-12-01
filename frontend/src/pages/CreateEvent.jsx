import { useState } from 'react'
import { ArrowLeft, ArrowRight, Aperture, CalendarDays, LoaderCircle } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import api from '../services/api'

export default function CreateEvent() {
  const navigate = useNavigate()
  const [form, setForm] = useState({ name: '', description: '', event_date: '' })
  const [errorMessage, setErrorMessage] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const onSubmit = async (event) => {
    event.preventDefault()
    setErrorMessage('')
    setSubmitting(true)
    try {
      const { data } = await api.post('/events', {
        ...form,
        event_date: form.event_date || null,
      })
      navigate(`/events/${data.event.id}`, {
        replace: true,
        state: { accessToken: data.access_token, justCreated: true },
      })
    } catch (error) {
      setErrorMessage(error.response?.data?.error || 'Could not create your event. Please try again.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <main className="workspace">
      <header className="workspace-nav">
        <Link className="wordmark" to="/"><span className="brand-icon"><Aperture size={18} /></span><span>pixel<span className="wordmark-ai">ai</span></span></Link>
        <Link className="quiet-link" to="/dashboard"><ArrowLeft size={15} /> Back to events</Link>
      </header>
      <section className="form-page">
        <span className="eyebrow">A PLACE FOR THE GOOD STUFF</span>
        <h1>Create an event.</h1>
        <p className="form-page-intro">Start with the details. You&apos;ll get a private guest link to share when you&apos;re ready.</p>
        {errorMessage && <p className="form-alert" role="alert">{errorMessage}</p>}
        <form className="event-form" onSubmit={onSubmit}>
          <label>Event name<input name="name" value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} maxLength={160} placeholder="Avery & Jordan’s wedding" required /></label>
          <label>Description <span className="optional-label">OPTIONAL</span><textarea name="description" rows="4" maxLength={5000} value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} placeholder="A little about the day, the people, or what guests should know." /></label>
          <label>Event date <span className="optional-label">OPTIONAL</span><span className="date-input-wrap"><CalendarDays size={16} /><input type="date" name="event_date" value={form.event_date} onChange={(event) => setForm({ ...form, event_date: event.target.value })} /></span></label>
          <div className="form-info"><span>01</span><p>Your guest link is private and can be replaced at any time. Upload and organize photos as soon as your event is created.</p></div>
          <button className="primary-button form-submit" type="submit" disabled={submitting}>{submitting ? <><LoaderCircle className="spin" size={17} /> Creating…</> : <>Create event <ArrowRight size={16} /></>}</button>
        </form>
      </section>
    </main>
  )
}
