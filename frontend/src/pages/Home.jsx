import { useEffect, useState } from 'react'
import { ArrowDownRight, ArrowUpRight, Aperture, Check, Circle, ScanFace, Sparkles } from 'lucide-react'
import { Link } from 'react-router-dom'
import { getHealth } from '../services/api'
import '../App.css'

const initialHealth = {
  api: 'checking',
  database: 'checking',
  pgvector: 'checking',
  redis: 'checking',
}

function StatusIndicator({ status }) {
  const isReady = status === 'ready' || status === 'connected' || status === 'ok'
  const isChecking = status === 'checking'
  const label = isChecking
    ? 'Checking'
    : isReady
      ? 'Connected'
      : status === 'not_installed'
        ? 'Extension missing'
        : 'Unavailable'

  return (
    <span className={`status-pill ${isReady ? 'is-ready' : ''} ${isChecking ? 'is-checking' : ''}`}>
      {isReady ? <Check size={13} strokeWidth={2.5} /> : <Circle size={8} fill="currentColor" />}
      {label}
    </span>
  )
}

function App() {
  const [health, setHealth] = useState(initialHealth)
  const [checkedAt, setCheckedAt] = useState(null)

  useEffect(() => {
    const controller = new AbortController()

    getHealth({ signal: controller.signal })
      .then(({ data }) => {
        setHealth({
          api: data.services.api,
          database: data.services.database,
          pgvector: data.services.pgvector,
          redis: data.services.redis,
        })
        setCheckedAt(new Date())
      })
      .catch((error) => {
        if (!controller.signal.aborted) {
          const services = error.response?.data?.services
          setHealth(services || { api: 'unavailable', database: 'unknown', pgvector: 'unknown', redis: 'unknown' })
          setCheckedAt(new Date())
        }
      })

    return () => controller.abort()
  }, [])

  return (
    <main className="page-shell">
      <header className="topbar">
        <a className="wordmark" href="/" aria-label="PixelAi home">
          <span className="brand-icon"><Aperture size={19} strokeWidth={2.1} /></span>
          <span>pixel<span className="wordmark-ai">ai</span></span>
        </a>
        <span className="topbar-note"><span className="topbar-dot" /> A new way to find your moments</span>
        <Link className="topbar-link" to="/login">
          Organizer sign in <ArrowUpRight size={14} />
        </Link>
      </header>

      <section className="hero">
        <div className="hero-copy">
          <span className="eyebrow"><Sparkles size={14} /> A little more you in every memory</span>
          <h1>Your moments.<br /><span>Found instantly.</span></h1>
          <p className="hero-description">
            Every event holds a thousand stories. Soon, finding the ones you&apos;re in will be as easy as a selfie.
          </p>
          <div className="hero-actions">
            <Link className="primary-link" to="/register">Create an event <ArrowUpRight size={15} /></Link>
            <a className="text-link" href="#system">
              System status <ArrowDownRight size={16} />
            </a>
          </div>
        </div>

        <div className="visual-panel" aria-label="Illustration of event photos being organized">
          <div className="visual-label"><span>THE GOOD STUFF</span><span>01 — 06</span></div>
          <div className="photo-grid">
            <div className="photo-tile tile-one"><span className="tile-sun" /><span className="tile-person person-one" /><span className="tile-person person-two" /></div>
            <div className="photo-tile tile-two"><span className="tile-sun" /><span className="tile-person person-three" /></div>
            <div className="photo-tile tile-three"><span className="tile-sun" /><span className="tile-person person-four" /><span className="tile-person person-five" /></div>
            <div className="photo-tile tile-four"><span className="tile-sun" /><span className="tile-person person-six" /></div>
            <div className="photo-tile tile-five"><span className="tile-sun" /><span className="tile-person person-seven" /><span className="tile-person person-eight" /></div>
            <div className="photo-tile tile-six"><span className="tile-sun" /><span className="tile-person person-nine" /></div>
          </div>
          <div className="match-note"><span className="match-icon"><ScanFace size={17} /></span><span><strong>Your face, your photos.</strong><small>One selfie. Every moment.</small></span><span className="match-arrow"><ArrowUpRight size={15} /></span></div>
        </div>
      </section>

      <section className="steps-section" aria-labelledby="steps-title">
        <div className="section-heading">
          <span className="eyebrow">HOW IT WILL WORK</span>
          <p id="steps-title">Less scrolling.<br />More <span>remembering.</span></p>
        </div>
        <div className="steps-list">
          <article className="step-card"><span className="step-number">01</span><span className="step-icon"><Aperture size={18} /></span><h2>Every shot, together</h2><p>Your event photographer uploads the whole gallery in one go.</p></article>
          <article className="step-card"><span className="step-number">02</span><span className="step-icon"><ScanFace size={18} /></span><h2>Bring your selfie</h2><p>Share one selfie to privately look for your face in the gallery.</p></article>
          <article className="step-card"><span className="step-number">03</span><span className="step-icon"><Sparkles size={18} /></span><h2>Find your moments</h2><p>Get a personal collection of the photos you&apos;re in.</p></article>
        </div>
      </section>

      <section className="system-section" id="system" aria-labelledby="system-title">
        <div className="system-heading">
          <span className="eyebrow">UNDER THE HOOD</span>
          <h2 id="system-title">A good start.</h2>
          <p>PixelAi is getting its foundations in place. Here&apos;s the live status.</p>
        </div>
        <div className="health-card">
          <div className="health-card-top"><span className="health-live"><span /> LIVE CHECK</span><span className="health-time">{checkedAt ? `Checked ${checkedAt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}` : 'Connecting…'}</span></div>
          <div className="service-row"><span><span className="service-marker marker-api" />Flask API</span><StatusIndicator status={health.api} /></div>
          <div className="service-row"><span><span className="service-marker marker-db" />PostgreSQL</span><StatusIndicator status={health.database} /></div>
          <div className="service-row"><span><span className="service-marker marker-vector" />pgvector</span><StatusIndicator status={health.pgvector} /></div>
          <div className="service-row"><span><span className="service-marker marker-redis" />Redis queue</span><StatusIndicator status={health.redis} /></div>
          {health.api === 'unavailable' && (
            <p className="health-hint">Start the API with <code>python backend\run.py</code>, then refresh.</p>
          )}
          {health.database === 'unavailable' && (
            <p className="health-hint">Start the database with <code>docker compose up -d database</code>, then refresh.</p>
          )}
          {health.pgvector === 'not_installed' && (
            <p className="health-hint">pgvector is not enabled yet. Recreate a fresh database after configuring the vector extension.</p>
          )}
          {health.redis === 'unavailable' && (
            <p className="health-hint">Start the queue with <code>docker compose up -d redis</code>, then refresh.</p>
          )}
        </div>
      </section>

      <footer className="footer">
        <a className="wordmark footer-brand" href="/" aria-label="PixelAi home">
          <span className="brand-icon"><Aperture size={16} strokeWidth={2.1} /></span>
          <span>pixel<span className="wordmark-ai">ai</span></span>
        </a>
        <span>Made for the moments you want to keep.</span>
        <span className="footer-version">EVENT TOOLS <span>·</span> MILESTONE 2</span>
      </footer>
    </main>
  )
}

export default App
