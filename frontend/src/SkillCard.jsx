import { useState, useEffect } from 'react'
import {
  LineChart, Line, ResponsiveContainer, BarChart, Bar, XAxis, YAxis, Tooltip, Cell
} from 'recharts'

const API = '/api'
const SRC_COLOR = { github: '#5b8def', hackernews: '#ff8533', jobs: '#ffb020' }

export default function SkillCard({ name, onClose }) {
  const [card, setCard] = useState(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let alive = true
    setLoading(true)
    fetch(`${API}/skills/${encodeURIComponent(name)}/card`)
      .then(r => r.ok ? r.json() : null)
      .then(d => { if (alive) { setCard(d); setLoading(false) } })
      .catch(() => { if (alive) setLoading(false) })
    return () => { alive = false }
  }, [name])

  const cur = card?.current
  const breakdown = cur?.breakdown ? Object.entries(cur.breakdown).map(([s, v]) => ({ name: s, value: v })) : []
  const history = (card?.history || []).map((h, i) => ({ point: i + 1, score: h.trend_score }))

  return (
    <div className="overlay" onClick={onClose}>
      <div className="card-modal" onClick={e => e.stopPropagation()}>
        <button className="card-close" onClick={onClose} aria-label="Close">✕</button>

        {loading && <div className="loading">Loading {name}…</div>}

        {!loading && card && (
          <>
            <div className="card-top">
              <div>
                <div className="card-cat mono">{card.category}</div>
                <div className="card-name">{card.skill}</div>
              </div>
              {cur && (
                <div className="card-score">
                  <div className="big mono">{cur.trend_score}</div>
                  <div className={`card-dir ${cur.direction}`}>
                    {cur.direction === 'rising' ? '▲' : cur.direction === 'falling' ? '▼' : '–'} {(cur.growth_rate * 100).toFixed(0)}%
                  </div>
                </div>
              )}
            </div>

            {card.insight && (
              <div className="card-insight">
                <div className="card-label">Why it's moving</div>
                <p>{card.insight.summary}</p>
                <p className="card-rec">→ {card.insight.recommend}</p>
              </div>
            )}

            <div className="card-grid">
              <div>
                <div className="card-label">Signal trajectory</div>
                <ResponsiveContainer width="100%" height={120}>
                  <LineChart data={history} margin={{ top: 6, right: 6, left: -24, bottom: 0 }}>
                    <Line type="monotone" dataKey="score" stroke="#3ddc84" strokeWidth={2} dot={false} />
                    <YAxis hide domain={['dataMin', 'dataMax']} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
              <div>
                <div className="card-label">Source breakdown</div>
                <ResponsiveContainer width="100%" height={120}>
                  <BarChart data={breakdown} margin={{ top: 6, right: 6, left: -24, bottom: 0 }}>
                    <XAxis dataKey="name" stroke="#4a5568" fontSize={10} />
                    <YAxis hide />
                    <Tooltip contentStyle={{ background: '#181d28', border: '1px solid #2e3850', borderRadius: 8, fontSize: 12 }} cursor={{ fill: 'rgba(255,255,255,0.04)' }} />
                    <Bar dataKey="value" radius={[4, 4, 0, 0]}>
                      {breakdown.map((b, i) => <Cell key={i} fill={SRC_COLOR[b.name] || '#888'} />)}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="card-label">Related skills <span className="mono" style={{ color: 'var(--dim)' }}>(seen together)</span></div>
            <div className="related">
              {card.related.length === 0 && <span className="mono" style={{ color: 'var(--dim)', fontSize: 12 }}>none in this run</span>}
              {card.related.map(r => (
                <span key={r.skill} className="chip">{r.skill}<b>{r.co_mentions}</b></span>
              ))}
            </div>
          </>
        )}
      </div>
    </div>
  )
}
