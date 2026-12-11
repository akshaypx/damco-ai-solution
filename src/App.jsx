import { useCallback, useEffect, useRef, useState } from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import exerciseImages from './exerciseImages.json'

// ---------- helpers ----------
const pad = (n) => String(n).padStart(2, '0')
const ymd = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
const parse = (s) => new Date(+s.slice(0, 4), +s.slice(5, 7) - 1, +s.slice(8, 10))
const shift = (s, n) => { const d = parse(s); d.setDate(d.getDate() + n); return ymd(d) }
const fmt = (n) => Math.round(n).toLocaleString()
const monday = (d) => shift(ymd(d), -((d.getDay() + 6) % 7))

// Shrink on-device: faster upload, stays under Vercel's 4.5MB body limit.
async function shrink(file, max = 1024) {
  const bmp = await createImageBitmap(file, { imageOrientation: 'from-image' })
  const s = Math.min(1, max / Math.max(bmp.width, bmp.height))
  const c = document.createElement('canvas')
  c.width = Math.round(bmp.width * s)
  c.height = Math.round(bmp.height * s)
  c.getContext('2d').drawImage(bmp, 0, 0, c.width, c.height)
  return new Promise((res) => c.toBlob(res, 'image/jpeg', 0.8))
}

async function api(path, { token, ...opts } = {}) {
  const r = await fetch('/api' + path, { ...opts, headers: { ...opts.headers, Authorization: `Bearer ${token}` } })
  if (r.status === 204) return null
  const body = await r.json().catch(() => ({}))
  if (!r.ok) throw Object.assign(new Error(typeof body.detail === 'string' ? body.detail : r.statusText), { status: r.status })
  return body
}

