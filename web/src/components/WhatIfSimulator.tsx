import { useMemo, useState } from 'react';
import { ONWARD_RUNS } from '../data/corridor';
import type { DecisionStatus } from '../types';
import { formatMargin } from '../utils/time';

interface WhatIfSimulatorProps {
  originalRunId: string;
}

const BASE_ETA_MIN_L = 17 * 60 + 48; // 17:48
const BASE_ETA_MIN_U = 17 * 60 + 52; // 17:52

function hhmm(totalMinutes: number): string {
  const clamped = Math.max(0, Math.min(23 * 60 + 59, Math.round(totalMinutes)));
  const h = String(Math.floor(clamped / 60)).padStart(2, '0');
  const m = String(clamped % 60).padStart(2, '0');
  return `${h}:${m}`;
}

function bandForPlatform(
  plat: string | null,
  extraTime: boolean,
): { min: number; max: number; label: string } {
  let min = 16;
  let max = 24;
  let label = 'Unknown fallback';
  if (plat === '3') {
    min = 6;
    max = 9;
    label = 'Same platform';
  } else if (plat === '2') {
    min = 12;
    max = 16;
    label = 'Nearby crossing';
  } else if (plat === '8') {
    min = 18;
    max = 22;
    label = 'Long crossing (FOB)';
  }
  if (extraTime) {
    min += 5;
    max += 5;
  }
  return { min, max, label };
}

export function WhatIfSimulator({
  originalRunId,
}: WhatIfSimulatorProps) {
  const [delayMin, setDelayMin] = useState(4);
  const [obsAgeMin, setObsAgeMin] = useState(12);
  const [platform, setPlatform] = useState<string>('2');
  const [extraTime, setExtraTime] = useState(false);

  const sim = useMemo(() => {
    const rawL = BASE_ETA_MIN_L + delayMin;
    const rawU = BASE_ETA_MIN_U + delayMin;
    const band = bandForPlatform(platform === 'unknown' ? null : platform, extraTime);

    const isFresh = obsAgeMin <= 10;
    const isStale = obsAgeMin > 10 && obsAgeMin <= 25;
    const widening = isStale ? 8 : 0;

    const origMeta = ONWARD_RUNS.find((r) => r.run_id === originalRunId) ?? ONWARD_RUNS[0];
    const [oh, om] = origMeta.departure.split(':').map(Number);
    const origDepMin = oh * 60 + om;
    const cutoffMin = origDepMin - band.max;

    if (!isFresh && !isStale) {
      return {
        status: 'status_unavailable' as DecisionStatus,
        label: 'Status unavailable',
        rawL,
        rawU,
        effL: null,
        effU: null,
        readyL: null,
        readyU: null,
        widening: 0,
        band,
        origMeta,
        cutoffMin,
        margin: null,
        recommended: ONWARD_RUNS.find((r) => r.run_id !== originalRunId) ?? null,
        recMargin: null,
      };
    }

    const effL = rawL;
    const effU = rawU + widening;
    const readyL = effL + band.min;
    const readyU = effU + band.max;
    const margin = origDepMin - readyU;

    let status: DecisionStatus = 'on_track';
    let label = 'On track';
    if (readyU <= origDepMin) {
      status = 'on_track';
      label = 'On track';
    } else if (readyL > origDepMin && isFresh) {
      status = 'likely_miss';
      label = 'Likely miss';
    } else {
      status = 'at_risk';
      label = 'At risk';
    }

    const rec =
      ONWARD_RUNS.find((r) => {
        if (r.run_id === originalRunId) return false;
        const [rh, rm] = r.departure.split(':').map(Number);
        return rh * 60 + rm >= readyU;
      }) ?? null;

    const recMargin = rec
      ? Number(rec.departure.split(':')[0]) * 60 +
        Number(rec.departure.split(':')[1]) -
        readyU
      : null;

    return {
      status,
      label,
      rawL,
      rawU,
      effL,
      effU,
      readyL,
      readyU,
      widening,
      band,
      origMeta,
      cutoffMin,
      margin,
      recommended: rec,
      recMargin,
    };
  }, [delayMin, obsAgeMin, platform, extraTime, originalRunId]);

  const badgeCls =
    sim.status === 'on_track'
      ? 'badge-ok'
      : sim.status === 'at_risk'
        ? 'badge-risk'
        : sim.status === 'likely_miss'
          ? 'badge-miss'
          : 'badge-neutral';

  return (
    <div className="whatif-wrap">
      <div className="whatif-result">
        <div>
          <span className={`badge ${badgeCls}`}>{sim.label}</span>
          <div className="whatif-cutoff mono">
            Arrive by {hhmm(sim.cutoffMin)} · {formatMargin(sim.margin)}
          </div>
        </div>
        <div className="whatif-rec">
          <span className="kpi-label">Recommended</span>
          <strong className="mono">
            {sim.recommended
              ? `${sim.recommended.service_code} (${sim.recMargin !== null ? formatMargin(sim.recMargin) : 'provisional'})`
              : 'None'}
          </strong>
        </div>
      </div>

      <div className="whatif-sliders">
        <div className="slider-field">
          <div className="slider-head">
            <span>Inbound delay</span>
            <strong className="mono">
              {delayMin >= 0 ? `+${delayMin}` : delayMin} min ({hhmm(sim.rawL)}–{hhmm(sim.rawU)})
            </strong>
          </div>
          <input
            type="range"
            min={-6}
            max={35}
            step={1}
            value={delayMin}
            onChange={(e) => setDelayMin(Number(e.target.value))}
          />
        </div>

        <div className="slider-field">
          <div className="slider-head">
            <span>Observation age (silence)</span>
            <strong className="mono">
              {obsAgeMin} min {sim.widening > 0 ? '(+8m widen)' : obsAgeMin > 25 ? '(expired)' : '(fresh)'}
            </strong>
          </div>
          <input
            type="range"
            min={0}
            max={30}
            step={1}
            value={obsAgeMin}
            onChange={(e) => setObsAgeMin(Number(e.target.value))}
          />
        </div>

        <div className="whatif-options">
          <div className="plat-pills" role="group" aria-label="Inbound platform">
            {['3', '2', '8', 'unknown'].map((p) => (
              <button
                key={p}
                type="button"
                className={`chip ${platform === p ? 'chip-active' : ''}`}
                onClick={() => setPlatform(p)}
              >
                {p === 'unknown' ? 'Plat ?' : `Plat ${p}`}
              </button>
            ))}
          </div>

          <label className="extra-check">
            <input
              type="checkbox"
              checked={extraTime}
              onChange={(e) => setExtraTime(e.target.checked)}
            />
            <span>+5m walk</span>
          </label>
        </div>
      </div>

      <div className="whatif-meta mono">
        {sim.readyL !== null && sim.readyU !== null
          ? `Band ${sim.band.min}–${sim.band.max}m (${sim.band.label}) · Ready ${hhmm(sim.readyL)}–${hhmm(sim.readyU)}`
          : `Expired (>25m silence) · Provisional options only`}
      </div>

      <p className="kpi-sub">Independent corridor stress test. Use Update to submit a real observation to the selected engine.</p>
    </div>
  );
}
