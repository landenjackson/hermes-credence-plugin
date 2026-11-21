/* credence — sidebar page + pane (v0.23 SDK).
   Mirrors the kaggle-competitions surface pattern: a "Credence" sidebar row
   opening a full page, plus a docked pane. Read-only: the dashboard API
   exposes the snapshot; promote/demote stay in chat with the Owner. */
import { jsx as _jsx, jsxs as _jsxs, Fragment as _Fragment } from 'react/jsx-runtime'
import { useEffect, useState } from 'react'
import { ROUTES_AREA, SIDEBAR_NAV_AREA, PALETTE_AREA } from '@hermes/plugin-sdk'

const REFRESH_MS = 60000

function esc(s) {
  return String(s == null ? '' : s).replace(/[&<>\"]/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '\"': '&quot;'
  }[c]))
}

let _rest = null
const get = (path) => (_rest ? _rest(path) : Promise.reject(new Error('transport unavailable')))

const LEVEL_COLOR = {
  Owner: 'var(--ui-accent)',
  Verified: '#5aa9ff',
  Acquaintance: 'var(--ui-text-secondary)',
  Stranger: 'var(--ui-text-quaternary)'
}

function LevelBadge({ level }) {
  const color = LEVEL_COLOR[level] || 'var(--ui-text-secondary)'
  return _jsx('span', {
    style: {
      color, border: '1px solid ' + color, borderRadius: '10px',
      padding: '1px 10px', fontSize: '11px', fontWeight: 600, whiteSpace: 'nowrap'
    },
    children: esc(level)
  })
}

function Trust() {
  const [data, setData] = useState(null)
  const [err, setErr] = useState(null)

  useEffect(() => {
    let alive = true
    const tick = () => {
      get('/trust')
        .then(d => { if (alive) { setData(d); setErr(null) } })
        .catch(e => { if (alive) setErr(e) })
    }
    tick()
    const t = setInterval(tick, REFRESH_MS)
    return () => { alive = false; clearInterval(t) }
  }, [])

  if (err) return _jsx('div', { style: page(), children: [
    _jsx('h2', { style: h2s(), children: 'Credence' }),
    _jsx('p', { style: { color: 'var(--ui-text-secondary)' }, children: 'API: ' + esc(err.message || String(err)) })
  ] })
  if (!data) return _jsx('div', { style: page(), children: _jsx('h2', { style: h2s(), children: 'Loading…' }) })

  const ids = data.identities || []
  const rows = ids.map(i => _jsx('div', {
    key: i.user_key,
    style: { display: 'flex', gap: '14px', padding: '9px 0', borderBottom: '1px solid var(--ui-stroke-secondary)', alignItems: 'baseline' },
    children: [
      _jsx('span', { style: { color: 'var(--ui-text-primary)', fontSize: '13px', flex: 1, fontFamily: 'monospace' },
        children: esc(i.user_key) }),
      _jsx(LevelBadge, { level: i.level_name }),
      _jsx('span', { style: { color: 'var(--ui-text-quaternary)', fontSize: '11px', minWidth: '70px', textAlign: 'right' },
        children: i.strikes > 0 ? (i.strikes + ' strike' + (i.strikes > 1 ? 's' : '')) : '' }),
      _jsx('span', { style: { color: 'var(--ui-text-quaternary)', fontSize: '11px', whiteSpace: 'nowrap' },
        children: esc((i.first_seen || '').slice(0, 10)) })
    ]
  }))

  return _jsx('div', { style: { ...page(), maxWidth: '860px' }, children: [
    _jsx('h2', { style: h2s(), children: 'Credence — per-human trust' }),
    _jsx('div', { style: { color: 'var(--ui-text-tertiary)', fontSize: '13px', marginBottom: '22px' },
      children: 'Stranger < Acquaintance < Verified < Owner. Promote in chat: only the Owner can.' }),
    _jsx('div', { style: rows.length ? {} : { color: 'var(--ui-text-tertiary)', fontSize: '13px' },
      children: rows.length ? rows : 'No identities yet — they appear the first time someone messages the agent.' }),
    _jsxs('div', { style: { marginTop: '26px', color: 'var(--ui-text-tertiary)', fontSize: '12px' }, children: [
      esc('Mapped sessions: ' + (data.mapped_sessions || 0)),
      _jsx('span', { children: ' · ' }),
      esc('Owner configured: ' + (data.owner_configured ? 'yes' : 'NO — set credence.owner_platform_user'))
    ] })
  ] })
}

function h2s() { return { color: 'var(--ui-text-primary)', margin: '0 0 24px', fontWeight: 600 } }
function page() { return { padding: '28px', color: 'var(--ui-text-secondary)', fontSize: '14px' } }

export default {
  id: 'credence',
  name: 'Credence',
  register(ctx) {
    _rest = (path, opts) => ctx.rest(path, opts)

    ctx.register({ id: 'page', area: ROUTES_AREA, data: { path: '/credence' }, render: () => _jsx(Trust, {}) })
    ctx.register({ id: 'nav', area: SIDEBAR_NAV_AREA, data: { path: '/credence', label: 'Credence', codicon: 'shield' } })
    ctx.register({ id: 'palette', area: PALETTE_AREA, data: { label: 'Open Credence trust board', run: () => ctx.navigate('/credence') } })

    ctx.register({ id: 'pane', area: 'panes', title: 'credence',
      data: { placement: 'right', width: '237px' }, render: () => _jsx(Trust, {}) })
  }
}