// ---------- login ----------
function Login({ onToken }) {
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(e) {
    e.preventDefault()
    const f = new FormData(e.target)
    setBusy(true)
    setErr('')
    try {
      const r = await fetch('/api/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username: f.get('username'), password: f.get('password') }),
      })
      const body = await r.json().catch(() => ({}))
      if (!r.ok) throw new Error(body.detail || 'Could not sign in')
      onToken(body.token)
    } catch (x) {
      setErr(x.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="login">
      <form onSubmit={submit}>
        <h1>Fitness Assistant</h1>
        <p>Sign in to chat and see your meals.</p>
        <label>Username<input name="username" autoComplete="username" required autoFocus /></label>
        <label>Password<input name="password" type="password" autoComplete="current-password" required /></label>
        {err && <p className="err" role="alert">{err}</p>}
        <button className="primary" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
      </form>
    </main>
  )
}

// ---------- the day's totals, styled like a food label ----------
const ROWS = [
  ['protein_g', 'Protein', 'p'],
  ['carbs_g', 'Carbohydrate', 'c'],
  ['fat_g', 'Fat', 'f'],
  ['fiber_g', 'Fiber'],
  ['sugar_g', 'Sugar'],
]

function Facts({ meals }) {
  const t = Object.fromEntries(['calories', ...ROWS.map((r) => r[0])].map((k) => [k, meals.reduce((a, m) => a + m[k], 0)]))
  const kcal = { p: t.protein_g * 4, c: t.carbs_g * 4, f: t.fat_g * 9 }
  const total = kcal.p + kcal.c + kcal.f

  return (
    <aside className="facts" aria-label="Totals for the day">
      <h2>Nutrition facts</h2>
      <p className="count">{meals.length === 1 ? '1 meal' : `${meals.length} meals`} logged</p>
      <div className="cal">
        <span>Calories</span>
        <b>{fmt(t.calories)}</b>
      </div>
      <div className="split" aria-hidden="true">
        {total > 0 && ['p', 'c', 'f'].map((k) => <i key={k} className={k} style={{ flexGrow: kcal[k] }} />)}
      </div>
      <dl>
        {ROWS.map(([k, label, dot]) => (
          <div key={k}>
            <dt>{dot && <i className={'dot ' + dot} />}{label}</dt>
            <dd>{fmt(t[k])}g</dd>
          </div>
        ))}
      </dl>
    </aside>
  )
}

// ---------- the day view ----------
function Day({ token, onLogout }) {
  const today = ymd(new Date())
  const [day, setDay] = useState(today)
  const [meals, setMeals] = useState([])
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')

  const call = useCallback(async (path, opts) => {
    try {
      return await api(path, { token, ...opts })
    } catch (x) {
      if (x.status === 401) onLogout()
      throw x
    }
  }, [token, onLogout])

  useEffect(() => {
    let stale = false
    setErr('')
    call(`/meals?day=${day}`).then((m) => !stale && setMeals(m), (x) => !stale && setErr(x.message))
    return () => { stale = true }
  }, [day, call])

  async function onPick(e) {
    const file = e.target.files[0]
    e.target.value = '' // allow re-picking the same photo
    if (!file) return
    setBusy(true)
    setErr('')
    try {
      const fd = new FormData()
      fd.append('image', await shrink(file), 'meal.jpg')
      fd.append('day', day)
      const meal = await call('/analyze', { method: 'POST', body: fd })
      setMeals((m) => [meal, ...m])
    } catch (x) {
      setErr(x.message)
    } finally {
      setBusy(false)
    }
  }

  async function remove(id) {
    try {
      await call(`/meals/${id}`, { method: 'DELETE' })
      setMeals((m) => m.filter((x) => x.id !== id))
    } catch (x) {
      setErr(x.message)
    }
  }

  const label = day === today ? 'Today' : parse(day).toLocaleDateString(undefined, { weekday: 'long' })
  const sub = parse(day).toLocaleDateString(undefined, { day: 'numeric', month: 'long', year: 'numeric' })

  return (
    <main className="app">
      <header className="bar">
        <button className="step" onClick={() => setDay(shift(day, -1))} aria-label="Previous day">‹</button>
        <label className="date">
          <strong>{label}</strong>
          <span>{sub}</span>
          <input type="date" value={day} max={today} aria-label="Pick a date"
            onChange={(e) => e.target.value && setDay(e.target.value)} />
        </label>
        <button className="step" onClick={() => setDay(shift(day, 1))} disabled={day >= today} aria-label="Next day">›</button>
      </header>

      <div className="grid">
        <Facts meals={meals} />
        <section className="log" aria-label="Meals">
          {err && <p className="err" role="alert">{err}</p>}
          {busy && (
            <article className="meal pending" aria-live="polite">
              <div><h3>Analyzing photo…</h3><p className="items">Estimating calories and macros</p></div>
            </article>
          )}
          {meals.map((m) => (
            <article key={m.id} className="meal">
              <div className="main">
                <time>{new Date(m.created_at).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })}</time>
                <h3>{m.name}</h3>
                <p className="items">{m.items.join(', ')}</p>
                <p className="macros">
                  <span><i className="dot p" />Protein {fmt(m.protein_g)}g</span>
                  <span><i className="dot c" />Carbs {fmt(m.carbs_g)}g</span>
                  <span><i className="dot f" />Fat {fmt(m.fat_g)}g</span>
                </p>
                {m.confidence < 0.5 && <p className="warn">Rough estimate. Check the portion size.</p>}
              </div>
              <div className="side">
                <b>{fmt(m.calories)}</b>
                <span>kcal</span>
                <button className="link" onClick={() => remove(m.id)} aria-label={`Remove ${m.name}`}>Remove</button>
              </div>
            </article>
          ))}
          {!meals.length && !busy && !err && (
            <p className="empty">Nothing logged for this day. Snap a meal to add it.</p>
          )}
        </section>
      </div>

      <label className={'snap' + (busy ? ' busy' : '')}>
        {busy ? 'Analyzing photo…' : 'Snap a meal'}
        <input type="file" accept="image/*" capture="environment" onChange={onPick} disabled={busy} hidden />
      </label>
    </main>
  )
}

const PROMPTS = [
  'Plan a 20-minute workout with no equipment and suggest a vegetarian dinner.',
  'What should I train next based on my recent workouts and recovery?',
]
const COACHES = {
  workout_coach: 'Workout coach',
  nutrition_coach: 'Nutrition coach',
  recovery_coach: 'Recovery coach',
  calorie_tracker: 'Calorie tracker',
  menu_reader: 'Menu reader',
}

function AgentActivity({ specialists = [], pending = false }) {
  return (
    <div className="agent-activity" role="group" aria-label="Agent activity">
      <span className="agent-label">Agent activity</span>
      <ol className="agent-flow">
        <li><span className="agent-node">Fitness Assistant</span></li>
        {specialists.length > 0 && (
          <li>
            <span className="agent-arrow" aria-hidden="true">→</span>
            <ul className="agent-coaches" aria-label="Consulted coaches">
              {specialists.map((name) => <li className="agent-node" key={name}>{COACHES[name] ?? name}</li>)}
            </ul>
          </li>
        )}
        <li>
          <span className="agent-arrow" aria-hidden="true">→</span>
          <span className="agent-node agent-result">
            {pending ? 'Working on reply…' : specialists.length ? 'Combined reply' : 'Direct reply'}
          </span>
        </li>
      </ol>
    </div>
  )
}

