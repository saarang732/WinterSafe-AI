import { useEffect, useState } from 'react';
import {
  INBOUND_RUNS,
  INTERCHANGE_STATION_ID,
  ONWARD_RUNS,
  SERVICE_DATE,
} from '../data/corridor';
import type { SubmitObservationInput, TrainState } from '../types';

interface ManualUpdateFormProps {
  loading: boolean;
  latestClockIso: string;
  errorMsg: string | null;
  successMsg: string | null;
  onSubmit: (obs: SubmitObservationInput) => Promise<boolean>;
}

function toIstIso(timeHHMM: string): string {
  return `${SERVICE_DATE}T${timeHHMM}:00+05:30`;
}

function nextMinuteHHMM(iso: string, fallback = '17:50'): string {
  const match = iso.match(/T(\d{2}):(\d{2})/);
  if (!match) return fallback;
  const total = Math.min(23 * 60 + 59, Number(match[1]) * 60 + Number(match[2]) + 1);
  return `${String(Math.floor(total / 60)).padStart(2, '0')}:${String(total % 60).padStart(2, '0')}`;
}

export function ManualUpdateForm({
  loading,
  latestClockIso,
  errorMsg,
  successMsg,
  onSubmit,
}: ManualUpdateFormProps) {
  const [runId, setRunId] = useState(INBOUND_RUNS[0].run_id);
  const [trainState, setTrainState] = useState<TrainState>('estimated');
  const [earliestTime, setEarliestTime] = useState('17:56');
  const [latestTime, setLatestTime] = useState('18:02');
  const [observedAtTime, setObservedAtTime] = useState(() =>
    nextMinuteHHMM(latestClockIso, '17:50'),
  );
  const [platform, setPlatform] = useState<string>('8');

  // Keep default observation time ahead of the clock on fresh trips
  useEffect(() => {
    const suggested = nextMinuteHHMM(latestClockIso, '17:50');
    setObservedAtTime((prev) => (prev < suggested ? suggested : prev));
  }, [latestClockIso]);

  const needsBounds = trainState !== 'cancelled' && trainState !== 'unavailable';
  const isActualPoint = trainState === 'arrived' || trainState === 'departed';

  const handlePresetDelay = () => {
    setRunId(INBOUND_RUNS[0].run_id);
    setTrainState('estimated');
    setObservedAtTime(nextMinuteHHMM(latestClockIso, '17:51'));
    setEarliestTime('17:58');
    setLatestTime('18:04');
    setPlatform('8');
  };

  const handlePresetCancelOriginal = () => {
    setRunId(ONWARD_RUNS[0].run_id);
    setTrainState('cancelled');
    setObservedAtTime(nextMinuteHHMM(latestClockIso, '17:52'));
    setPlatform('3');
  };

  const handlePresetOnwardDelay = () => {
    setRunId(ONWARD_RUNS[0].run_id);
    setTrainState('estimated');
    setObservedAtTime(nextMinuteHHMM(latestClockIso, '17:53'));
    setEarliestTime('18:22');
    setLatestTime('18:25');
    setPlatform('3');
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const timing_bounds = needsBounds
      ? {
          earliest: toIstIso(earliestTime),
          latest: toIstIso(isActualPoint ? earliestTime : latestTime),
        }
      : null;

    const ok = await onSubmit({
      run_id: runId,
      stop_id: INTERCHANGE_STATION_ID,
      observed_at: toIstIso(observedAtTime),
      source: 'manual_rider',
      timing_bounds,
      platform: platform === 'unknown' ? null : platform,
      train_state: trainState,
    });

    if (ok) {
      setObservedAtTime((prev) =>
        nextMinuteHHMM(toIstIso(prev), '17:55'),
      );
    }
  };

  return (
    <form className="route-form" onSubmit={handleSubmit} style={{ gap: 14 }}>
      <div className="preset-strip">
        <span style={{ fontSize: '0.72rem', fontWeight: 600, color: 'var(--ink-muted)' }}>
          Quick scenarios:
        </span>
        <button type="button" className="chip" onClick={handlePresetDelay}>
          Delay WS-101 (P8)
        </button>
        <button type="button" className="chip" onClick={handlePresetOnwardDelay}>
          WS-212 +10m
        </button>
        <button type="button" className="chip" onClick={handlePresetCancelOriginal}>
          Cancel WS-212
        </button>
      </div>

      <div className="grid-2">
        <label className="field">
          <span className="field-label">Service</span>
          <select className="input" value={runId} onChange={(e) => setRunId(e.target.value)}>
            <option value={INBOUND_RUNS[0].run_id}>WS-101 (Inbound)</option>
            {ONWARD_RUNS.map((r) => (
              <option key={r.run_id} value={r.run_id}>
                {r.service_code} ({r.departure})
              </option>
            ))}
          </select>
        </label>

        <label className="field">
          <span className="field-label">Train state</span>
          <select
            className="input"
            value={trainState}
            onChange={(e) => setTrainState(e.target.value as TrainState)}
          >
            <option value="estimated">Estimated</option>
            <option value="arrived">Arrived (actual)</option>
            <option value="departed">Departed (actual)</option>
            <option value="cancelled">Cancelled</option>
            <option value="unavailable">Unavailable</option>
          </select>
        </label>
      </div>

      <div className="grid-2">
        <label className="field">
          <span className="field-label">Observed at (IST)</span>
          <input
            type="time"
            className="input mono"
            value={observedAtTime}
            onChange={(e) => setObservedAtTime(e.target.value)}
            required
          />
        </label>

        <label className="field">
          <span className="field-label">Platform</span>
          <select className="input" value={platform} onChange={(e) => setPlatform(e.target.value)}>
            <option value="2">Platform 2</option>
            <option value="3">Platform 3</option>
            <option value="8">Platform 8</option>
            <option value="unknown">Unknown</option>
          </select>
        </label>
      </div>

      {needsBounds && (
        <div className="grid-2">
          <label className="field">
            <span className="field-label">
              {isActualPoint ? 'Actual time (IST)' : 'Earliest ETA (IST)'}
            </span>
            <input
              type="time"
              className="input mono"
              value={earliestTime}
              onChange={(e) => setEarliestTime(e.target.value)}
              required
            />
          </label>

          {!isActualPoint && (
            <label className="field">
              <span className="field-label">Latest ETA (IST)</span>
              <input
                type="time"
                className="input mono"
                value={latestTime}
                onChange={(e) => setLatestTime(e.target.value)}
                required
              />
            </label>
          )}
        </div>
      )}

      {errorMsg && <div className="callout callout-error">{errorMsg}</div>}
      {successMsg && <div className="callout callout-ok">{successMsg}</div>}

      <button type="submit" className="btn btn-dark btn-full" disabled={loading}>
        {loading ? 'Submitting update…' : 'Apply Observation Update'}
      </button>
    </form>
  );
}
