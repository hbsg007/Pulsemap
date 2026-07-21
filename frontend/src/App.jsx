import { useState, useEffect, useCallback } from 'react'
import {
  LineChart, Line, BarChart, Bar, XAxis, YAxis, Tooltip,
  ResponsiveContainer, CartesianGrid, Cell
} from 'recharts'
import SkillCard from './SkillCard'

const API = '/api'

const CAT_COLOR = { language: '#5b8def', framework: '#c77dff', tool: '#ffb020' }

// Heatmap cell tint: category hue, opacity scaled by score.
function cellStyle(cat, score) {
  const base = CAT_COLOR[cat] || '#5b8def'
  const intensity = Math.min(Math.max(score, 0), 110) / 110
  const alpha = 0.12 + intensity * 0.30
  return { background: hexA(base, alpha) }
}
function hexA(hex, a) {
  const n = parseInt(hex.slice(1), 16)
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${a.toFixed(2)})`
}
function arrow(dir) { return dir === 'rising' ? '▲' : dir === 'falling' ? '▼' : '–' }
function fmtTime(iso) {
  if (!iso) return '—'
  try { return new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) }
  catch { return '—' }
}

export default function App() {
  const [trends, setTrends] = useState([])
  const [insights, setInsights] = useState([])
  const [stats, setStats] = useState(null)
  const [sources, setSources] = useState([])
  const [history, setHistory] = useState([])
  const [selected, setSelected] = useState('Python')
  const [cardSkill, setCardSkill] = useState(null)
  const [direction, setDirection] = useState('')
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState(null)

  const load = useCallback(async () => {
    setError(null)
    try {
      const q = direction ? `?direction=${direction}&limit=30` : '?limit=30'
      const [t, i, s, src] = await Promise.all([
        fetch(`${API}/trends${q}`), fetch(`${API}/insights`),
        fetch(`${API}/stats`), fetch(`${API}/sources`),
      ])
      if (![t, i, s, src].every(r => r.ok)) throw new Error('bad response')
      setTrends((await t.json()).trends)
      setInsights((await i.json()).insights.slice(0, 6))
      setStats(await s.json())
      setSources((await src.json()).sources)
    } catch {
      setError('Cannot reach the backend on :8000. Make sure the backend terminal is still running.')
    } finally { setLoading(false) }
  }, [direction])

  const loadHistory = useCallback(async (name) => {
    try {
      const res = await fetch(`${API}/skills/${encodeURIComponent(name)}`)
      if (!res.ok) return
      const data = await res.json()
      setHistory(data.history.map((h, i) => ({ point: i + 1, score: h.trend_score })))
    } catch { /* ignore */ }
  }, [])

  useEffect(() => { load() }, [load])
  useEffect(() => { loadHistory(selected) }, [selected, loadHistory])

  async function refresh() {
    setRefreshing(true)
    try { await fetch(`${API}/refresh`, { method: 'POST' }); await load(); await loadHistory(selected) }
    finally { setRefreshing(false) }
  }

  const rising = trends.filter(t => t.direction === 'rising').slice(0, 5)
  const falling = trends.filter(t => t.direction === 'falling').slice(0, 5)
  const sourceData = sources.map(s => ({ name: s.source, signals: s.count }))

  return (
    <div className="app">
      <header>
        <div className="brand">
          <span className="pulse-dot" />
          <div>
            <div className="logo">Pulse<b>Map</b></div>
            <div className="tagline mono">SIGNAL ENGINE · GITHUB / HACKER NEWS / JOBS · updated {fmtTime(stats?.last_updated)}</div>
          </div>
        </div>
        <div className="controls">
          <select className="filter" value={direction} onChange={e => setDirection(e.target.value)}>
            <option value="">All signals</option>
            <option value="rising">Rising only</option>
            <option value="falling">Falling only</option>
            <option value="flat">Flat only</option>
          </select>
          <button className="btn" onClick={refresh} disabled={refreshing}>
            {refreshing ? 'SYNCING…' : '↻ REFRESH'}
          </button>
        </div>
      </header>

      {loading && <div className="loading"><span className="spin" />Loading signals…</div>}
      {error && <div className="error">{error}</div>}

      {!loading && !error && (
        <>
          <div className="kpis">
            <div className="kpi"><div className="label">Signals ingested</div><div className="value mono">{stats?.total_signals ?? '—'}</div></div>
            <div className="kpi"><div className="label">Skills tracked</div><div className="value mono">{stats?.tracked_skills ?? '—'}</div></div>
            <div className="kpi rise"><div className="label">Rising</div><div className="value mono">{stats?.rising ?? '—'}</div></div>
            <div className="kpi fall"><div className="label">Falling</div><div className="value mono">{stats?.falling ?? '—'}</div></div>
            <div className="kpi"><div className="label">Top signal</div><div className="value">{stats?.top_skill?.skill ?? '—'}</div></div>
          </div>

          <div className="grid">
            <div className="panel">
              <div className="panel-head"><h2>Trend Heatmap</h2><span className="hint">click any skill for full analysis</span></div>
              <div className="heatmap">
                {trends.map(t => (
                  <div key={t.skill}
                       className={`cell ${selected === t.skill ? 'active' : ''}`}
                       style={cellStyle(t.category, t.trend_score)}
                       onClick={() => { setSelected(t.skill); setCardSkill(t.skill) }}>
                    <span className="arrow" style={{ color: t.direction === 'rising' ? 'var(--rising)' : t.direction === 'falling' ? 'var(--falling)' : 'var(--muted)' }}>{arrow(t.direction)}</span>
                    <div className="cat mono" style={{ color: CAT_COLOR[t.category] }}>{t.category}</div>
                    <div className="name">{t.skill}</div>
                    <div className="score mono">{t.trend_score}</div>
                  </div>
                ))}
              </div>
            </div>

            <div className="panel">
              <div className="panel-head"><h2>Top Movers</h2></div>
              <div className="movers">
                {rising.map(t => (
                  <div key={t.skill} className="mover">
                    <div className="left"><span className="tag rising">RISE</span>{t.skill}</div>
                    <span className="pct up mono">+{(t.growth_rate * 100).toFixed(0)}%</span>
                  </div>
                ))}
                {falling.map(t => (
                  <div key={t.skill} className="mover">
                    <div className="left"><span className="tag falling">FALL</span>{t.skill}</div>
                    <span className="pct down mono">{(t.growth_rate * 100).toFixed(0)}%</span>
                  </div>
                ))}
                {rising.length === 0 && falling.length === 0 && <div className="loading">No movers in this view.</div>}
              </div>
            </div>
          </div>

          <div className="grid">
            <div className="panel">
              <div className="panel-head"><h2>{selected} · Score Trajectory</h2><span className="hint">refresh to add points</span></div>
              <ResponsiveContainer width="100%" height={220}>
                <LineChart data={history} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1c2433" />
                  <XAxis dataKey="point" stroke="#4a5568" fontSize={11} />
                  <YAxis stroke="#4a5568" fontSize={11} />
                  <Tooltip contentStyle={{ background: '#181d28', border: '1px solid #2e3850', borderRadius: 8, fontSize: 12 }} />
                  <Line type="monotone" dataKey="score" stroke="#3ddc84" strokeWidth={2.5} dot={{ r: 3, fill: '#3ddc84' }} />
                </LineChart>
              </ResponsiveContainer>
            </div>

            <div className="panel">
              <div className="panel-head"><h2>Signal Sources</h2><span className="hint">latest run</span></div>
              <ResponsiveContainer width="100%" height={220}>
                <BarChart data={sourceData} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1c2433" />
                  <XAxis dataKey="name" stroke="#4a5568" fontSize={11} />
                  <YAxis stroke="#4a5568" fontSize={11} />
                  <Tooltip contentStyle={{ background: '#181d28', border: '1px solid #2e3850', borderRadius: 8, fontSize: 12 }} cursor={{ fill: 'rgba(61,220,132,0.06)' }} />
                  <Bar dataKey="signals" radius={[5, 5, 0, 0]}>
                    {sourceData.map((s, i) => (
                      <Cell key={i} fill={s.name === 'github' ? '#5b8def' : s.name === 'hackernews' ? '#ff8533' : '#ffb020'} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="panel full">
            <div className="panel-head"><h2>What to Learn Next · AI Insights</h2><span className="hint">generated from structured trend data</span></div>
            <div className="insights">
              {insights.map(i => (
                <div key={i.skill} className="insight">
                  <div className="skill">{i.skill}</div>
                  <div className="summary">{i.summary}</div>
                  <div className="rec">→ {i.recommend}</div>
                </div>
              ))}
            </div>
          </div>
        </>
      )}
      {cardSkill && <SkillCard name={cardSkill} onClose={() => setCardSkill(null)} />}
    </div>
  )
}