const replyMarkdownComponents = {
  table: ({ node, ...props }) => (
    <div className="chat-table"><table {...props} /></div>
  ),
  a: ({ node, ...props }) => <a {...props} target="_blank" rel="noopener noreferrer" />,
}

function ReplyText({ reply }) {
  return (
    <div className="chat-text">
      <Markdown remarkPlugins={[remarkGfm]} components={replyMarkdownComponents} skipHtml disallowedElements={['img']}>
        {reply}
      </Markdown>
    </div>
  )
}

function SavedConversations({ token, onLogout, onSelect, onClear, clearing }) {
  const [items, setItems] = useState(null)
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  const [confirmClear, setConfirmClear] = useState(false)
  const [clearError, setClearError] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    setError('')
    api('/conversations', { token, signal: controller.signal })
      .then((result) => { if (!controller.signal.aborted) setItems(result) })
      .catch((err) => {
        if (controller.signal.aborted) return
        if (err.status === 401) onLogout()
        setError(err.message)
      })
    return () => controller.abort()
  }, [token, onLogout, retry])

  async function clear() {
    setClearError('')
    try {
      await onClear()
      setItems([])
      setConfirmClear(false)
    } catch (err) {
      setClearError(err.message)
    }
  }

  return (
    <section className="chat-thread" aria-labelledby="saved-conversations">
      <h2 id="saved-conversations">Saved conversations</h2>
      {error ? (
        <div><p className="err" role="alert">{error}</p><button className="link" onClick={() => setRetry((count) => count + 1)}>Retry</button></div>
      ) : !items ? <p role="status">Loading conversations…</p> : !items.length ? <p>No saved conversations yet.</p> : (
        <>
          <ul className="conversation-list">
            {items.map(({ id, title }) => (
              <li key={id}><button disabled={clearing} onClick={() => onSelect(id)}>{title}<span aria-hidden="true">›</span></button></li>
            ))}
          </ul>
          {confirmClear ? (
            <div className="clear-conversations">
              <p>Delete all saved chats? Meals you already logged will stay in Meals.</p>
              {clearError && <p className="err" role="alert">{clearError}</p>}
              <button className="link" disabled={clearing} onClick={() => { setConfirmClear(false); setClearError('') }}>Cancel</button>
              <button className="link clear-chats" disabled={clearing} onClick={clear}>{clearing ? 'Clearing…' : 'Delete all chats'}</button>
            </div>
          ) : <button className="link clear-chats" onClick={() => setConfirmClear(true)}>Clear all chats</button>}
        </>
      )}
    </section>
  )
}

function MealSave({ turn, busy, onSave }) {
  const [day, setDay] = useState(() => ymd(new Date()))
  if (turn.meal_saved_day) {
    return <p className="meal-logged">Logged in Meals · {parse(turn.meal_saved_day).toLocaleDateString()}</p>
  }
  return (
    <div className="meal-save">
      <label>Meal date<input type="date" value={day} onChange={(event) => setDay(event.target.value)} disabled={busy} /></label>
      <button type="button" className="primary" disabled={busy || !day} onClick={() => onSave(turn.id, day)}>Save meal</button>
    </div>
  )
}

function ActivitySummary({ entry, showDate = true }) {
  const title = entry.kind === 'workout' ? entry.activity : 'Recovery check-in'
  return (
    <div className="activity-summary">
      <strong>{title}</strong>
      {showDate && <p>{parse(entry.day).toLocaleDateString()}</p>}
      {entry.duration_minutes != null && <p>{entry.duration_minutes} min</p>}
      {entry.sleep_hours != null && <p>Sleep: {entry.sleep_hours} h</p>}
      {entry.energy != null && <p>Energy: {entry.energy}/5</p>}
      {entry.soreness != null && <p>Soreness: {entry.soreness}/5</p>}
      {entry.notes && <p>{entry.notes}</p>}
    </div>
  )
}

const EXERCISE_ART = [
  [/\bbench[ -]?press(?:es)?\b/i, '0% 0%'],
  [/\bpush[ -]?ups?\b/i, '50% 0%'],
  [/\bsquats?\b/i, '100% 0%'],
  [/\b(?:run(?:s|ning)?|jog(?:ging)?|treadmill)\b/i, '0% 50%'],
  [/\b(?:cycl(?:e|ing)|bik(?:e|ing))\b/i, '50% 50%'],
  [/\b(?:pull|chin)[ -]?ups?\b/i, '100% 50%'],
  [/\bdead[ -]?lifts?\b/i, '0% 100%'],
  [/\brows?\b/i, '50% 100%'],
]

