import { useEffect, useMemo, useState } from 'react';
import {
  fetchLiveFog,
  RAIL_HUB_PRESETS,
  type LiveFogReading,
  type RailHubPreset,
} from '../api/weather';
import { StatusIcon, TrashIcon } from './Icons';
import { formatMargin } from '../utils/time';
import type { DecisionStatus } from '../types';

interface OnwardRow {
  id: string;
  code: string;
  departure: string;
  platform: string;
  cancelled: boolean;
}

function toMin(hhmm: string): number {
  const [h, m] = hhmm.split(':').map(Number);
  if (Number.isNaN(h) || Number.isNaN(m)) return 0;
  return h * 60 + m;
}

function fromMin(total: number): string {
  const wrapped = ((Math.round(total) % 1440) + 1440) % 1440;
  return `${String(Math.floor(wrapped / 60)).padStart(2, '0')}:${String(wrapped % 60).padStart(2, '0')}`;
}

function computeTransferBand(
  fromPlat: string,
  toPlat: string,
  extraWalk: boolean,
  fogExtra: number,
): { min: number; max: number; label: string } {
  const f = fromPlat.trim();
  const t = toPlat.trim();
  let min = 16;
  let max = 24;
  let label = 'Unknown platform';
  if (f && t) {
    if (f === t) {
      min = 6;
      max = 9;
      label = 'Same platform';
    } else if (Math.abs(Number(f) - Number(t)) <= 2) {
      min = 12;
      max = 16;
      label = 'Nearby crossing';
    } else {
      min = 18;
      max = 22;
      label = 'Long FOB crossing';
    }
  }
  const add = (extraWalk ? 5 : 0) + fogExtra;
  return { min: min + add, max: max + add, label };
}

