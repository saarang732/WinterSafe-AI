import benchmark from '../../../docs/benchmark-results.json';
import { downloadJson } from '../utils/download';
import { ShieldCheckIcon } from './Icons';

export function InsightsView() {
  return (
    <div>
      <div className="planner-header">
        <div className="eyebrow">Methodology &amp; Verification</div>
        <h1 className="planner-title">Measured performance</h1>
        <p className="planner-subtitle">
          Evaluated across 14 independently labeled synthetic disruption scenarios
          (36 decision evaluations) comparing RailMargin&apos;s interval engine against
          a point-ETA baseline with a fixed 10-minute transfer.
        </p>
      </div>

      <div className="insights-grid">
        <div className="card stat-card">
          <div className="eyebrow">Timely Warnings</div>
          <div className="stat-num tabular">10 / 10</div>
          <div className="kpi-sub">100% vs 20% baseline</div>
        </div>
        <div className="card stat-card">
          <div className="eyebrow">Workable Backups</div>
          <div className="stat-num tabular">10 / 10</div>
          <div className="kpi-sub">100% vs 60% baseline</div>
        </div>
        <div className="card stat-card">
          <div className="eyebrow">Automated Tests</div>
          <div className="stat-num tabular">117</div>
          <div className="kpi-sub">116 backend checks + offline replay parity</div>
        </div>
        <div className="card stat-card">
          <div className="eyebrow">HTTP Checks</div>
          <div className="stat-num tabular">67 / 67</div>
          <div className="kpi-sub">Previously verified on AWS API</div>
        </div>
      </div>

      <div className="chart-grid">
        <section className="card card-pad">
          <h3 style={{ margin: 0, fontFamily: 'var(--font-display)', fontSize: '1.08rem' }}>
            Disruption Detection &amp; Recovery Rate
          </h3>
          <p className="kpi-sub" style={{ marginTop: 4 }}>
            Synthetic replay benchmark (10 disrupted / missed connections)
          </p>

          <div className="bar-group">
            <div className="bar-row">
              <div className="bar-meta">
                <span>RailMargin · Timely warnings</span>
                <span className="mono">100% (10/10)</span>
              </div>
              <div className="bar-track">
                <div className="bar-fill" style={{ width: '100%', background: 'var(--ok)' }} />
              </div>
            </div>

            <div className="bar-row">
              <div className="bar-meta">
                <span>Point-ETA 10m baseline · Timely warnings</span>
                <span className="mono">20% (2/10)</span>
              </div>
              <div className="bar-track">
                <div className="bar-fill" style={{ width: '20%', background: '#94a3b8' }} />
              </div>
            </div>

            <div className="bar-row">
              <div className="bar-meta">
                <span>RailMargin · Workable backup</span>
                <span className="mono">100% (10/10)</span>
              </div>
              <div className="bar-track">
                <div className="bar-fill" style={{ width: '100%', background: 'var(--accent)' }} />
              </div>
            </div>

            <div className="bar-row">
              <div className="bar-meta">
                <span>Point-ETA 10m baseline · Workable backup</span>
                <span className="mono">60% (6/10)</span>
              </div>
              <div className="bar-track">
                <div className="bar-fill" style={{ width: '60%', background: '#cbd5e1' }} />
              </div>
            </div>
          </div>
        </section>

        <section className="card card-pad">
          <h3 style={{ margin: 0, fontFamily: 'var(--font-display)', fontSize: '1.08rem' }}>
            Conservative Trade-offs (Disclosed)
          </h3>
          <p className="kpi-sub" style={{ marginTop: 4 }}>
            Conservative margins can prefer a later departure over a tighter transfer
          </p>

          <div className="bar-group">
            <div className="bar-row">
              <div className="bar-meta">
                <span>Unnecessary final warnings (of 4 caught)</span>
                <span className="mono">1 / 4 (25%)</span>
              </div>
              <div className="bar-track">
                <div className="bar-fill" style={{ width: '25%', background: 'var(--risk)' }} />
              </div>
            </div>

            <div className="bar-row">
              <div className="bar-meta">
                <span>Conservative backup skips (of 10 disrupted)</span>
                <span className="mono">3 / 10 (30%)</span>
              </div>
              <div className="bar-track">
                <div className="bar-fill" style={{ width: '30%', background: 'var(--risk)' }} />
              </div>
            </div>
          </div>

          <div style={{ marginTop: 18, paddingTop: 14, borderTop: '1px solid var(--border)', fontSize: '0.82rem', color: 'var(--ink-secondary)', lineHeight: 1.55 }}>
            <strong>Freshness Policy:</strong> Observations aged 0–10 min are fresh.
            From 11–25 min, the upper ETA bound widens once by <strong>+8 min</strong>.
            Beyond 25 min, status becomes <code>status_unavailable</code> rather than
            fabricating a confirmed delay or catchable train.
          </div>
        </section>
      </div>

      <section className="card card-pad">
        <div className="evidence-heading">
          <div><h3 className="section-heading">All 14 benchmark scenarios</h3><p className="kpi-sub">Inspect misses, recovery and conservative choices individually.</p></div>
          <button className="btn btn-outline btn-sm" onClick={() => downloadJson('railmargin-benchmark-results.json', benchmark)}>Download raw benchmark</button>
        </div>
        <div className="table-wrap"><table className="data-table">
          <thead><tr><th>Scenario</th><th>Original caught?</th><th>RailMargin result</th><th>Backup</th><th>Trade-off</th></tr></thead>
          <tbody>{benchmark.rows.map(row => <tr key={row.case_id}>
            <td>{row.scenario_name}</td><td>{row.original_caught ? 'Yes' : 'No'}</td>
            <td>{row.final_status.replaceAll('_', ' ')}</td>
            <td className="mono">{row.recommended_run_id?.split(':')[1] ?? '—'}</td>
            <td>{row.unnecessary_warning ? 'Unnecessary warning' : row.conservative_tradeoff ? 'Later backup' : '—'}</td>
          </tr>)}</tbody>
        </table></div>
      </section>
      <section className="card card-pad">
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
          <ShieldCheckIcon size={18} />
          <h3 style={{ margin: 0, fontFamily: 'var(--font-display)', fontSize: '1.08rem' }}>
            AWS serverless architecture · ap-south-1
          </h3>
        </div>
        <p className="kpi-sub">
          Deterministic Python 3.12 decision engine powering API updates, scheduled monitoring,
          and deduplicated passenger email alerts.
        </p>

        <div className="arch-grid">
          <div className="arch-tile">
            <strong>Amazon API Gateway</strong>
            <span>HTTP API endpoints for trip creation, retrieval, replay advance, and observation updates.</span>
          </div>
          <div className="arch-tile">
            <strong>AWS Lambda (Python 3.12)</strong>
            <span>Shared pure interval engine with strict timezone-aware IST validation and bearer auth.</span>
          </div>
          <div className="arch-tile">
            <strong>Amazon DynamoDB</strong>
            <span>On-demand storage with conditional writes enforcing monotonic snapshots &amp; alert dedup.</span>
          </div>
          <div className="arch-tile">
            <strong>EventBridge Scheduler</strong>
            <span>1-minute cadence monitor advancing active operator journeys and evaluating risk episodes.</span>
          </div>
          <div className="arch-tile">
            <strong>Amazon SNS</strong>
            <span>Team inbox subscription tested for escalation and backup-withdrawal notifications.</span>
          </div>
          <div className="arch-tile">
            <strong>Amazon CloudWatch</strong>
            <span>Structured JSON logs linking every delivered alert&apos;s <code>event_id</code> to its execution.</span>
          </div>
        </div>
      </section>
    </div>
  );
}