function ActivityThumbnail({ entry }) {
  if (entry.kind === 'recovery') {
    return <span className="activity-thumbnail activity-recovery" aria-hidden="true">☾</span>
  }
  const key = entry.activity.toLowerCase().replace(/[^a-z0-9]/g, '')
  const aliases = [key, key.replace(/s$/, ''), key.replace(/es$/, '')]
  const match = aliases.find((alias) => Object.hasOwn(exerciseImages, alias))
  const exerciseImage = match ? exerciseImages[match] : null
  if (exerciseImage) {
    return <img className="activity-thumbnail activity-library-photo" src={`/images/exercises/${exerciseImage}.webp`} alt="" loading="lazy" decoding="async" />
  }
  const position = EXERCISE_ART.find(([pattern]) => pattern.test(entry.activity))?.[1] ?? '100% 100%'
  return <span className="activity-thumbnail activity-exercise" style={{ backgroundPosition: position }} aria-hidden="true" />
}

function ActivityLog({ token, onLogout, onChat }) {
  const [entries, setEntries] = useState(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    setError('')
    api('/activity', { token, signal: controller.signal })
      .then((result) => { if (!controller.signal.aborted) setEntries(result) })
      .catch((err) => {
        if (controller.signal.aborted) return
        if (err.status === 401) onLogout()
        setError(err.message)
      })
    return () => controller.abort()
  }, [token, onLogout, attempt])

  const groups = new Map()
  for (const entry of entries ?? []) {
    if (!groups.has(entry.day)) groups.set(entry.day, [])
    groups.get(entry.day).push(entry)
  }

  return (
    <main className="profile-page activity-page">
      <header className="activity-page-header">
        <h2>Activity log</h2>
        <button className="link" onClick={onChat}>Log in Chat</button>
      </header>
      {error ? (
        <div><p className="err" role="alert">{error}</p><button className="link" onClick={() => setAttempt((count) => count + 1)}>Retry</button></div>
      ) : !entries ? <p role="status">Loading activity…</p> : !entries.length ? (
        <p>No activity logged yet. In Chat, describe a workout or recovery check-in and confirm the draft.</p>
      ) : (
        Array.from(groups, ([day, dailyEntries]) => (
          <section className="activity-day" key={day} aria-labelledby={`activity-${day}`}>
            <h3 id={`activity-${day}`}>
              <time dateTime={day}>{parse(day).toLocaleDateString(undefined, {
                weekday: 'long', month: 'short', day: 'numeric', year: 'numeric',
              })}</time>
            </h3>
            <ul className="activity-entries">
              {dailyEntries.map((entry) => (
                <li key={entry.id}>
                  <ActivityThumbnail entry={entry} />
                  <ActivitySummary entry={entry} showDate={false} />
                </li>
              ))}
            </ul>
          </section>
        ))
      )}
    </main>
  )
}