export function CustomJourneyLab() {
  const [selectedHub, setSelectedHub] = useState<RailHubPreset>(RAIL_HUB_PRESETS[0]);
  const [fog, setFog] = useState<LiveFogReading | null>(null);
  const [fogError, setFogError] = useState<string | null>(null);
  const [fogLoading, setFogLoading] = useState(false);

  const [stationName, setStationName] = useState(RAIL_HUB_PRESETS[0].name);
  const [inboundCode, setInboundCode] = useState(RAIL_HUB_PRESETS[0].defaultInbound.code);
  const [etaStart, setEtaStart] = useState(RAIL_HUB_PRESETS[0].defaultInbound.etaStart);
  const [etaEnd, setEtaEnd] = useState(RAIL_HUB_PRESETS[0].defaultInbound.etaEnd);
  const [inboundPlat, setInboundPlat] = useState(RAIL_HUB_PRESETS[0].defaultInbound.platform);
  const [obsAgeMin, setObsAgeMin] = useState(4);
  const [extraWalk, setExtraWalk] = useState(false);
  const [applyFogBuffer, setApplyFogBuffer] = useState(false);
  const [copied, setCopied] = useState(false);

  const [onward, setOnward] = useState<OnwardRow[]>(() =>
    RAIL_HUB_PRESETS[0].defaultOnward.map((r) => ({ ...r, cancelled: false })),
  );

  // Fetch real live visibility from Open-Meteo when hub changes
  useEffect(() => {
    let active = true;
    setFog(null);
    setFogLoading(true);
    setFogError(null);
    fetchLiveFog(selectedHub)
      .then((reading) => {
        if (active) setFog(reading);
      })
      .catch((err) => {
        if (active) setFogError(err instanceof Error ? err.message : 'Weather unavailable');
      })
      .finally(() => {
        if (active) setFogLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selectedHub]);

  const selectHubPreset = (hub: RailHubPreset) => {
    setSelectedHub(hub);
    setStationName(hub.name);
    setInboundCode(hub.defaultInbound.code);
    setEtaStart(hub.defaultInbound.etaStart);
    setEtaEnd(hub.defaultInbound.etaEnd);
    setInboundPlat(hub.defaultInbound.platform);
    setOnward(hub.defaultOnward.map((r) => ({ ...r, cancelled: false })));
  };

  const addOnwardRow = () => {
    const lastDep = onward.length ? toMin(onward[onward.length - 1].departure) : toMin(etaEnd) + 30;
    setOnward((prev) => [
      ...prev,
      {
        id: `row_${Date.now()}`,
        code: `${12400 + prev.length * 7}`,
        departure: fromMin(lastDep + 20),
        platform: inboundPlat || '1',
        cancelled: false,
      },
    ]);
  };

  const updateRow = (id: string, patch: Partial<OnwardRow>) => {
    setOnward((prev) => prev.map((r) => (r.id === id ? { ...r, ...patch } : r)));
  };

  const removeRow = (id: string) => {
    setOnward((prev) => (prev.length > 1 ? prev.filter((r) => r.id !== id) : prev));
  };

  const analysis = useMemo(() => {
    const rawL = toMin(etaStart);
    const rawU = Math.max(rawL, toMin(etaEnd));
    const invalidEta = !etaStart || !etaEnd || toMin(etaEnd) < rawL;
    const isFresh = obsAgeMin <= 10;
    const isStale = obsAgeMin > 10 && obsAgeMin <= 25;
    const isExpired = obsAgeMin > 25;
    const widening = isStale ? 8 : 0;
    const effL = rawL;
    const effU = rawU + widening;
    const fogExtra = applyFogBuffer && fog ? fog.suggestedExtraMin : 0;

    const evaluated = onward
      .map((row) => {
        const dep = toMin(row.departure);
        const band = computeTransferBand(inboundPlat, row.platform, extraWalk, fogExtra);
        const cutoff = dep - band.max;
        if (row.cancelled) {
          return {
            ...row,
            band,
            cutoff,
            readyL: null,
            readyU: null,
            margin: null,
            status: 'likely_miss' as DecisionStatus,
            label: 'Cancelled',
            feasible: false,
          };
        }
        if (isExpired || invalidEta || !row.departure) {
          return {
            ...row,
            band,
            cutoff,
            readyL: null,
            readyU: null,
            margin: null,
            status: 'status_unavailable' as DecisionStatus,
            label: invalidEta || !row.departure ? 'Invalid time' : 'Provisional',
            feasible: false,
          };
        }
        const readyL = effL + band.min;
        const readyU = effU + band.max;
        const margin = dep - readyU;
        let status: DecisionStatus = 'on_track';
        let label = 'Catchable';
        if (margin >= 0) {
          status = 'on_track';
          label = 'Catchable';
        } else if (readyL > dep && isFresh) {
          status = 'likely_miss';
          label = 'Likely miss';
        } else {
          status = 'at_risk';
          label = 'At risk';
        }
        return {
          ...row,
          band,
          cutoff,
          readyL,
          readyU,
          margin,
          status,
          label,
          feasible: margin >= 0,
        };
      })
      .sort((a, b) => a.id === onward[0]?.id ? -1 : b.id === onward[0]?.id ? 1 : toMin(a.departure) - toMin(b.departure));

    const primary = evaluated[0];
    const bestBackup = evaluated.find((r, i) => i > 0 && r.feasible) ?? null;

    return {
      isFresh,
      isStale,
      isExpired,
      widening,
      fogExtra,
      rawL,
      rawU,
      effL,
      effU,
      evaluated,
      primary,
      bestBackup,
    };
  }, [etaStart, etaEnd, inboundPlat, obsAgeMin, extraWalk, applyFogBuffer, fog, onward]);

  const handleCopy = async () => {
    const lines = [
      `RailMargin Transfer Plan · ${stationName}`,
      `Inbound ${inboundCode}: ETA ${fromMin(analysis.effL)}–${fromMin(analysis.effU)} (Plat ${inboundPlat || '?'})`,
      fog
        ? `Live visibility (${fog.city}): ${(fog.visibilityMeters / 1000).toFixed(1)} km · ${fog.fogLabel}`
        : '',
      analysis.primary
        ? `Primary ${analysis.primary.code} (${analysis.primary.departure}): ${analysis.primary.label} · Arrive by ${fromMin(analysis.primary.cutoff)} · Margin ${formatMargin(analysis.primary.margin)}`
        : '',
      analysis.bestBackup
        ? `Recommended backup: ${analysis.bestBackup.code} (${analysis.bestBackup.departure}, Plat ${analysis.bestBackup.platform}) · Arrive by ${fromMin(analysis.bestBackup.cutoff)} · ${formatMargin(analysis.bestBackup.margin)} margin`
        : 'No feasible backup in entered departures.',
      'User-entered same-day schedule; platform and fog buffers are estimates. Ticket and seat availability unverified.',
    ].filter(Boolean);
    try {
      await navigator.clipboard.writeText(lines.join('\n'));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      // ignore clipboard errors
    }
  };

  return (
    <div>
      <div className="planner-header">
        <div className="eyebrow">Any Train · Any Junction · Live Visibility</div>
        <h1 className="planner-title">Your journey, your timings</h1>
        <p className="planner-subtitle">
          Pick a fog-prone Indian rail junction to pull live visibility from Open-Meteo,
          then enter your actual inbound ETA, platform, and onward trains from NTES or
          station boards.
        </p>
      </div>

      {/* Real Junction Presets */}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginBottom: 18 }}>
        {RAIL_HUB_PRESETS.map((hub) => (
          <button
            key={hub.id}
            type="button"
            className={`btn btn-sm ${selectedHub.id === hub.id ? 'btn-primary' : 'btn-outline'}`}
            onClick={() => selectHubPreset(hub)}
          >
            <span className="mono">{hub.code}</span> · {hub.name}
          </button>
        ))}
      </div>

      {/* Live Weather Banner (Real Open-Meteo Data) */}
      <section className="card" style={{ padding: '14px 20px', marginBottom: 20, display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 12 }}>
          <span className={`badge ${fog?.fogLevel === 'dense_fog' ? 'badge-miss' : fog?.fogLevel === 'moderate_fog' ? 'badge-risk' : 'badge-ok'}`}>
            <span className="live-dot" />
            {fogLoading ? 'Fetching live weather…' : fog ? fog.fogLabel : fogError ? 'Weather unavailable' : 'Awaiting weather'}
          </span>
          {fog && (
            <span className="mono" style={{ fontSize: '0.82rem', color: 'var(--ink-secondary)' }}>
              {fog.city}: <strong>{(fog.visibilityMeters / 1000).toFixed(1)} km</strong> visibility ·{' '}
              <strong>{fog.temperatureC}°C</strong> · {fog.humidityPct}% humidity · model time {fog.observedTime.replace('T', ' ')} IST
            </span>
          )}
        </div>
        <label className="extra-check">
          <input
            type="checkbox"
            checked={applyFogBuffer}
            onChange={(e) => setApplyFogBuffer(e.target.checked)}
          />
          <span>Apply experimental fog buffer (optional)</span>
        </label>
      </section>

      <div className="monitor-grid">
        {/* Left: Ranked Results */}
        <div className="stack-md">
          {analysis.primary && (
            <section className={`card hero-status hero-accent-${analysis.primary.status}`}>
              <div className="hero-status-top">
                <div className="cutoff-display">
                  <span className="eyebrow">Arrive at {stationName} by</span>
                  <div className="cutoff-time tabular">{fromMin(analysis.primary.cutoff)}</div>
                  <div className="cutoff-caption">
                    For <strong>{analysis.primary.code}</strong> at{' '}
                    <span className="mono">{analysis.primary.departure}</span> · Plat{' '}
                    {analysis.primary.platform || '?'}
                  </div>
                </div>
                <div className="status-summary">
                  <div className="status-badges-row">
                    <span
                      className={`badge ${
                        analysis.primary.status === 'on_track'
                          ? 'badge-ok'
                          : analysis.primary.status === 'at_risk'
                            ? 'badge-risk'
                            : analysis.primary.status === 'likely_miss'
                              ? 'badge-miss'
                              : 'badge-neutral'
                      }`}
                    >
                      <StatusIcon status={analysis.primary.status} size={14} />
                      {analysis.primary.label}
                    </span>
                    <span className="badge badge-neutral mono">
                      Margin {formatMargin(analysis.primary.margin)}
                    </span>
                  </div>
                  <h2 className="action-headline">
                    {analysis.primary.feasible
                      ? `Stay on ${analysis.primary.code} — you clear the check.`
                      : analysis.bestBackup
                        ? `Switch to ${analysis.bestBackup.code} (${analysis.bestBackup.departure})`
                        : 'No feasible backup found in your list.'}
                  </h2>
                  <p className="action-desc">
                    Inbound {inboundCode} effective ETA{' '}
                    <strong className="mono">
                      {fromMin(analysis.effL)}–{fromMin(analysis.effU)}
                    </strong>
                    {analysis.widening > 0 ? ` (+${analysis.widening}m stale widening)` : ''} ·
                    Transfer band{' '}
                    <strong className="mono">
                      {analysis.primary.band.min}–{analysis.primary.band.max} min
                    </strong>
                    {analysis.fogExtra > 0 ? ` (includes +${analysis.fogExtra}m fog buffer)` : ''}.
                  </p>
                </div>
              </div>
            </section>
          )}

          {/* Editable Onward Departures Table */}
          <section className="card" style={{ overflow: 'hidden' }}>
            <div className="card-pad" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, paddingBottom: 14, flexWrap: 'wrap' }}>
              <div>
                <div className="eyebrow">Editable Onward Trains</div>
                <h3 style={{ margin: '2px 0 0', fontFamily: 'var(--font-display)', fontSize: '1.08rem' }}>
                  Entered departure comparison
                </h3>
              </div>
              <div style={{ display: 'flex', gap: 8 }}>
                <button type="button" className="btn btn-outline btn-sm" onClick={handleCopy}>
                  {copied ? 'Copied!' : 'Copy plan'}
                </button>
                <button type="button" className="btn btn-primary btn-sm" onClick={addOnwardRow}>
                  + Add backup
                </button>
              </div>
            </div>

            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Train # (first row = original)</th>
                    <th>Departs</th>
                    <th>Plat</th>
                    <th>Arrive By</th>
                    <th>Margin</th>
                    <th>Status</th>
                    <th>Cancel</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {analysis.evaluated.map((row) => (
                    <tr
                      key={row.id}
                      className={
                        analysis.bestBackup?.id === row.id
                          ? 'row-rec'
                          : row.cancelled
                            ? 'row-withdrawn'
                            : ''
                      }
                    >
                      <td>
                        <input
                          className="input mono"
                          style={{ width: 92, padding: '6px 8px', fontSize: '0.82rem' }}
                          value={row.code}
                          onChange={(e) => updateRow(row.id, { code: e.target.value })}
                        />
                      </td>
                      <td>
                        <input
                          type="time"
                          className="input mono"
                          style={{ width: 108, padding: '6px 8px', fontSize: '0.82rem' }}
                          value={row.departure}
                          onChange={(e) => updateRow(row.id, { departure: e.target.value })}
                        />
                      </td>
                      <td>
                        <input
                          className="input mono"
                          style={{ width: 54, padding: '6px 8px', fontSize: '0.82rem' }}
                          value={row.platform}
                          placeholder="?"
                          onChange={(e) => updateRow(row.id, { platform: e.target.value })}
                        />
                      </td>
                      <td className="mono">{fromMin(row.cutoff)}</td>
                      <td
                        className="mono"
                        style={{
                          fontWeight: 700,
                          color:
                            row.margin === null
                              ? 'var(--ink-muted)'
                              : row.margin >= 0
                                ? 'var(--ok-ink)'
                                : 'var(--miss-ink)',
                        }}
                      >
                        {formatMargin(row.margin)}
                      </td>
                      <td>
                        <span
                          className={`badge ${
                            row.status === 'on_track'
                              ? 'badge-ok'
                              : row.status === 'at_risk'
                                ? 'badge-risk'
                                : row.status === 'likely_miss'
                                  ? 'badge-miss'
                                  : 'badge-neutral'
                          }`}
                        >
                          {analysis.bestBackup?.id === row.id ? 'Best Plan B' : row.label}
                        </span>
                      </td>
                      <td>
                        <input
                          type="checkbox"
                          checked={row.cancelled}
                          onChange={(e) => updateRow(row.id, { cancelled: e.target.checked })}
                        />
                      </td>
                      <td>
                        <button
                          type="button"
                          className="btn-icon"
                          onClick={() => removeRow(row.id)}
                          title="Remove train"
                        >
                          <TrashIcon size={14} />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </div>

        {/* Right: Inbound Status Input */}
        <div className="stack-md">
          <section className="card card-pad">
            <div className="eyebrow">Inbound Train Inputs</div>
            <h3 style={{ margin: '4px 0 14px', fontFamily: 'var(--font-display)', fontSize: '1.08rem' }}>
              Your current train status
            </h3>

            <div className="route-form" style={{ gap: 14 }}>
              <label className="field">
                <span className="field-label">Interchange station name</span>
                <input
                  className="input"
                  value={stationName}
                  onChange={(e) => setStationName(e.target.value)}
                />
              </label>

              <div className="grid-2">
                <label className="field">
                  <span className="field-label">Inbound train #</span>
                  <input
                    className="input mono"
                    value={inboundCode}
                    onChange={(e) => setInboundCode(e.target.value)}
                  />
                </label>
                <label className="field">
                  <span className="field-label">Arrival platform</span>
                  <input
                    className="input mono"
                    value={inboundPlat}
                    placeholder="leave blank if unknown"
                    onChange={(e) => setInboundPlat(e.target.value)}
                  />
                </label>
              </div>

              <div className="grid-2">
                <label className="field">
                  <span className="field-label">Earliest ETA (IST)</span>
                  <input
                    type="time"
                    className="input mono"
                    value={etaStart}
                    onChange={(e) => setEtaStart(e.target.value)}
                  />
                </label>
                <label className="field">
                  <span className="field-label">Latest ETA (IST)</span>
                  <input
                    type="time"
                    className="input mono"
                    value={etaEnd}
                    onChange={(e) => setEtaEnd(e.target.value)}
                  />
                </label>
              </div>

              <div className="slider-field">
                <div className="slider-head">
                  <span>Minutes since last live update</span>
                  <strong className="mono">
                    {obsAgeMin} min{' '}
                    {obsAgeMin > 25 ? '(expired)' : obsAgeMin > 10 ? '(+8m widen)' : '(fresh)'}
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

              <label className="extra-check">
                <input
                  type="checkbox"
                  checked={extraWalk}
                  onChange={(e) => setExtraWalk(e.target.checked)}
                />
                <span>Need +5 min extra walking / luggage time</span>
              </label>
            </div>
          </section>

          <section className="card card-pad" style={{ fontSize: '0.82rem', color: 'var(--ink-muted)', lineHeight: 1.55 }}>
            <strong style={{ color: 'var(--ink)' }}>Data honesty note:</strong> Current modeled visibility,
            temperature, and humidity are fetched from{' '}
            <span className="mono">api.open-meteo.com</span>. Train numbers and departure times
            in hub presets are editable templates (enter live times from NTES or station boards;
            RailMargin does not claim an unauthorized CRIS live feed). Crossing bands and the optional fog buffer are unvalidated heuristics, not station-specific walking measurements. The calculator assumes same-day departures.
          </section>
        </div>
      </div>
    </div>
  );
}
