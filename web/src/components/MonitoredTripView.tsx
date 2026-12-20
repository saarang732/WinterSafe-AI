import { useEffect, useMemo, useState } from 'react';
import { getApiTraces } from '../api/client';
import { downloadJson } from '../utils/download';
import { ONWARD_RUNS, REPLAY_STEP_LABELS } from '../data/corridor';
import type {
  AlertPayload,
  ApiSourceMode,
  SubmitObservationInput,
  TripResponse,
} from '../types';
import {
  formatBasis,
  formatFreshnessLabel,
  formatIstTime,
  formatMargin,
  formatTimeRange,
  formatTransferCategory,
  toMinutesOfDay,
} from '../utils/time';
import {
  ArrowRightIcon,
  BellIcon,
  PauseIcon,
  PlayIcon,
  RotateIcon,
  StatusIcon,
} from './Icons';
import { ManualUpdateForm } from './ManualUpdateForm';
import { StationTransferMap } from './StationTransferMap';
import { SystemTracePanel } from './SystemTracePanel';
import { WhatIfSimulator } from './WhatIfSimulator';

interface MonitoredTripViewProps {
  trip: TripResponse;
  apiSource: ApiSourceMode;
  alertHistory: AlertPayload[];
  loading: boolean;
  obsError: string | null;
  obsSuccess: string | null;
  onJumpToStep: (targetStep: number) => void;
  onRestartReplay: () => void;
  onSubmitObservation: (obs: SubmitObservationInput) => Promise<boolean>;
  onResetTrip: () => void;
}

const STEP_CLOCKS = ['17:35', '17:46', '17:47', '17:49'];

function formatMinAsHHMM(minutes: number): string {
  const clamped = Math.max(0, Math.min(24 * 60 - 1, Math.round(minutes)));
  const hh = String(Math.floor(clamped / 60)).padStart(2, '0');
  const mm = String(clamped % 60).padStart(2, '0');
  return `${hh}:${mm}`;
}