function Fitness({ token, onLogout }) {
  const currentWeek = monday(new Date())
  const [week, setWeek] = useState(currentWeek)
  const [days, setDays] = useState(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    api(`/fitness/weekly?week=${week}`, { token, signal: controller.signal })
      .then((result) => { if (!controller.signal.aborted) setDays(result) })
      .catch((err) => {
        if (controller.signal.aborted) return
        if (err.status === 401) onLogout()
        setError(err.message)
      })
    return () => controller.abort()
  }, [token, onLogout, week, attempt])

  function changeWeek(offset) {
    setDays(null)
    setError('')
    setWeek(shift(week, offset))
  }

  const shortDate = (day) => parse(day).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
  const range = `${shortDate(week)} – ${shortDate(shift(week, 6))}, ${parse(shift(week, 6)).getFullYear()}`
  let summary
  if (days) {
    const sum = (key) => days.reduce((total, day) => total + (day[key] ?? 0), 0)
    const cardio = sum('cardio_sessions')
    const missing = sum('cardio_without_duration')
    const cardioDays = days.filter((day) => day.cardio_sessions).length
    const trainingDays = days.filter((day) => day.workouts).length
    const proteinDays = days.filter((day) => day.protein_g != null).length
    summary = [
      { label: 'Cardio', count: cardioDays, value: cardio > missing ? `${fmt(sum('cardio_minutes'))} min` : '—', detail: cardio ? `${cardio} ${cardio === 1 ? 'session' : 'sessions'}${missing ? ` · ${missing} untimed` : ''}` : 'Not logged' },
      { label: 'Workouts', count: trainingDays, value: fmt(sum('workouts')), detail: 'Sessions' },
      { label: 'Protein', count: proteinDays, value: proteinDays ? `${fmt(sum('protein_g') / proteinDays)} g` : '—', detail: proteinDays ? 'Daily average' : 'Not logged' },
    ]
  }

  return (
    <main className="fitness-page" aria-labelledby="fitness-title">
      <div className="fitness-hero">
        <h2 id="fitness-title">Weekly progress</h2>
        <div className="fitness-week">
          <button type="button" aria-label="Previous week" onClick={() => changeWeek(-7)}>‹</button>
          <p aria-live="polite">{range}</p>
          <button type="button" aria-label="Next week" disabled={week >= currentWeek} onClick={() => changeWeek(7)}>›</button>
        </div>
      </div>
      {error ? (
        <div className="fitness-content">
          <p role="alert">{error}</p>
          <button className="link" onClick={() => { setError(''); setAttempt((count) => count + 1) }}>Retry</button>
        </div>
      ) : !days ? <p className="fitness-content" role="status">Loading weekly progress…</p> : (
        <div className="fitness-content">
          <dl className="fitness-summary">
            {summary.map(({ label, count, value, detail }) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd className="fitness-ring" style={{ '--ring-progress': `${count / 7}turn` }}>
                  <span>{count}/7 <small>days</small></span>
                </dd>
                <dd className="fitness-metric">{value}<small>{detail}</small></dd>
              </div>
            ))}
          </dl>
          <table className="fitness-days">
            <caption>Daily breakdown</caption>
            <thead><tr><th scope="col">Day</th><th scope="col">Cardio</th><th scope="col">Workouts</th><th scope="col">Protein</th></tr></thead>
            <tbody>
              {days.map((day) => (
                <tr key={day.day}>
                  <th scope="row">{parse(day.day).toLocaleDateString(undefined, { weekday: 'short' })}</th>
                  <td>{day.cardio_minutes != null ? `${fmt(day.cardio_minutes)}m${day.cardio_without_duration ? ' + untimed' : ''}`
                    : day.cardio_sessions ? 'Untimed' : <NotLogged />}</td>
                  <td>{day.workouts || <NotLogged />}</td>
                  <td>{day.protein_g != null ? `${fmt(day.protein_g)} g` : <NotLogged />}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="fitness-note">Cardio sessions count toward workouts. Protein averages use days with meals logged.</p>
        </div>
      )}
    </main>
  )
}

function NotLogged() {
  return <span className="fitness-missing">Not logged</span>
}

function PhotoPicker({ disabled, onPhoto }) {
  const [open, setOpen] = useState(false)
  const toggle = useRef(null)
  const camera = useRef(null)
  const gallery = useRef(null)

  function select(input) {
    input.current.click()
    setOpen(false)
    toggle.current.focus()
  }

  function onChange(event) {
    const photo = event.currentTarget.files[0]
    event.currentTarget.value = ''
    if (photo) onPhoto(photo)
  }

  return (
    <div className="photo-picker" onKeyDown={(event) => {
      if (event.key === 'Escape' && open) {
        setOpen(false)
        toggle.current.focus()
      }
    }}>
      <input ref={camera} type="file" accept="image/*" capture="environment" hidden onChange={onChange} />
      <input ref={gallery} type="file" accept="image/*" hidden onChange={onChange} />
      <button ref={toggle} type="button" className="attach-meal" aria-label="Attach meal or menu photo"
        aria-expanded={open && !disabled} disabled={disabled} onClick={() => setOpen((shown) => !shown)}>＋</button>
      {open && !disabled && (
        <div className="photo-picker-options" role="group" aria-label="Photo source">
          <button type="button" onClick={() => select(camera)}>Take photo</button>
          <button type="button" onClick={() => select(gallery)}>Choose photo</button>
        </div>
      )}
    </div>
  )
}

function Chat({ token, onLogout, hidden }) {
  const [showSaved, setShowSaved] = useState(false)
  const [selected, setSelected] = useState(null)
  const [history, setHistory] = useState([])
  const [draft, setDraft] = useState('')
  const [pending, setPending] = useState('')
  const [pendingPhoto, setPendingPhoto] = useState(null)
  const [attachment, setAttachment] = useState(null)
  const [photoIntent, setPhotoIntent] = useState('meal')
  const [savingMeal, setSavingMeal] = useState(false)
  const [clearingChats, setClearingChats] = useState(false)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [historyError, setHistoryError] = useState('')
  const [reload, setReload] = useState(0)
  const thread = useRef(null)
  const retry = useRef(null)
  const activeConversation = useRef(null)
  const photoPreviews = useRef(new Map())

  useEffect(() => {
    const previews = photoPreviews.current
    return () => {
      previews.forEach((url) => URL.revokeObjectURL(url))
      previews.clear()
    }
  }, [])

  useEffect(() => {
    if (!selected) return
    const controller = new AbortController()
    setLoading(true)
    setHistoryError('')
    api(`/chat?conversation_id=${selected}`, { token, signal: controller.signal })
      .then((turns) => { if (!controller.signal.aborted) setHistory(turns) })
      .catch((err) => {
        if (controller.signal.aborted) return
        if (err.status === 401) onLogout()
        setHistoryError(err.message)
      })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [token, onLogout, reload, selected])

  useEffect(() => {
    if (!hidden && thread.current) thread.current.scrollTop = thread.current.scrollHeight
  }, [hidden, history, pending, showSaved])

  function openConversation(id = null) {
    if (pending || savingMeal) return
    setHistory([])
    setDraft('')
    setAttachment(null)
    setPhotoIntent('meal')
    setError('')
    setHistoryError('')
    setLoading(Boolean(id))
    if (id && id === selected) setReload((count) => count + 1)
    setSelected(id)
    activeConversation.current = id
    retry.current = null
    setShowSaved(false)
  }

  async function send(message, photo = null) {
    const intent = photo ? photoIntent : null
    const preference = intent === 'menu' ? message.trim() : ''
    message = photo ? (intent === 'menu' ? `Menu photo${preference ? ` · ${preference}` : ''}` : 'Meal photo') : message.trim()
    if (!message || pending || savingMeal || loading || historyError) return
    const previousAttempt = retry.current
    const id = previousAttempt?.message === message && previousAttempt.photo === photo ? previousAttempt.id : crypto.randomUUID()
    const conversationId = activeConversation.current ?? retry.current?.conversationId ?? crypto.randomUUID()
    retry.current = { message, id, conversationId, photo }
    if (photo) {
      const preview = URL.createObjectURL(photo)
      photoPreviews.current.set(id, preview)
      setPendingPhoto(preview)
    }
    setPending(message)
    if (!photo) setDraft('')
    setError('')
    try {
      let result
      if (photo) {
        const form = new FormData()
        const image = await shrink(photo, intent === 'menu' ? 1800 : 1024)
        if (!image) throw new Error('Couldn’t prepare this photo. Try another image.')
        form.append('image', image, 'meal.jpg')
        form.append('id', id)
        form.append('conversation_id', conversationId)
        form.append('intent', intent)
        form.append('preference', preference)
        form.append('local_day', ymd(new Date()))
        result = await api('/chat/meal-photo', { token, method: 'POST', body: form })
        setAttachment(null)
        if (intent === 'menu') setDraft('')
      } else {
        result = await api('/chat', {
          token,
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ id, message, conversation_id: conversationId, local_day: ymd(new Date()) }),
        })
      }
      activeConversation.current = conversationId
      setHistory((previous) => [
        ...previous.filter((turn) => turn.id !== result.id).map((turn) =>
          turn.id === result.saved_estimate_id ? { ...turn, meal_saved_day: result.meal_saved_day } : turn,
        ),
        result,
      ])
      retry.current = null
    } catch (err) {
      if (photo) {
        URL.revokeObjectURL(photoPreviews.current.get(id))
        photoPreviews.current.delete(id)
      }
      if (err.status === 401) onLogout()
      setError(err.message)
      if (!photo) setDraft(message)
    } finally {
      setPending('')
      setPendingPhoto(null)
    }
  }

  async function savePhoto(id, day) {
    if (pending || savingMeal) return
    setSavingMeal(true)
    setError('')
    try {
      const saved = await api(`/chat/meal-photo/${id}/save`, {
        token,
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ day, conversation_id: activeConversation.current }),
      })
      setHistory((previous) => previous.map((turn) => turn.id === id ? { ...turn, meal_saved_day: saved.day } : turn))
    } catch (err) {
      if (err.status === 401) onLogout()
      setError(err.message)
    } finally {
      setSavingMeal(false)
    }
  }

  async function saveActivity(id) {
    if (pending || savingMeal) return
    setSavingMeal(true)
    setError('')
    try {
      await api(`/activity/${id}`, { token, method: 'POST' })
      setHistory((previous) => previous.map((turn) => turn.id === id ? { ...turn, activity_saved: true } : turn))
    } catch (err) {
      if (err.status === 401) onLogout()
      setError(err.message)
    } finally {
      setSavingMeal(false)
    }
  }

  async function clearChats() {
    setClearingChats(true)
    try {
      await api('/conversations', { token, method: 'DELETE' })
      photoPreviews.current.forEach((url) => URL.revokeObjectURL(url))
      photoPreviews.current.clear()
      openConversation()
      setShowSaved(true)
    } catch (err) {
      if (err.status === 401) onLogout()
      throw err
    } finally {
      setClearingChats(false)
    }
  }

  const busy = Boolean(pending) || savingMeal || clearingChats

  return (
    <main className="chat" hidden={hidden}>
      <div className="conversation-actions">
        <button onClick={() => openConversation()} disabled={busy}>＋ New chat</button>
        <button onClick={() => setShowSaved((shown) => !shown)} aria-pressed={showSaved} disabled={busy}>Conversations</button>
      </div>
      {showSaved ? <SavedConversations token={token} onLogout={onLogout} onSelect={openConversation} onClear={clearChats} clearing={clearingChats} /> : <>
        <section ref={thread} className="chat-thread" aria-label="Conversation" role="log" tabIndex={0}>
          {loading && <p role="status">Loading conversation…</p>}
          {historyError && (
            <div>
              <p className="err" role="alert">{historyError}</p>
              <button className="link" onClick={() => setReload((count) => count + 1)}>Retry loading conversation</button>
            </div>
          )}
          {!loading && !historyError && !history.length && !pending && (
            <div className="chat-start">
              <h2>What are you working on?</h2>
              {PROMPTS.map((prompt) => <button key={prompt} onClick={() => send(prompt)}>{prompt}</button>)}
            </div>
          )}
          {history.map((turn) => (
            <div className="chat-turn" key={turn.id}>
              <div className="chat-user">
                {photoPreviews.current.has(turn.id) && <img className="chat-photo" src={photoPreviews.current.get(turn.id)} alt="Uploaded meal" />}
                {turn.message}
              </div>
              <div className="chat-reply">
                <AgentActivity specialists={turn.specialists} />
                <ReplyText reply={turn.reply} />
                {turn.meal_estimate && <MealSave turn={turn} busy={busy} onSave={savePhoto} />}
                {turn.activity_draft && (
                  <div className="activity-draft">
                    <ActivitySummary entry={turn.activity_draft} />
                    {turn.activity_saved ? <p className="meal-logged">Saved in Activity</p> : (
                      <button className="primary" disabled={busy} onClick={() => saveActivity(turn.id)}>
                        {turn.activity_draft.kind === 'workout' ? 'Save workout' : 'Save check-in'}
                      </button>
                    )}
                  </div>
                )}
              </div>
            </div>
          ))}
          {pending && <div className="chat-turn"><div className="chat-user">
            {pendingPhoto && <img className="chat-photo" src={pendingPhoto} alt="Uploading meal" />}
            {pending}
          </div><div className="chat-reply"><AgentActivity pending /></div></div>}
        </section>
        <form className="chat-form" onSubmit={(event) => { event.preventDefault(); send(draft, attachment) }}>
          {error && <p className="err" role="alert">{error}</p>}
          {attachment && <div className="chat-attachment">
            <span className="chat-attachment-name" title={attachment.name}>{attachment.name}</span>
            <select aria-label="Photo purpose" value={photoIntent} disabled={busy} onChange={(event) => setPhotoIntent(event.target.value)}>
              <option value="meal">Meal estimate</option>
              <option value="menu">Menu shortlist</option>
            </select>
            <button type="button" className="link" disabled={busy} onClick={() => setAttachment(null)}>Remove</button>
          </div>}
          <div>
            <PhotoPicker disabled={busy || loading || Boolean(historyError)} onPhoto={setAttachment} />
            <textarea aria-label="Your message"
              placeholder={attachment ? (photoIntent === 'menu' ? 'Preferences (optional)…' : 'Meal photo attached') : 'Message the assistant…'}
              rows={1} maxLength={attachment && photoIntent === 'menu' ? 1000 : 2000}
              value={attachment && photoIntent === 'meal' ? '' : draft}
              disabled={loading || Boolean(historyError)} readOnly={busy || Boolean(attachment && photoIntent === 'meal')}
              enterKeyHint="send"
              onKeyDown={(event) => {
                if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing || event.keyCode === 229) return
                event.preventDefault()
                if (!event.repeat) event.currentTarget.form.requestSubmit()
              }}
              onChange={(event) => setDraft(event.target.value)} />
            <button className="primary" disabled={(!attachment && !draft.trim()) || loading || busy || Boolean(historyError)}>Send</button>
          </div>
        </form>
      </>}
    </main>
  )
}

