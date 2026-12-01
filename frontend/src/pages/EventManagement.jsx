import { useEffect, useRef, useState } from 'react'
import { ArrowLeft, ArrowUpRight, Aperture, CalendarDays, Check, ChevronLeft, ChevronRight, Copy, ExternalLink, Image, LoaderCircle, RefreshCw, ShieldCheck, Trash2, Upload } from 'lucide-react'
import { QRCodeSVG } from 'qrcode.react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import api from '../services/api'

const UPLOAD_BATCH_SIZE = 20
const EMPTY_PROCESSING_STATUS = {
  total: 0,
  queued: 0,
  processing: 0,
  pending: 0,
  processed: 0,
  failed: 0,
  faces_queued: 0,
  faces_processing: 0,
  faces_pending: 0,
  faces_processed: 0,
  faces_failed: 0,
}

function formatDate(value) {
  if (!value) return 'Date to be announced'
  return new Date(`${value}T12:00:00`).toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'long',
    day: 'numeric',
  })
}

export default function EventManagement() {
  const { eventId } = useParams()
  const location = useLocation()
  const navigate = useNavigate()
  const [event, setEvent] = useState(null)
  const [form, setForm] = useState({ name: '', description: '', event_date: '' })
  const [accessToken, setAccessToken] = useState(location.state?.accessToken || '')
  const [errorMessage, setErrorMessage] = useState('')
  const [notice, setNotice] = useState(location.state?.justCreated ? 'Your event is ready. Save or share the guest link below.' : '')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [linkBusy, setLinkBusy] = useState(false)
  const [copyLabel, setCopyLabel] = useState('Copy link')
  const [photos, setPhotos] = useState([])
  const [photoPage, setPhotoPage] = useState(1)
  const [photoPages, setPhotoPages] = useState(0)
  const [photoTotal, setPhotoTotal] = useState(0)
  const [photoLoading, setPhotoLoading] = useState(true)
  const [photoRefresh, setPhotoRefresh] = useState(0)
  const [statusRefresh, setStatusRefresh] = useState(0)
  const [processing, setProcessing] = useState(EMPTY_PROCESSING_STATUS)
  const lastProcessingStatus = useRef(null)
  const [uploading, setUploading] = useState(false)
  const [uploadProgress, setUploadProgress] = useState(0)
  const [uploadMessage, setUploadMessage] = useState('')
  const [uploadErrors, setUploadErrors] = useState([])
  const [dragging, setDragging] = useState(false)
  const [photoActionError, setPhotoActionError] = useState('')
  const [faceConsentChecked, setFaceConsentChecked] = useState(false)
  const [faceConsentBusy, setFaceConsentBusy] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    api.get(`/events/${eventId}`, { signal: controller.signal })
      .then(({ data }) => {
        setEvent(data.event)
        setForm({
          name: data.event.name,
          description: data.event.description,
          event_date: data.event.event_date || '',
        })
      })
      .catch((error) => {
        if (!controller.signal.aborted) setErrorMessage(error.response?.data?.error || 'Could not load this event.')
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })
    return () => controller.abort()
  }, [eventId])

  useEffect(() => {
    const controller = new AbortController()
    api.get(`/events/${eventId}/photos`, {
      params: { page: photoPage, per_page: 24 },
      signal: controller.signal,
    })
      .then(({ data }) => {
        setPhotos(data.photos)
        setPhotoPages(data.pages)
        setPhotoTotal(data.total)
      })
      .catch((error) => {
        if (!controller.signal.aborted) {
          setPhotoActionError(error.response?.data?.error || 'Could not load event photos.')
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setPhotoLoading(false)
      })
    return () => controller.abort()
  }, [eventId, photoPage, photoRefresh])

  useEffect(() => {
    let active = true
    let timer
    if (lastProcessingStatus.current?.eventId !== eventId) {
      lastProcessingStatus.current = { eventId, data: null }
    }
    const pollStatus = () => {
      api.get(`/events/${eventId}/processing-status`)
        .then(({ data }) => {
          if (!active) return
          const previous = lastProcessingStatus.current.data
          if (
            previous &&
            (previous.queued !== data.queued ||
              previous.processing !== data.processing ||
              previous.processed !== data.processed ||
              previous.failed !== data.failed ||
              previous.faces_queued !== data.faces_queued ||
              previous.faces_processing !== data.faces_processing ||
              previous.faces_processed !== data.faces_processed ||
              previous.faces_failed !== data.faces_failed)
          ) {
            setPhotoRefresh((current) => current + 1)
          }
          lastProcessingStatus.current = { eventId, data }
          setProcessing(data)
          if (data.pending > 0 || data.faces_pending > 0) {
            timer = window.setTimeout(pollStatus, 2500)
          }
        })
        .catch((error) => {
          if (active) {
            setPhotoActionError(error.response?.data?.error || 'Could not refresh processing status.')
          }
        })
    }
    pollStatus()
    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [eventId, statusRefresh])

  const uploadFiles = async (fileList) => {
    const files = Array.from(fileList)
    if (!files.length || uploading) return

    const totalBytes = files.reduce((total, file) => total + file.size, 0)
    let completedBytes = 0
    let uploadedCount = 0
    const rejectedFiles = []
    setUploading(true)
    setPhotoLoading(true)
    setUploadProgress(0)
    setUploadMessage('')
    setUploadErrors([])
    setPhotoActionError('')

    try {
      for (let index = 0; index < files.length; index += UPLOAD_BATCH_SIZE) {
        const batch = files.slice(index, index + UPLOAD_BATCH_SIZE)
        const batchBytes = batch.reduce((total, file) => total + file.size, 0)
        const formData = new FormData()
        batch.forEach((file) => formData.append('photos', file))
        const { data } = await api.post(`/events/${eventId}/photos`, formData, {
          timeout: 120000,
          onUploadProgress: (progressEvent) => {
            if (totalBytes > 0) {
              const sent = Math.min(progressEvent.loaded, batchBytes)
              setUploadProgress(Math.min(99, Math.round(((completedBytes + sent) / totalBytes) * 100)))
            }
          },
        })
        uploadedCount += data.photos.length
        rejectedFiles.push(...data.rejected)
        rejectedFiles.push(
          ...data.photos
            .filter((photo) => photo.processing_status === 'failed')
            .map((photo) => ({ filename: photo.filename, error: photo.error_message })),
        )
        completedBytes += batchBytes
        setUploadProgress(Math.min(99, Math.round((completedBytes / totalBytes) * 100)))
      }

      setUploadProgress(100)
      setUploadErrors(rejectedFiles)
      setUploadMessage(
        rejectedFiles.length
          ? `${uploadedCount} photo${uploadedCount === 1 ? '' : 's'} accepted; ${rejectedFiles.length} need attention.`
          : `${uploadedCount} photo${uploadedCount === 1 ? '' : 's'} added. Processing continues in the background.`,
      )
      setPhotoPage(1)
      setPhotoRefresh((current) => current + 1)
      setStatusRefresh((current) => current + 1)
    } catch (error) {
      const responseData = error.response?.data
      rejectedFiles.push(...(responseData?.rejected || []))
      setUploadErrors(rejectedFiles)
      setPhotoActionError(responseData?.error || responseData?.message || 'Some upload batches could not be sent. Check the photo list and retry.')
      setPhotoRefresh((current) => current + 1)
      setStatusRefresh((current) => current + 1)
    } finally {
      setUploading(false)
    }
  }

  const onFileSelect = (changeEvent) => {
    uploadFiles(changeEvent.target.files)
    changeEvent.target.value = ''
  }

  const onDrop = (dropEvent) => {
    dropEvent.preventDefault()
    setDragging(false)
    uploadFiles(dropEvent.dataTransfer.files)
  }

  const retryPhoto = async (photoId) => {
    setPhotoActionError('')
    try {
      await api.post(`/photos/${photoId}/retry`)
      setPhotoRefresh((current) => current + 1)
      setStatusRefresh((current) => current + 1)
    } catch (error) {
      setPhotoActionError(error.response?.data?.error || 'Could not retry this photo.')
    }
  }

  const updateFaceProcessingConsent = async (consent) => {
    if (consent && !faceConsentChecked) return
    if (
      !consent &&
      !window.confirm(
        'Stop face processing and permanently delete this event’s stored face embeddings?',
      )
    ) {
      return
    }

    setPhotoActionError('')
    setFaceConsentBusy(true)
    try {
      const { data } = await api.post(
        `/events/${eventId}/face-processing-consent`,
        { consent },
      )
      setEvent((current) => (
        current
          ? { ...current, face_processing_enabled: data.face_processing_enabled }
          : current
      ))
      setFaceConsentChecked(false)
      setNotice(
        consent
          ? `Face processing enabled. ${data.queued} existing photo${data.queued === 1 ? '' : 's'} queued for analysis.`
          : `Face processing stopped. ${data.deleted_embeddings} stored face template${data.deleted_embeddings === 1 ? '' : 's'} deleted.`,
      )
      setPhotoRefresh((current) => current + 1)
      setStatusRefresh((current) => current + 1)
    } catch (error) {
      setPhotoActionError(
        error.response?.data?.error || 'Could not update face-processing consent.',
      )
    } finally {
      setFaceConsentBusy(false)
    }
  }

  const deletePhoto = async (photo) => {
    if (!window.confirm(`Delete “${photo.filename}” from this event?`)) return
    setPhotoActionError('')
    try {
      await api.delete(`/photos/${photo.id}`)
      setPhotoLoading(true)
      setPhotoRefresh((current) => current + 1)
      setStatusRefresh((current) => current + 1)
    } catch (error) {
      setPhotoActionError(error.response?.data?.error || 'Could not delete this photo.')
    }
  }

  const onSave = async (submitEvent) => {
    submitEvent.preventDefault()
    setErrorMessage('')
    setNotice('')
    setSaving(true)
    try {
      const { data } = await api.put(`/events/${eventId}`, {
        ...form,
        event_date: form.event_date || null,
      })
      setEvent(data.event)
      setNotice('Event details saved.')
    } catch (error) {
      setErrorMessage(error.response?.data?.error || 'Could not save your changes.')
    } finally {
      setSaving(false)
    }
  }

  const onToggleAccess = async () => {
    setErrorMessage('')
    try {
      const { data } = await api.put(`/events/${eventId}`, { is_active: !event.is_active })
      setEvent(data.event)
      setNotice(data.event.is_active ? 'Guest access is on.' : 'Guest access is paused.')
    } catch (error) {
      setErrorMessage(error.response?.data?.error || 'Could not update guest access.')
    }
  }

  const onRotateLink = async () => {
    setLinkBusy(true)
    setErrorMessage('')
    setNotice('')
    try {
      const { data } = await api.post(`/events/${eventId}/access-link`)
      setAccessToken(data.access_token)
      setNotice('A new guest link is ready. The previous link no longer works.')
    } catch (error) {
      setErrorMessage(error.response?.data?.error || 'Could not create a new guest link.')
    } finally {
      setLinkBusy(false)
    }
  }

  const onCopyLink = async () => {
    try {
      await navigator.clipboard.writeText(`${window.location.origin}/event/${accessToken}`)
      setCopyLabel('Copied!')
      window.setTimeout(() => setCopyLabel('Copy link'), 1800)
    } catch {
      setErrorMessage('Could not copy the link. Select and copy the URL instead.')
    }
  }

  const onDelete = async () => {
    if (!window.confirm(`Delete “${event.name}”? This cannot be undone.`)) return
    try {
      await api.delete(`/events/${eventId}`)
      navigate('/dashboard', { replace: true })
    } catch (error) {
      setErrorMessage(error.response?.data?.error || 'Could not delete this event.')
    }
  }

  if (loading) {
    return <main className="route-loading">Loading event…</main>
  }

  if (!event) {
    return <main className="route-loading"><p>{errorMessage || 'Event not found.'}</p><Link className="text-link" to="/dashboard">Back to events</Link></main>
  }

  const guestUrl = accessToken ? `${window.location.origin}/event/${accessToken}` : ''

  return (
    <main className="workspace">
      <header className="workspace-nav">
        <Link className="wordmark" to="/"><span className="brand-icon"><Aperture size={18} /></span><span>pixel<span className="wordmark-ai">ai</span></span></Link>
        <Link className="quiet-link" to="/dashboard"><ArrowLeft size={15} /> All events</Link>
      </header>
      <section className="manage-page">
        <div className="manage-heading">
          <div><span className="eyebrow">EVENT WORKSPACE</span><h1>{event.name}</h1><p className="manage-date"><CalendarDays size={15} /> {formatDate(event.event_date)}</p></div>
          <span className={`event-state ${event.is_active ? 'is-active' : 'is-inactive'}`}><span />{event.is_active ? 'Guest link active' : 'Guest link paused'}</span>
        </div>
        {errorMessage && <p className="form-alert" role="alert">{errorMessage}</p>}
        {notice && <p className="form-success" role="status">{notice}</p>}
        <div className="manage-grid">
          <section className="manage-card">
            <div className="manage-card-heading"><span className="eyebrow">THE DETAILS</span><h2>Make it yours.</h2></div>
            <form className="event-form compact-form" onSubmit={onSave}>
              <label>Event name<input name="name" value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} maxLength={160} required /></label>
              <label>Description<textarea name="description" rows="4" maxLength={5000} value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} /></label>
              <label>Event date<span className="date-input-wrap"><CalendarDays size={16} /><input type="date" name="event_date" value={form.event_date} onChange={(event) => setForm({ ...form, event_date: event.target.value })} /></span></label>
              <button className="primary-button form-submit" type="submit" disabled={saving}>{saving ? <><LoaderCircle className="spin" size={16} /> Saving…</> : 'Save details'}</button>
            </form>
          </section>
          <div className="manage-side">
            <section className="manage-card guest-card">
              <span className="manage-feature-icon"><ShieldCheck size={19} /></span>
              <span className="eyebrow">FOR YOUR GUESTS</span>
              <h2>A link to the day.</h2>
              <p>Share the private event page with guests. You can replace this link whenever you need to.</p>
              {accessToken ? (
                <div className="share-link-box">
                  <div className="qr-share-content">
                    <div className="event-qr"><QRCodeSVG value={guestUrl} size={116} level="Q" marginSize={2} title={`Guest link QR code for ${event.name}`} /></div>
                    <div className="qr-share-actions">
                      <a href={guestUrl} target="_blank" rel="noreferrer">{guestUrl}<ExternalLink size={14} /></a>
                      <button className="secondary-button" type="button" onClick={onCopyLink}><Copy size={14} /> {copyLabel}</button>
                    </div>
                  </div>
                </div>
              ) : (
                <p className="share-link-missing">The guest link is only shown when it is created. Generate a new link to share.</p>
              )}
              <button className="quiet-action" type="button" onClick={onRotateLink} disabled={linkBusy}>{linkBusy ? <LoaderCircle className="spin" size={15} /> : <RefreshCw size={15} />}{accessToken ? 'Replace guest link' : 'Generate guest link'}</button>
            </section>
            <section className="manage-card access-card">
              <span className="eyebrow">EVENT ACCESS</span>
              <h2>{event.is_active ? 'Guests can open this event.' : 'This event is paused.'}</h2>
              <p>{event.is_active ? 'Turn off the guest page without deleting your event.' : 'Turn the guest page back on when you are ready.'}</p>
              <button className="secondary-button" type="button" onClick={onToggleAccess}>{event.is_active ? 'Pause guest access' : 'Enable guest access'}</button>
            </section>
            <section className="manage-card delete-card">
              <span className="eyebrow">DANGER ZONE</span>
              <p>Delete this event and its guest link.</p>
              <button className="delete-button" type="button" onClick={onDelete}><Trash2 size={15} /> Delete event</button>
            </section>
          </div>
        </div>
        <section className="photo-workspace">
          <div className="photo-section-heading">
            <div><span className="eyebrow">THE EVENT GALLERY</span><h2>Every shot, together.</h2><p>Upload images in batches. Thumbnails are created by the background worker.</p></div>
            <span className="photo-total">{photoTotal} {photoTotal === 1 ? 'photo' : 'photos'}</span>
          </div>

          <section className="face-consent-card" aria-labelledby="face-consent-title">
            <div>
              <span className="eyebrow">OPTIONAL FACE ANALYSIS</span>
              <h3 id="face-consent-title">
                {event.face_processing_enabled ? 'Face processing is on.' : 'Keep faces private until you’re ready.'}
              </h3>
              <p>
                PixelAi creates a mathematical face template for each detected face to help guests find
                their photos. Templates stay private, are never returned by public APIs, and are deleted
                when you turn this off or delete the event.
              </p>
            </div>
            {event.face_processing_enabled ? (
              <button
                className="secondary-button"
                type="button"
                onClick={() => updateFaceProcessingConsent(false)}
                disabled={faceConsentBusy}
              >
                {faceConsentBusy ? <LoaderCircle className="spin" size={15} /> : <ShieldCheck size={15} />}
                Stop face processing and delete templates
              </button>
            ) : (
              <div className="face-consent-controls">
                <label className="face-consent-checkbox">
                  <input
                    type="checkbox"
                    checked={faceConsentChecked}
                    onChange={(changeEvent) => setFaceConsentChecked(changeEvent.target.checked)}
                    disabled={faceConsentBusy}
                  />
                  <span>
                    I confirm I have explicit permission from the people shown in these photos to
                    create and store face templates for event-photo matching.
                  </span>
                </label>
                <button
                  className="primary-button"
                  type="button"
                  onClick={() => updateFaceProcessingConsent(true)}
                  disabled={
                    !faceConsentChecked ||
                    faceConsentBusy ||
                    uploading ||
                    processing.pending > 0
                  }
                >
                  {faceConsentBusy ? <LoaderCircle className="spin" size={15} /> : <ShieldCheck size={15} />}
                  Enable face processing
                </button>
                {processing.pending > 0 && (
                  <small>Wait for current thumbnail jobs to finish before enabling face processing.</small>
                )}
              </div>
            )}
          </section>

          <div className="photo-progress-grid">
            <div><span>Queued</span><strong>{processing.queued}</strong></div>
            <div><span>Processing</span><strong>{processing.processing}</strong></div>
            <div><span>Processed</span><strong>{processing.processed}</strong></div>
            <div><span>Failed</span><strong className={processing.failed ? 'failed-count' : ''}>{processing.failed}</strong></div>
          </div>
          {event.face_processing_enabled && (
            <p className="face-processing-summary" role="status">
              Face analysis: {processing.faces_queued} queued, {processing.faces_processing} processing,
              {' '}{processing.faces_processed} photos analyzed, {processing.faces_failed} failed.
              Processed photos with no detected face have a count of zero.
            </p>
          )}

          <label
            className={`upload-zone ${dragging ? 'is-dragging' : ''} ${uploading ? 'is-uploading' : ''}`}
            onDragOver={(dragEvent) => { dragEvent.preventDefault(); setDragging(true) }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
          >
            <input
              type="file"
              multiple
              accept="image/jpeg,image/png,image/webp"
              onChange={onFileSelect}
              disabled={uploading || faceConsentBusy}
            />
            <span className="upload-icon">{uploading ? <LoaderCircle className="spin" size={21} /> : <Upload size={20} />}</span>
            <strong>{uploading ? 'Adding your photos…' : 'Drop photos here, or choose files'}</strong>
            <small>JPEG, PNG, or WebP · up to 10 MB per image · uploaded in batches of 20</small>
            {uploading && <progress className="upload-progress" max="100" value={uploadProgress} aria-label="Upload progress" />}
          </label>
          {uploadMessage && <p className="form-success" role="status">{uploadMessage}</p>}
          {uploadErrors.length > 0 && (
            <ul className="upload-rejected">
              {uploadErrors.map((item, index) => <li key={`${item.filename}-${index}`}><strong>{item.filename}</strong> — {item.error}</li>)}
            </ul>
          )}
          {photoActionError && <p className="form-alert" role="alert">{photoActionError}</p>}

          {photoLoading ? (
            <div className="empty-panel">Loading photos…</div>
          ) : photos.length === 0 ? (
            <div className="empty-panel photo-empty"><span className="empty-icon"><Image size={21} /></span><strong>No photos yet.</strong><span>Uploaded images will appear here while they process.</span></div>
          ) : (
            <>
              <div className="photo-grid-admin">
                {photos.map((photo) => (
                  <article className="admin-photo-card" key={photo.id}>
                    <div className="admin-photo-preview">
                      {photo.thumbnail_url
                        ? <img src={photo.thumbnail_url} alt="" loading="lazy" />
                        : <span className="photo-placeholder"><Image size={22} /></span>}
                      <span className={`photo-status status-${photo.processing_status}`}>{photo.processing_status}</span>
                    </div>
                    <div className="admin-photo-info">
                      <strong title={photo.filename}>{photo.filename}</strong>
                      <small className={`face-photo-status face-status-${photo.face_processing_status}`}>
                        {photo.face_processing_status === 'processed'
                          ? `${photo.face_count} ${photo.face_count === 1 ? 'face' : 'faces'} detected`
                          : `Face analysis ${photo.face_processing_status.replace('_', ' ')}`}
                      </small>
                      {photo.error_message && <small className="photo-error">{photo.error_message}</small>}
                      {photo.face_error_message && <small className="photo-error">{photo.face_error_message}</small>}
                      <div className="photo-actions">
                        {(photo.processing_status === 'failed' || photo.face_processing_status === 'failed') && <button className="quiet-action" type="button" onClick={() => retryPhoto(photo.id)}><RefreshCw size={13} /> Retry</button>}
                        <button className="delete-button" type="button" onClick={() => deletePhoto(photo)}><Trash2 size={13} /> Delete</button>
                      </div>
                    </div>
                  </article>
                ))}
              </div>
              {photoPages > 1 && (
                <nav className="photo-pagination" aria-label="Photo pages">
                  <button type="button" className="secondary-button" disabled={photoPage <= 1} onClick={() => { setPhotoLoading(true); setPhotoPage((page) => page - 1) }}><ChevronLeft size={15} /> Previous</button>
                  <span>Page {photoPage} of {photoPages}</span>
                  <button type="button" className="secondary-button" disabled={photoPage >= photoPages} onClick={() => { setPhotoLoading(true); setPhotoPage((page) => page + 1) }}>Next <ChevronRight size={15} /></button>
                </nav>
              )}
            </>
          )}
          <div className="milestone-banner"><span className="manage-feature-icon"><Check size={18} /></span><p><strong>Photo and face processing are ready.</strong><br />Face analysis runs only after you confirm consent. Guests can then search these event photos with a one-time selfie.</p><ArrowUpRight size={16} /></div>
        </section>
      </section>
    </main>
  )
}
