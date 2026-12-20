import { useState } from 'react';
import {
  CORRIDOR_ID,
  DEFAULT_REPLAY_INPUT,
  DESTINATION_STATION_ID,
  INBOUND_RUNS,
  INTERCHANGE_STATION_ID,
  ONWARD_RUNS,
} from '../data/corridor';
import type {
  ApiSourceMode,
  CreateTripInput,
  TransferPreference,
  TripMode,
} from '../types';
import { ArrowRightIcon, TrashIcon } from './Icons';

export interface SavedJourneyEntry {
  tripId: string;
  tripToken: string;
  apiSource: ApiSourceMode;
  onwardRunId: string;
  onwardCode: string;
  onwardDep: string;
  transferPreference: TransferPreference;
  mode: TripMode | 'operator_replay';
  stepIndex: number;
  lastStatus: string;
  savedAt: string;
}

interface TripSetupCardProps {
  apiSource: ApiSourceMode;
  loading: boolean;
  savedJourneys: SavedJourneyEntry[];
  onCreateTrip: (input: CreateTripInput) => void;
  onOpenSaved: (entry: SavedJourneyEntry) => void;
  onDeleteSaved: (tripId: string) => void;
}

export function TripSetupCard({
  apiSource,
  loading,
  savedJourneys,
  onCreateTrip,
  onOpenSaved,
  onDeleteSaved,
}: TripSetupCardProps) {
  const [inboundRunId, setInboundRunId] = useState(DEFAULT_REPLAY_INPUT.inbound_run_id);
  const [onwardRunId, setOnwardRunId] = useState(DEFAULT_REPLAY_INPUT.onward_run_id);
  const [preference, setPreference] = useState<TransferPreference>('standard');
  const [mode, setMode] = useState<TripMode>('replay');

  const selectedOnward = ONWARD_RUNS.find((r) => r.run_id === onwardRunId) ?? ONWARD_RUNS[0];

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    onCreateTrip({
      corridor_id: CORRIDOR_ID,
      inbound_run_id: inboundRunId,
      onward_run_id: onwardRunId,
      interchange_station_id: INTERCHANGE_STATION_ID,
      destination_station_id: DESTINATION_STATION_ID,
      transfer_preference: preference,
      mode: apiSource === 'mock' ? 'replay' : mode,
    });
  };

  return (
    <div>
      <div className="planner-intro">
        <div className="planner-header">
          <div className="eyebrow">Rail connection intelligence</div>
          <h1 className="planner-title">Know which train<br />you can still catch.</h1>
          <p className="planner-subtitle">When fog disrupts your first train, your next departure is only useful if you can reach the platform. Plan around uncertainty, not a single ETA.</p>
          <button type="button" className="btn btn-primary" disabled={loading} onClick={() => onCreateTrip(DEFAULT_REPLAY_INPUT)}>
            {loading ? 'Opening journey…' : 'Run the fog scenario'} <ArrowRightIcon size={16} />
          </button>
          <span className="intro-note">4 checkpoints · synthetic replay · {apiSource === 'mock' ? 'offline engine snapshots' : apiSource === 'local' ? 'local Python engine' : 'AWS decision engine'}</span>
        </div>
        <div className="departure-preview" aria-label="Example of a connection decision">
          <div className="preview-top"><span>DEMO JUNCTION</span><span>17:35 IST</span></div>
          <span className="preview-label">Latest arrival for WS-212</span>
          <div className="preview-time">17:56<span> IST</span></div>
          <div className="preview-line"><span>18:00–18:08</span><span>18:12</span></div>
          <div className="preview-track"><i /><b /></div>
          <div className="preview-line muted"><span>Boarding-ready window</span><span>Departure</span></div>
          <div className="preview-bottom"><span>Estimated margin</span><strong>+4 min</strong></div>
        </div>
      </div>

      <div className="planner-layout">
        <section className="card card-pad">
          <div style={{ marginBottom: 18 }}>
            <h2 style={{ margin: 0, fontFamily: 'var(--font-display)', fontSize: '1.15rem' }}>
              Monitor a connection
            </h2>
            <p className="kpi-sub" style={{ marginTop: 3 }}>
              20 Dec 2026 (IST) · Synthetic winter corridor preview
            </p>
          </div>

          <form className="route-form" onSubmit={handleSubmit}>
            <div className="route-visual">
              <div className="route-node">
                <strong>Northgate</strong>
                <span>WS-101 · 16:20</span>
              </div>
              <div className="route-connector" />
              <div className="route-node" style={{ textAlign: 'center' }}>
                <strong>Demo Junction</strong>
                <span>Transfer Hub</span>
              </div>
              <div className="route-connector" />
              <div className="route-node" style={{ textAlign: 'right' }}>
                <strong>South Terminal</strong>
                <span>
                  {selectedOnward.service_code} · {selectedOnward.departure}
                </span>
              </div>
            </div>

            <div className="grid-2">
              <label className="field">
                <span className="field-label">Inbound train (current leg)</span>
                <select
                  className="input"
                  value={inboundRunId}
                  onChange={(e) => setInboundRunId(e.target.value)}
                >
                  {INBOUND_RUNS.map((run) => (
                    <option key={run.run_id} value={run.run_id}>
                      {run.service_code} · sched. 17:45
                    </option>
                  ))}
                </select>
              </label>

              <label className="field">
                <span className="field-label">Connecting departure</span>
                <select
                  className="input"
                  value={onwardRunId}
                  onChange={(e) => setOnwardRunId(e.target.value)}
                >
                  {ONWARD_RUNS.map((run) => (
                    <option key={run.run_id} value={run.run_id}>
                      {run.service_code} · {run.departure} (Plat {run.platform})
                    </option>
                  ))}
                </select>
              </label>
            </div>

            <div className="field">
              <span className="field-label">Walking pace &amp; boarding buffer</span>
              <div className="choice-grid">
                <button
                  type="button"
                  className={`choice-card ${preference === 'standard' ? 'active' : ''}`}
                  onClick={() => setPreference('standard')}
                >
                  <strong>Standard pace</strong>
                  <span>12–16 min nearby · 18–22 min long</span>
                </button>
                <button
                  type="button"
                  className={`choice-card ${preference === 'extra_time' ? 'active' : ''}`}
                  onClick={() => setPreference('extra_time')}
                >
                  <strong>Extra time (+5 min)</strong>
                  <span>Luggage, crowds, or step-free access</span>
                </button>
              </div>
            </div>

            <div className="field">
              <span className="field-label">Telemetry source</span>
              <div className="choice-grid">
                <button
                  type="button"
                  className={`choice-card ${mode === 'replay' || apiSource === 'mock' ? 'active' : ''}`}
                  onClick={() => setMode('replay')}
                >
                  <strong>Scenario Simulation</strong>
                  <span>Step through timed fog delay &amp; shift</span>
                </button>
                <button
                  type="button"
                  disabled={apiSource === 'mock'}
                  className={`choice-card ${mode === 'manual' && apiSource !== 'mock' ? 'active' : ''}`}
                  onClick={() => setMode('manual')}
                >
                  <strong>Manual Reports</strong>
                  <span>{apiSource === 'mock' ? 'Requires cloud / local API' : 'Enter custom ETA & platform updates'}</span>
                </button>
              </div>
            </div>

            <button type="submit" className="btn btn-primary btn-full" disabled={loading}>
              <span>{loading ? 'Creating journey…' : 'Start Monitoring Connection'}</span>
              <ArrowRightIcon size={16} />
            </button>
          </form>
        </section>

        <div className="stack-md">
          <section className="card card-pad">
            <h3 style={{ margin: 0, fontFamily: 'var(--font-display)', fontSize: '1.02rem' }}>
              Saved journeys
            </h3>
            <p className="kpi-sub" style={{ marginTop: 3 }}>
              Resume any trip stored in this browser
            </p>

            {savedJourneys.length === 0 ? (
              <p className="empty-state">No saved journeys. Start a connection to save it on this device.</p>
            ) : (
              <div className="saved-list">
                {savedJourneys.map((entry) => (
                  <div key={entry.tripId} className="saved-item">
                    <div
                      className="saved-info"
                      onClick={() => onOpenSaved(entry)}
                      role="button"
                      tabIndex={0}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') onOpenSaved(entry);
                      }}
                    >
                      <div className="saved-route">
                        WS-101 → {entry.onwardCode}{' '}
                        <span className="mono" style={{ fontWeight: 500, color: 'var(--ink-muted)' }}>
                          ({entry.onwardDep})
                        </span>
                      </div>
                      <div className="saved-meta">
                        {entry.apiSource.toUpperCase()} ·{' '}
                        {entry.transferPreference === 'extra_time' ? '+5m pace' : 'Standard'} ·{' '}
                        {entry.lastStatus}
                      </div>
                    </div>
                    <button
                      type="button"
                      className="btn-icon"
                      title="Remove saved journey"
                      onClick={() => onDeleteSaved(entry.tripId)}
                    >
                      <TrashIcon size={15} />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </section>

          <section className="card card-pad">
            <h3 style={{ margin: 0, fontFamily: 'var(--font-display)', fontSize: '1.02rem' }}>
              Corridor timetable
            </h3>
            <p className="kpi-sub" style={{ marginTop: 3 }}>
              Evening onward departures from Demo Junction
            </p>
            <div className="corridor-schedule">
              {ONWARD_RUNS.map((svc) => (
                <div key={svc.run_id} className="sched-row">
                  <span>
                    <strong className="mono">{svc.service_code}</strong>{' '}
                    <span style={{ color: 'var(--ink-muted)' }}>· Plat {svc.platform}</span>
                  </span>
                  <span className="mono" style={{ fontWeight: 600 }}>
                    {svc.departure} IST
                  </span>
                </div>
              ))}
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}