function Profile({ token, onLogout }) {
  const [profile, setProfile] = useState(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    setError('')
    api('/profile', { token, signal: controller.signal })
      .then(setProfile)
      .catch((err) => {
        if (controller.signal.aborted) return
        if (err.status === 401) onLogout()
        setError(err.message)
      })
    return () => controller.abort()
  }, [token, onLogout, attempt])

  return (
    <main className="profile-page" aria-labelledby="profile-title">
      <h2 id="profile-title">Fitness profile</h2>
      {error ? (
        <div><p className="err" role="alert">{error}</p><button className="link" onClick={() => setAttempt((count) => count + 1)}>Retry</button></div>
      ) : !profile ? <p role="status">Loading profile…</p> : (
        <dl className="profile-fields">
          <div><dt>Height</dt><dd>{profile.height_cm} cm</dd></div>
          <div><dt>Weight</dt><dd>{profile.weight_kg} kg</dd></div>
          <div><dt>BMI</dt><dd>{profile.bmi.toFixed(1)}</dd></div>
          <div><dt>Daily nutrition goal</dt><dd>{profile.daily_calorie_goal.toLocaleString()} kcal</dd></div>
          <div><dt>Dietary preferences</dt><dd>{profile.dietary_preferences}</dd></div>
          <div><dt>Health conditions</dt><dd>{profile.health_conditions}</dd></div>
          <div><dt>Medical dietary concerns</dt><dd>{profile.medical_dietary_concerns}</dd></div>
        </dl>
      )}
    </main>
  )
}