export function MonitoredTripView({
  trip,
  apiSource,
  alertHistory,
  loading,
  obsError,
  obsSuccess,
  onJumpToStep,
  onRestartReplay,
  onSubmitObservation,
  onResetTrip,
}: MonitoredTripViewProps) {
  const [showExtraPreview, setShowExtraPreview] = useState(false);
  const [sideTab, setSideTab] = useState<'whatif' | 'update' | 'alerts' | 'trace'>(
    trip.mode === 'manual' ? 'update' : 'whatif',
  );
  const [copiedBrief, setCopiedBrief] = useState(false);
  const [autoPlay, setAutoPlay] = useState(false);
  const [history, setHistory] = useState<TripResponse[]>([]);
  useEffect(() => {
    const safe = structuredClone(trip);
    delete safe.trip_token;
    setHistory(previous => {
      const sameTrip = previous.filter(item => item.trip_id === safe.trip_id);
      return [...sameTrip.filter(item => item.decision.evaluated_at !== safe.decision.evaluated_at), safe]
        .sort((a, b) => a.decision.evaluated_at.localeCompare(b.decision.evaluated_at)).slice(-40);
    });
  }, [trip]);


  const { decision, replay_state: replay } = trip;
  const isReplayMode = trip.mode === 'replay' || trip.mode === 'operator_replay';
  const atFinalStep = replay.step_index >= replay.total_steps - 1;

  // Auto-advance timer when user clicks Play
  useEffect(() => {
    if (!autoPlay || !isReplayMode || atFinalStep || loading) {
      if (atFinalStep && autoPlay) setAutoPlay(false);
      return;
    }
    const timer = window.setTimeout(() => {
      onJumpToStep(replay.step_index + 1);
    }, 2400);
    return () => window.clearTimeout(timer);
  }, [autoPlay, isReplayMode, atFinalStep, loading, replay.step_index, onJumpToStep]);

  const readyStartMin = toMinutesOfDay(decision.ready_window.earliest);
  const readyEndMin = toMinutesOfDay(decision.ready_window.latest);
  const wideningMin = decision.freshness.widening_applied_minutes;
  const rawReadyEndMin =
    readyEndMin !== null && wideningMin > 0 ? readyEndMin - wideningMin : readyEndMin;

  const recRunId = decision.recommended_candidate?.run_id ?? null;
  const withdrawnRunId = decision.withdrawn_candidate?.run_id ?? null;

  // Build comparison board rows using live decision data where available
  const boardRows = useMemo(() => {
    return ONWARD_RUNS.map((svc) => {
      const isOriginal = svc.run_id === decision.original_service.run_id;
      const isRec = svc.run_id === recRunId;
      const isWithdrawn = svc.run_id === withdrawnRunId;

      const liveDepartureIso = isOriginal
        ? decision.original_service.departure_window.earliest ||
          decision.original_service.departure_scheduled
        : isRec && decision.recommended_candidate
          ? decision.recommended_candidate.departure_window.earliest ||
            decision.recommended_candidate.departure_scheduled
          : `2026-12-20T${svc.departure}:00+05:30`;

      const livePlatform = isOriginal
        ? decision.original_service.platform ?? svc.platform
        : isRec && decision.recommended_candidate
          ? decision.recommended_candidate.platform ?? svc.platform
          : svc.platform;

      const liveState = isOriginal
        ? decision.original_service.train_state
        : isRec && decision.recommended_candidate
          ? decision.recommended_candidate.train_state
          : 'estimated';

      const depMin = toMinutesOfDay(liveDepartureIso);
      const depDisplay = formatIstTime(liveDepartureIso);

      const cutoffText = isOriginal
        ? decision.original_service.arrival_cutoff
          ? formatIstTime(decision.original_service.arrival_cutoff)
          : '—'
        : isRec && decision.recommended_candidate?.arrival_cutoff
          ? formatIstTime(decision.recommended_candidate.arrival_cutoff)
          : '—';

      let margin: number | null = null;
      if (isOriginal) {
        margin = decision.original_service.margin_minutes;
      } else if (isRec && decision.recommended_candidate) {
        margin = decision.recommended_candidate.margin_minutes;
      } else if (isWithdrawn && decision.withdrawn_candidate) {
        margin = decision.withdrawn_candidate.new_margin_minutes;
      }

      let roleLabel = 'Scheduled only';
      let roleClass = 'badge-neutral';
      if (isWithdrawn) {
        roleLabel = 'Withdrawn';
        roleClass = 'badge-miss';
      } else if (isRec) {
        roleLabel = decision.recommended_candidate?.is_provisional
          ? 'Provisional'
          : 'Plan B';
        roleClass = decision.recommended_candidate?.is_provisional
          ? 'badge-risk'
          : 'badge-ok';
      } else if (isOriginal) {
        if (liveState === 'cancelled') {
          roleLabel = 'Cancelled';
          roleClass = 'badge-miss';
        } else if (decision.status === 'on_track') {
          roleLabel = 'Original · OK';
          roleClass = 'badge-ok';
        } else if (decision.status === 'at_risk') {
          roleLabel = 'Original · Risk';
          roleClass = 'badge-risk';
        } else if (decision.status === 'likely_miss') {
          roleLabel = 'Original · Miss';
          roleClass = 'badge-miss';
        } else {
          roleLabel = 'Original';
          roleClass = 'badge-neutral';
        }
      }

      return {
        ...svc,
        depMin,
        depDisplay,
        livePlatform,
        liveState,
        isOriginal,
        isRec,
        isWithdrawn,
        cutoffText,
        margin,
        roleLabel,
        roleClass,
      };
    });
  }, [decision, recRunId, withdrawnRunId, readyEndMin]);

  // Dynamic timeline axis bounds (never clips custom manual observations)
  const { axisStart, axisEnd, ticks } = useMemo(() => {
    const points: number[] = [];
    if (readyStartMin !== null) points.push(readyStartMin);
    if (readyEndMin !== null) points.push(readyEndMin);
    for (const row of boardRows) {
      if (row.depMin !== null) points.push(row.depMin);
    }
    const minPt = points.length ? Math.min(...points) : 17 * 60 + 50;
    const maxPt = points.length ? Math.max(...points) : 18 * 60 + 45;
    const start = Math.floor((minPt - 8) / 5) * 5;
    const end = Math.ceil((maxPt + 8) / 5) * 5;
    const safeEnd = Math.max(start + 30, end);
    const step = (safeEnd - start) / 4;
    return {
      axisStart: start,
      axisEnd: safeEnd,
      ticks: [start, start + step, start + step * 2, start + step * 3, safeEnd],
    };
  }, [readyStartMin, readyEndMin, boardRows]);

  const pct = (minutes: number): number => {
    const ratio = (minutes - axisStart) / (axisEnd - axisStart);
    return Math.max(0, Math.min(1, ratio)) * 100;
  };

  const statusBadgeClass =
    decision.status === 'on_track'
      ? 'badge-ok'
      : decision.status === 'at_risk'
        ? 'badge-risk'
        : decision.status === 'likely_miss'
          ? 'badge-miss'
          : 'badge-neutral';

  const freshnessClass =
    decision.freshness.state === 'fresh'
      ? 'badge-ok'
      : decision.freshness.state === 'stale'
        ? 'badge-risk'
        : 'badge-neutral';

  const rawChangedByStale = wideningMin > 0 && decision.inbound.eta_raw;

  const handleCopyBrief = async () => {
    const lines = [
      `RailMargin Fog Mode · ${decision.status_label.toUpperCase()}`,
      `Route: ${decision.inbound.service_code} → ${trip.interchange_station.name} → ${trip.destination_station.name}`,
      `Original: ${decision.original_service.service_code} (${formatIstTime(decision.original_service.departure_scheduled)}) · Arrive by ${decision.original_service.arrival_cutoff ? formatIstTime(decision.original_service.arrival_cutoff) : '—'} · Margin ${formatMargin(decision.original_service.margin_minutes)}`,
      `Transfer: P${decision.transfer_band.inbound_platform ?? '?'} → P${decision.transfer_band.onward_platform ?? '?'} (${decision.transfer_band.min_minutes}–${decision.transfer_band.max_minutes} min)`,
    ];
    if (decision.withdrawn_candidate) {
      lines.push(
        `Withdrawn: ${decision.withdrawn_candidate.service_code} (${formatMargin(decision.withdrawn_candidate.previous_margin_minutes)} → ${formatMargin(decision.withdrawn_candidate.new_margin_minutes)})`,
      );
    }
    if (decision.recommended_candidate) {
      lines.push(
        `Plan B: ${decision.recommended_candidate.service_code} (${formatIstTime(decision.recommended_candidate.departure_scheduled)}) · Arrive by ${decision.recommended_candidate.arrival_cutoff ? formatIstTime(decision.recommended_candidate.arrival_cutoff) : '—'} · ${formatMargin(decision.recommended_candidate.margin_minutes)} margin`,
      );
    }
    lines.push('Synthetic corridor replay; ticket and seat availability unverified.');
    try {
      await navigator.clipboard.writeText(lines.join('\n'));
      setCopiedBrief(true);
      window.setTimeout(() => setCopiedBrief(false), 2000);
    } catch {
      // Ignore clipboard permission errors
    }
  };

  return (
    <div>
      {/* Clean Journey Header */}
      <div className="monitor-header">
        <div>
          <div className="eyebrow">
            Active Trip · {apiSource === 'aws' ? 'AWS engine · synthetic data' : apiSource === 'local' ? 'Local API' : 'Offline Preview'}
          </div>
          <h1 className="journey-title">
            {decision.inbound.service_code} → {trip.interchange_station.name} →{' '}
            {trip.destination_station.name}
          </h1>
          <div className="journey-meta">
            <span className="mono">
              Evaluated {formatIstTime(decision.evaluated_at)} IST
            </span>
            <span>·</span>
            <span>
              {trip.transfer_preference === 'extra_time'
                ? 'Extra walking time (+5m)'
                : 'Standard transfer pace'}
            </span>
            <span>·</span>
            <span className="mono">ID: {trip.trip_id.slice(0, 14)}</span>
          </div>
        </div>

        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button type="button" className="btn btn-outline btn-sm" onClick={() => downloadJson('railmargin-decision-audit.json', {
            is_synthetic: true, engine_source: apiSource, exported_at: new Date().toISOString(),
            decisions: history, alerts: alertHistory, api_traces: getApiTraces(),
            caveat: 'Browser-session observations only. Ticket and seat availability unverified.'
          })}>Export decision audit</button>
          <button type="button" className="btn btn-outline btn-sm" onClick={handleCopyBrief}>
            {copiedBrief ? 'Copied brief!' : 'Copy alert brief'}
          </button>
          <button type="button" className="btn btn-outline btn-sm" onClick={onResetTrip}>
            Change journey
          </button>
        </div>
      </div>

      {/* Interactive Scenario Scrubber (only in simulation mode) */}
      {isReplayMode && (
        <section className="card scrubber-card" aria-label="Disruption timeline scrubber">
          <div className="scrubber-steps">
            {STEP_CLOCKS.map((clock, idx) => (
              <button
                key={clock}
                type="button"
                disabled={loading}
                className={`scrubber-step ${
                  idx < replay.step_index
                    ? 'done'
                    : idx === replay.step_index
                      ? 'active'
                      : ''
                }`}
                onClick={() => {
                  setAutoPlay(false);
                  onJumpToStep(idx);
                }}
              >
                <div className="scrubber-time">{clock} IST</div>
                <div className="scrubber-name">
                  {REPLAY_STEP_LABELS[idx]?.split('·')[1]?.trim() ?? `Step ${idx + 1}`}
                </div>
              </button>
            ))}
          </div>

          <div className="scrubber-controls">
            {!atFinalStep ? (
              <>
                <button
                  type="button"
                  className="btn btn-outline btn-sm"
                  onClick={() => setAutoPlay((p) => !p)}
                  disabled={loading}
                >
                  {autoPlay ? <PauseIcon size={13} /> : <PlayIcon size={13} />}
                  <span>{autoPlay ? 'Pause' : 'Play'}</span>
                </button>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={() => {
                    setAutoPlay(false);
                    onJumpToStep(replay.step_index + 1);
                  }}
                  disabled={loading}
                >
                  <span>Next</span>
                  <ArrowRightIcon size={14} />
                </button>
              </>
            ) : (
              <button
                type="button"
                className="btn btn-outline btn-sm"
                onClick={() => {
                  setAutoPlay(false);
                  onRestartReplay();
                }}
                disabled={loading}
              >
                <RotateIcon size={13} />
                <span>Restart</span>
              </button>
            )}
          </div>
        </section>
      )}

      {/* Main Responsive Workspace Grid */}
      <div className="monitor-grid">
        {/* LEFT: Primary Decision & Visualization */}
        <div className="stack-md">
          <section className={`card hero-status hero-accent-${decision.status}`}>
            <div className="hero-status-top">
              <div className="cutoff-display">
                <span className="eyebrow">Arrive at {trip.interchange_station.name} by</span>
                <div className="cutoff-time tabular">
                  {decision.original_service.arrival_cutoff
                    ? formatIstTime(decision.original_service.arrival_cutoff)
                    : '—'}
                </div>
                <span className="cutoff-caption">
                  For <strong>{decision.original_service.service_code}</strong> departing{' '}
                  <span className="mono">
                    {formatIstTime(
                      decision.original_service.departure_window.earliest ||
                        decision.original_service.departure_scheduled,
                    )}
                  </span>{' '}
                  · Platform {decision.original_service.platform ?? '?'}
                </span>
              </div>

              <div className="status-summary">
                <div className="status-badges-row">
                  <span className={`badge ${statusBadgeClass}`}>
                    <StatusIcon status={decision.status} size={14} />
                    {decision.status_label}
                  </span>
                  {decision.original_service.train_state === 'cancelled' && (
                    <span className="badge badge-miss">Original Cancelled</span>
                  )}
                  <span className={`badge ${freshnessClass}`}>
                    {formatFreshnessLabel(
                      decision.freshness.state,
                      decision.freshness.age_minutes,
                      decision.freshness.widening_applied_minutes,
                    )}
                  </span>
                </div>

                <h2 className="action-headline">{decision.next_action}</h2>
                <p className="action-desc">{decision.reason}</p>
              </div>
            </div>

            <div className="kpi-grid">
              <div className="kpi-cell">
                <div className="kpi-label">Inbound ETA</div>
                <div className="kpi-value">
                  {decision.inbound.eta_effective
                    ? formatTimeRange(
                        decision.inbound.eta_effective.earliest,
                        decision.inbound.eta_effective.latest,
                      )
                    : 'Unavailable'}
                </div>
                <div className="kpi-sub">
                  {rawChangedByStale && decision.inbound.eta_raw
                    ? `Raw ${formatTimeRange(
                        decision.inbound.eta_raw.earliest,
                        decision.inbound.eta_raw.latest,
                      )} + ${wideningMin}m`
                    : decision.freshness.observed_at
                      ? `Observed ${formatIstTime(decision.freshness.observed_at)}`
                      : 'No observation'}
                </div>
              </div>

              <div className="kpi-cell">
                <div className="kpi-label">Transfer Band</div>
                <div className="kpi-value">
                  {decision.transfer_band.min_minutes}–{decision.transfer_band.max_minutes}m
                </div>
                <div className="kpi-sub">
                  {decision.transfer_band.inbound_platform
                    ? `P${decision.transfer_band.inbound_platform}`
                    : 'P?'}{' '}
                  →{' '}
                  {decision.transfer_band.onward_platform
                    ? `P${decision.transfer_band.onward_platform}`
                    : 'P?'}{' '}
                  · {formatTransferCategory(decision.transfer_band)}
                </div>
              </div>

              <div className="kpi-cell">
                <div className="kpi-label">Ready-to-Board</div>
                <div className="kpi-value">
                  {formatTimeRange(
                    decision.ready_window.earliest,
                    decision.ready_window.latest,
                  )}
                </div>
                <div className="kpi-sub">Includes boarding buffer</div>
              </div>

              <div className="kpi-cell">
                <div className="kpi-label">Connection Margin</div>
                <div
                  className="kpi-value"
                  style={{
                    color:
                      decision.original_service.margin_minutes === null
                        ? 'var(--ink-muted)'
                        : decision.original_service.margin_minutes >= 0
                          ? 'var(--ok-ink)'
                          : 'var(--miss-ink)',
                  }}
                >
                  {formatMargin(decision.original_service.margin_minutes)}
                </div>
                <div className="kpi-sub">
                  {formatBasis(decision.original_service.departure_basis)}
                </div>
              </div>
            </div>
            {decision.status !== 'on_track' && decision.recommended_candidate && (
              <div className="rider-action">
                <div><span className="eyebrow">{decision.recommended_candidate.is_provisional ? 'Provisional alternative' : 'Prepare for this alternative'}</span>
                <strong>{decision.recommended_candidate.service_code} · {formatIstTime(decision.recommended_candidate.departure_scheduled)}</strong></div>
                <div><span className="eyebrow">Arrive by</span><strong>{formatIstTime(decision.recommended_candidate.arrival_cutoff)}</strong></div>
                <div><span className="eyebrow">Margin</span><strong>{formatMargin(decision.recommended_candidate.margin_minutes)}</strong></div>
              </div>
            )}
          </section>

          <section className="comparison-strip" aria-label="Point ETA versus uncertainty-aware decision">
            <div>
              <span className="eyebrow">Point-ETA baseline</span>
              {(() => {
                const lo = decision.inbound.eta_raw?.earliest;
                const hi = decision.inbound.eta_raw?.latest;
                const dep = decision.original_service.departure_window.earliest;
                const margin = lo && hi && dep && decision.original_service.train_state !== 'cancelled'
                  ? (Date.parse(dep) - (Date.parse(lo) + Date.parse(hi)) / 2) / 60000 - 10 : null;
                return <><strong>{formatMargin(margin)}</strong><span>Raw midpoint + fixed 10 min walk</span></>;
              })()}
            </div>
            <div>
              <span className="eyebrow">RailMargin conservative margin</span>
              <strong className={decision.original_service.margin_minutes !== null && decision.original_service.margin_minutes < 0 ? 'risk-text' : ''}>{formatMargin(decision.original_service.margin_minutes)}</strong>
              <span>Latest ETA + longest estimated crossing</span>
            </div>
          </section>
          {/* Dynamic Readiness Window Timeline */}
          <section className="card timeline-card">
            <div className="timeline-head">
              <div>
                <div className="eyebrow">Transfer Feasibility Window</div>
                <div style={{ fontSize: '0.84rem', color: 'var(--ink-muted)', marginTop: 2 }}>
                  Your boarding-ready interval compared against onward departures
                </div>
              </div>
              <div className="legend">
                <span className="legend-item">
                  <i className="legend-swatch" style={{ background: 'var(--ok)' }} />
                  Ready window
                </span>
                <span className="legend-item">
                  <i className="legend-swatch" style={{ background: '#f59e0b' }} />
                  Overdue widening
                </span>
              </div>
            </div>

            <div className="axis-container">
              <div className="axis-track">
                {readyStartMin !== null && rawReadyEndMin !== null && (
                  <div
                    className="ready-segment"
                    style={{
                      left: `${pct(readyStartMin)}%`,
                      width: `${Math.max(2.5, pct(rawReadyEndMin) - pct(readyStartMin))}%`,
                    }}
                    title={`Ready ${formatTimeRange(
                      decision.ready_window.earliest,
                      decision.ready_window.latest,
                    )}`}
                  />
                )}
                {wideningMin > 0 && rawReadyEndMin !== null && readyEndMin !== null && (
                  <div
                    className="widen-segment"
                    style={{
                      left: `${pct(rawReadyEndMin)}%`,
                      width: `${Math.max(2, pct(readyEndMin) - pct(rawReadyEndMin))}%`,
                    }}
                    title={`+${wideningMin}m staleness widening`}
                  />
                )}

                {boardRows.map((row, idx) => {
                  if (row.depMin === null || row.liveState === 'cancelled') return null;
                  let cls = 'pin-standby';
                  if (row.isWithdrawn) cls = 'pin-withdrawn';
                  else if (row.isRec) cls = 'pin-rec';
                  else if (row.isOriginal) cls = 'pin-orig';
                  const align =
                    idx === 0 ? 'pin-left' : idx === 1 ? 'pin-right' : '';
                  return (
                    <div
                      key={row.run_id}
                      className={`dep-pin ${cls} ${align}`}
                      style={{ left: `${pct(row.depMin)}%` }}
                    >
                      <span className="pin-top">{row.service_code}</span>
                      <span className="pin-bot">{row.depDisplay}</span>
                    </div>
                  );
                })}
              </div>

              <div className="axis-scale">
                {ticks.map((t, i) => (
                  <span key={i}>{formatMinAsHHMM(t)}</span>
                ))}
              </div>
            </div>
          </section>

          {/* Station Platform Crossing Map */}
          <section className="card card-pad">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 10, marginBottom: 12, flexWrap: 'wrap' }}>
              <div>
                <div className="eyebrow">Demo Junction Schematic</div>
                <h3 style={{ margin: '2px 0 0', fontFamily: 'var(--font-display)', fontSize: '1.06rem' }}>
                  Original connection transfer path
                </h3>
              </div>
              <span className="badge badge-neutral mono">
                P{decision.transfer_band.inbound_platform ?? '?'} → P
                {decision.transfer_band.onward_platform ?? '?'} ·{' '}
                {decision.transfer_band.min_minutes}–{decision.transfer_band.max_minutes}m
              </span>
            </div>
            <StationTransferMap
              transferBand={decision.transfer_band}
              inboundCode={decision.inbound.service_code}
              onwardCode={
                decision.original_service.service_code
              }
            />
          </section>

          {/* Onward Connection Board */}
          <section className="card" style={{ overflow: 'hidden' }}>
            <div className="card-pad" style={{ paddingBottom: 14 }}>
              <div className="eyebrow">Demo Junction → South Terminal</div>
              <h3 style={{ margin: '3px 0 0', fontFamily: 'var(--font-display)', fontSize: '1.08rem' }}>
                Onward departures
              </h3>
            </div>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Train</th>
                    <th>Departs</th>
                    <th>Platform</th>
                    <th>Arrive By</th>
                    <th>Margin</th>
                    <th>Role</th>
                  </tr>
                </thead>
                <tbody>
                  {boardRows.map((row) => (
                    <tr
                      key={row.run_id}
                      className={
                        row.isWithdrawn
                          ? 'row-withdrawn'
                          : row.isRec
                            ? 'row-rec'
                            : ''
                      }
                    >
                      <td className="mono" style={{ fontWeight: 700 }}>
                        {row.isWithdrawn ? (
                          <s style={{ color: 'var(--miss-ink)' }}>{row.service_code}</s>
                        ) : (
                          row.service_code
                        )}
                      </td>
                      <td className="mono">{row.depDisplay}</td>
                      <td className="mono">P{row.livePlatform}</td>
                      <td className="mono">{row.cutoffText}</td>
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
                        <span className={`badge ${row.roleClass}`}>{row.roleLabel}</span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </div>

        {/* RIGHT: Withdrawal, Plan B, Live Updates & Alert Log */}
        <div className="stack-md">
          {decision.withdrawn_candidate && (
            <section className="withdrawal-card" role="status">
              <div className="withdrawal-title">
                <span className="badge badge-miss">Backup Withdrawn</span>
                <span className="mono" style={{ fontSize: '0.75rem', fontWeight: 700, color: 'var(--miss-ink)' }}>
                  {formatMargin(decision.withdrawn_candidate.previous_margin_minutes)} →{' '}
                  {formatMargin(decision.withdrawn_candidate.new_margin_minutes)}
                </span>
              </div>
              <div className="withdrawal-service">
                <s>
                  {decision.withdrawn_candidate.service_code} ·{' '}
                  {formatIstTime(decision.withdrawn_candidate.departure_scheduled)}
                </s>
              </div>
              <div className="margin-flow">
                <span>
                  {formatMargin(decision.withdrawn_candidate.previous_margin_minutes)} prev
                </span>
                {isReplayMode && decision.inbound.platform === '8' &&
                decision.withdrawn_candidate.previous_margin_minutes === 2 &&
                decision.withdrawn_candidate.new_margin_minutes === -6 ? (
                  <>
                    <span>−2m ETA</span>
                    <span>−6m Plat {decision.inbound.platform ?? '?'}</span>
                  </>
                ) : (
                  <span>re-evaluated</span>
                )}
                <span>= {formatMargin(decision.withdrawn_candidate.new_margin_minutes)}</span>
              </div>
              <p className="action-desc" style={{ color: 'var(--miss-ink)', fontSize: '0.84rem' }}>
                {decision.withdrawn_candidate.reason}
              </p>
            </section>
          )}

          {/* Plan B Recommendation Card */}
          <section className="card card-pad planb-card">
            <div className="planb-top">
              <div>
                <div className="eyebrow">Recommended Backup</div>
                <h3 className="planb-service">
                  {decision.recommended_candidate
                    ? `${decision.recommended_candidate.service_code} · ${formatIstTime(
                        decision.recommended_candidate.departure_scheduled,
                      )}`
                    : 'No backup available'}
                </h3>
              </div>
              {decision.recommended_candidate && (
                <span className={`badge ${decision.recommended_candidate.is_provisional ? 'badge-neutral' : 'badge-ok'}`}>
                  {decision.recommended_candidate.margin_minutes !== null
                    ? `${formatMargin(decision.recommended_candidate.margin_minutes)} margin`
                    : 'Provisional'}
                </span>
              )}
            </div>

            {decision.recommended_candidate ? (
              <>
                <div className="planb-stats">
                  <div>
                    <div className="kpi-label">Arrive by</div>
                    <div className="planb-cutoff">
                      {decision.recommended_candidate.arrival_cutoff
                        ? formatIstTime(decision.recommended_candidate.arrival_cutoff)
                        : '—'}
                    </div>
                  </div>
                  <div>
                    <div className="kpi-label">Platform &amp; arrival</div>
                    <div className="mono" style={{ fontWeight: 700, fontSize: '0.94rem', marginTop: 6 }}>
                      P{decision.recommended_candidate.platform ?? '?'} · Arr{' '}
                      {formatIstTime(
                        decision.recommended_candidate.arrival_at_destination_scheduled,
                      )}
                    </div>
                  </div>
                </div>

                <div className="planb-footer">
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, justifyContent: 'space-between', alignItems: 'center' }}>
                    <span className="kpi-sub">
                      {formatBasis(decision.recommended_candidate.departure_basis)}
                    </span>
                    <span className="badge badge-neutral">
                      Ticket &amp; seat availability unverified
                    </span>
                  </div>
                  <p className="action-desc" style={{ fontSize: '0.84rem' }}>
                    {decision.recommended_candidate.selection_reason}
                  </p>

                  {decision.extra_time_preview && (
                    <>
                      <button
                        type="button"
                        className="preview-btn"
                        onClick={() => setShowExtraPreview((v) => !v)}
                      >
                        <span>Need 5 extra minutes to walk?</span>
                        <span className="mono">{showExtraPreview ? 'Hide' : 'Preview'}</span>
                      </button>
                      {showExtraPreview && (
                        <div className="preview-box mono">
                          Band {decision.extra_time_preview.transfer_band_min_minutes}–
                          {decision.extra_time_preview.transfer_band_max_minutes}m · Orig
                          cut-off{' '}
                          <strong>
                            {formatIstTime(decision.extra_time_preview.original_arrival_cutoff)}
                          </strong>{' '}
                          ({formatMargin(decision.extra_time_preview.original_margin_minutes)})
                          {decision.extra_time_preview.recommended_run_id && (
                            <>
                              {' '}
                              → Backup{' '}
                              <strong>
                                {decision.extra_time_preview.recommended_run_id.split(':')[1]}
                              </strong>{' '}
                              (
                              {formatMargin(
                                decision.extra_time_preview.recommended_margin_minutes,
                              )}
                              )
                            </>
                          )}
                        </div>
                      )}
                    </>
                  )}
                </div>
              </>
            ) : (
              <p className="action-desc" style={{ marginTop: 10 }}>
                {decision.no_backup_message ||
                  'No suitable onward service in the available timetable.'}
              </p>
            )}
          </section>

          <section className="card card-pad">
            <h3 className="section-heading">Decision history</h3>
            <p className="kpi-sub">Checkpoints viewed in this browser session</p>
            <div className="decision-history">
              {history.map(frame => <div key={frame.decision.evaluated_at} className="history-row">
                <time className="mono">{formatIstTime(frame.decision.evaluated_at)}</time>
                <div><strong>{frame.decision.status_label}</strong><span>{frame.decision.recommended_candidate ? 'Backup ' + frame.decision.recommended_candidate.service_code : 'No backup'}</span></div>
                <span className="mono">{formatMargin(frame.decision.original_service.margin_minutes)}</span>
              </div>)}
            </div>
          </section>
          {/* Tabbed What-If Stress Lab, Live Update, Alerts & AWS Trace */}
          <section className="card" style={{ overflow: 'hidden' }}>
            <div className="panel-tabs panel-tabs-compact">
              <button
                type="button"
                className={`panel-tab ${sideTab === 'whatif' ? 'active' : ''}`}
                onClick={() => setSideTab('whatif')}
              >
                What-If Lab
              </button>
              <button
                type="button"
                className={`panel-tab ${sideTab === 'update' ? 'active' : ''}`}
                onClick={() => setSideTab('update')}
              >
                Update
              </button>
              <button
                type="button"
                className={`panel-tab ${sideTab === 'alerts' ? 'active' : ''}`}
                onClick={() => setSideTab('alerts')}
              >
                Alerts ({alertHistory.length})
              </button>
              <button
                type="button"
                className={`panel-tab ${sideTab === 'trace' ? 'active' : ''}`}
                onClick={() => setSideTab('trace')}
              >
                API Trace
              </button>
            </div>

            <div className="card-pad" style={{ paddingTop: 16 }}>
              {sideTab === 'whatif' ? (
                <WhatIfSimulator originalRunId={decision.original_service.run_id} />
              ) : sideTab === 'trace' ? (
                <SystemTracePanel />
              ) : sideTab === 'alerts' ? (
                alertHistory.length === 0 ? (
                  <div style={{ textAlign: 'center', padding: '16px 8px', color: 'var(--ink-muted)', fontSize: '0.84rem' }}>
                    <BellIcon size={18} />
                    <p style={{ margin: '8px 0 0' }}>
                      {decision.status === 'status_unavailable'
                        ? 'Estimates expired. Check station boards and treat departures as provisional.'
                        : 'No alerts triggered yet. Connection monitoring is active.'}
                    </p>
                  </div>
                ) : (
                  <div className="alert-list">
                    {alertHistory.map((alrt) => (
                      <div key={alrt.alert_id} className="alert-item">
                        <div className="alert-item-head">
                          <strong style={{ fontSize: '0.88rem' }}>{alrt.title}</strong>
                          <span className="badge badge-risk">{alrt.delivery_state}</span>
                        </div>
                        <p className="action-desc" style={{ fontSize: '0.81rem' }}>
                          {alrt.message}
                        </p>
                        <div className="alert-item-meta">
                          {formatIstTime(alrt.created_at)} IST · {alrt.trigger_type}
                          {alrt.event_id ? ` · ${alrt.event_id}` : ''}
                        </div>
                      </div>
                    ))}
                  </div>
                )
              ) : (
                <>
                  {apiSource === 'mock' && (
                    <div className="callout callout-warn" style={{ marginBottom: 12 }}>
                      Offline mode is read-only. Switch to live backend to submit real updates.
                    </div>
                  )}
                  {apiSource !== 'mock' && <ManualUpdateForm
                    loading={loading}
                    latestClockIso={decision.evaluated_at}
                    errorMsg={obsError}
                    successMsg={obsSuccess}
                    onSubmit={onSubmitObservation}
                  />}
                </>
              )}
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}
