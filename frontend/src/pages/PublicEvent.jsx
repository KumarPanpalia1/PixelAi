import { useEffect, useRef, useState } from 'react'
import {
  Aperture,
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  Image as ImageIcon,
  Loader2,
  ScanFace,
  Sparkles,
  Upload,
} from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import api, { getApiAssetUrl } from '../services/api'

function formatDate(value) {
  if (!value) return 'Date to be announced'
  return new Date(`${value}T12:00:00`).toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'long',
    day: 'numeric',
  })
}

export default function PublicEvent() {
  const { accessToken } = useParams()
  const selfieInputRef = useRef(null)
  const [event, setEvent] = useState(null)
  const [loading, setLoading] = useState(true)
  const [notFound, setNotFound] = useState(false)
  const [selfie, setSelfie] = useState(null)
  const [consented, setConsented] = useState(false)
  const [searching, setSearching] = useState(false)
  const [searchError, setSearchError] = useState('')
  const [results, setResults] = useState(null)

  useEffect(() => {
    const controller = new AbortController()
    api.get(`/public/events/${encodeURIComponent(accessToken)}`, { signal: controller.signal })
      .then(({ data }) => setEvent(data.event))
      .catch((error) => {
        if (!controller.signal.aborted && error.response?.status === 404) setNotFound(true)
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })
    return () => controller.abort()
  }, [accessToken])

  function handleSelfieChange(changeEvent) {
    const nextSelfie = changeEvent.target.files?.[0] || null
    setSelfie(nextSelfie)
    setConsented(false)
    setResults(null)
    setSearchError('')
  }

  async function searchPhotos(page) {
    if (!selfie || !consented) {
      setSearchError('Choose a selfie and confirm consent before searching.')
      return
    }

    setSearching(true)
    setSearchError('')
    const formData = new FormData()
    formData.append('selfie', selfie)
    formData.append('consent', 'true')
    formData.append('page', String(page))
    formData.append('per_page', '12')

    try {
      const { data } = await api.post(
        `/public/events/${encodeURIComponent(accessToken)}/search`,
        formData,
        { timeout: 60000 },
      )
      setResults(data)
    } catch (error) {
      setSearchError(
        error.response?.data?.error || 'We could not search these photos. Please try again.',
      )
    } finally {
      setSearching(false)
    }
  }

  function handleSearchSubmit(submitEvent) {
    submitEvent.preventDefault()
    searchPhotos(1)
  }

  function handleSearchAgain() {
    setSelfie(null)
    setConsented(false)
    setResults(null)
    setSearchError('')
    if (selfieInputRef.current) selfieInputRef.current.value = ''
  }

  if (loading) return <main className="route-loading">Finding the event…</main>

  if (!event) {
    return (
      <main className="public-page">
        <Link className="wordmark" to="/"><span className="brand-icon"><Aperture size={18} /></span><span>pixel<span className="wordmark-ai">ai</span></span></Link>
        <section className="public-not-found"><span className="eyebrow">THE LINK HAS CHANGED</span><h1>{notFound ? 'This event isn’t available.' : 'We couldn’t load this event.'}</h1><p>Ask the organizer for an updated guest link, or try again in a moment.</p><Link className="text-link" to="/">Back to PixelAi</Link></section>
      </main>
    )
  }

  return (
    <main className="public-page">
      <header className="public-nav">
        <Link className="wordmark" to="/"><span className="brand-icon"><Aperture size={18} /></span><span>pixel<span className="wordmark-ai">ai</span></span></Link>
        <span className="public-tag"><Sparkles size={14} /> A day worth remembering</span>
      </header>
      <section className="public-hero">
        <span className="eyebrow">YOU&apos;RE INVITED BACK</span>
        <span className="public-event-icon"><CalendarDays size={23} /></span>
        <h1>{event.name}</h1>
        <p className="public-date">{formatDate(event.event_date)}</p>
        {event.description && <p className="public-description">{event.description}</p>}
      </section>

      {event.face_search_available ? (
        <section className="selfie-search-panel">
          <div className="selfie-search-intro">
            <span className="guest-next-icon"><ScanFace size={21} /></span>
            <div>
              <span className="eyebrow">FIND YOUR PHOTOS</span>
              <h2>Your moments, found instantly.</h2>
              <p>Choose a clear selfie with just you in frame. We’ll compare it with photos from this event.</p>
            </div>
          </div>

          <form className="selfie-search-form" onSubmit={handleSearchSubmit}>
            <label className="selfie-file-label" htmlFor="event-selfie">
              <span><Upload size={17} /> Choose a selfie</span>
              <small>JPG, PNG, or WebP · up to 10 MB</small>
              <input
                ref={selfieInputRef}
                id="event-selfie"
                type="file"
                accept="image/jpeg,image/png,image/webp"
                onChange={handleSelfieChange}
              />
            </label>

            {selfie && (
              <div className="selfie-selection">
                <div><strong>{selfie.name}</strong><small>Only used for this search</small></div>
              </div>
            )}

            <label className="search-consent">
              <input
                type="checkbox"
                checked={consented}
                onChange={(changeEvent) => setConsented(changeEvent.target.checked)}
              />
              <span>
                I consent to analysis of this selfie for this photo search.
                PixelAi does not retain the selfie or its embedding.
              </span>
            </label>

            {searchError && <p className="form-alert" role="alert">{searchError}</p>}
            <button className="primary-button selfie-search-button" type="submit" disabled={searching || !selfie || !consented}>
              {searching ? <><Loader2 className="spin" size={15} /> Finding your photos…</> : <><ScanFace size={16} /> Find my photos</>}
            </button>
          </form>

          <p className="selfie-guidance"><ImageIcon size={14} /> For best results, use a well-lit, front-facing photo with your face unobstructed.</p>
        </section>
      ) : (
        <section className="guest-next">
          <span className="guest-next-icon"><ScanFace size={21} /></span>
          <div><span className="eyebrow">YOUR MOMENTS, ALL TOGETHER</span><h2>Photo search isn’t ready yet.</h2><p>The organizer hasn’t enabled face search for this event. Check back when the gallery is ready.</p></div>
          <ImageIcon className="guest-next-image" size={19} />
        </section>
      )}

      {results && (
        <section className="search-results" aria-live="polite" aria-busy={searching}>
          <div className="search-results-heading">
            <div>
              <span className="eyebrow">YOUR MATCHES</span>
              <h2>{results.total} {results.total === 1 ? 'photo' : 'photos'} found</h2>
              <p>Ranked by similarity.{results.results_token_expires_in > 0 && ` Result links expire after ${Math.ceil(results.results_token_expires_in / 60)} minutes.`}</p>
            </div>
            <button className="quiet-button" type="button" onClick={handleSearchAgain}>Search another selfie</button>
          </div>

          {results.total === 0 ? (
            <div className="search-empty">
              <span className="guest-next-icon"><ScanFace size={21} /></span>
              <div><strong>No likely matches this time.</strong><p>Try a different, clear selfie with your face looking toward the camera.</p></div>
            </div>
          ) : (
            <>
              <div className="matched-photo-grid">
                {results.results.map((photo) => (
                  <article className="matched-photo-card" key={photo.id}>
                    <img
                      src={getApiAssetUrl(photo.thumbnail_url)}
                      alt={`Matched event photo: ${photo.filename}`}
                      loading="lazy"
                    />
                    <div className="matched-photo-caption">
                      <strong>{photo.filename}</strong>
                      <span>Similarity {photo.similarity.toFixed(2)}</span>
                    </div>
                  </article>
                ))}
              </div>
              {results.pages > 1 && (
                <nav className="search-pagination" aria-label="Search result pages">
                  <button
                    className="secondary-button"
                    type="button"
                    disabled={searching || results.page <= 1}
                    onClick={() => searchPhotos(results.page - 1)}
                  ><ChevronLeft size={15} /> Previous</button>
                  <span>Page {results.page} of {results.pages}</span>
                  <button
                    className="secondary-button"
                    type="button"
                    disabled={searching || results.page >= results.pages}
                    onClick={() => searchPhotos(results.page + 1)}
                  >Next <ChevronRight size={15} /></button>
                </nav>
              )}
            </>
          )}
        </section>
      )}

      <footer className="public-footer"><span>Made for the moments you want to keep.</span><Link to="/">About PixelAi</Link></footer>
    </main>
  )
}