export default function App() {
  const [view, setView] = useState('chat')
  const [token, setToken] = useState(() => {
    try { return localStorage.getItem('token') } catch { return null }
  })
  const set = useCallback((t) => {
    try { t ? localStorage.setItem('token', t) : localStorage.removeItem('token') } catch {}
    setView('chat')
    setToken(t)
  }, [])
  const logout = useCallback(() => set(null), [set])
  const shell = useRef(null)

  useEffect(() => {
    const viewport = window.visualViewport
    const layout = shell.current
    if (!viewport || !layout) return
    function resize() {
      if (viewport.scale === 1) {
        layout.style.setProperty('--app-height', `${viewport.height}px`)
      } else {
        layout.style.removeProperty('--app-height')
      }
    }
    resize()
    viewport.addEventListener('resize', resize)
    return () => viewport.removeEventListener('resize', resize)
  }, [token])

  if (!token) return <Login onToken={set} />
  return (
    <div className="phone-shell" ref={shell}>
      <header className="chat-header">
        <div className="chat-brand"><span aria-hidden="true">✦</span><h1>{{ meals: 'Meal log', activity: 'Activity', fitness: 'Fitness' }[view] ?? 'Fitness Assistant'}</h1></div>
        <details className="profile-menu">
          <summary aria-label="Account menu"><span className="profile-avatar" aria-hidden="true" /></summary>
          <div className="profile-menu-items">
            <button onClick={(event) => {
              event.currentTarget.closest('details').open = false
              setView('profile')
            }}>Profile</button>
            <button onClick={logout}>Sign out</button>
          </div>
        </details>
      </header>
      <Chat token={token} onLogout={logout} hidden={view !== 'chat'} />
      {view === 'meals' && <Day token={token} onLogout={logout} />}
      {view === 'activity' && <ActivityLog token={token} onLogout={logout} onChat={() => setView('chat')} />}
      {view === 'fitness' && <Fitness token={token} onLogout={logout} />}
      {view === 'profile' && <Profile token={token} onLogout={logout} />}
      <nav className="app-nav" aria-label="Main navigation">
        <button onClick={() => setView('chat')} aria-current={view === 'chat' ? 'page' : undefined}>Chat</button>
        <button onClick={() => setView('meals')} aria-current={view === 'meals' ? 'page' : undefined}>Meals</button>
        <button onClick={() => setView('activity')} aria-current={view === 'activity' ? 'page' : undefined}>Activity</button>
        <button onClick={() => setView('fitness')} aria-current={view === 'fitness' ? 'page' : undefined}>Fitness</button>
      </nav>
    </div>
  )
}
