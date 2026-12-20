import { useCallback, useEffect, useState } from 'react';
import {
  advanceReplay,
  ApiError,
  createTrip,
  getTrip,
  submitObservation,
} from './api/client';
import { ActivityIcon, BrandMark, ShieldCheckIcon, TrainIcon } from './components/Icons';
import { CustomJourneyLab } from './components/CustomJourneyLab';
import { InsightsView } from './components/InsightsView';
import { MonitoredTripView } from './components/MonitoredTripView';
import {
  type SavedJourneyEntry,
  TripSetupCard,
} from './components/TripSetupCard';
import { DEFAULT_REPLAY_INPUT, ONWARD_RUNS } from './data/corridor';
import type {
  AlertPayload,
  ApiSourceMode,
  CreateTripInput,
  SubmitObservationInput,
  TransferPreference,
  TripResponse,
} from './types';

type AppTab = 'custom' | 'planner' | 'monitor' | 'insights';

interface ActiveSession {
  tripId: string;
  tripToken: string;
  apiSource: ApiSourceMode;
  mockStep: number;
  onwardRunId: string;
  transferPreference: TransferPreference;
  mode: 'replay' | 'manual' | 'operator_replay';
}

const SESSION_KEY = 'wintersafe_active_session_v2';
const SAVED_KEY = 'wintersafe_saved_journeys_v2';

function readJson<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
}

function writeJson(key: string, value: unknown) {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Ignore storage quota issues
  }
}

function appendAlert(list: AlertPayload[], alert: AlertPayload | null | undefined): AlertPayload[] {
  if (!alert) return list;
  if (list.some((item) => item.alert_id === alert.alert_id)) return list;
  return [alert, ...list];
}

export function App() {
  const initialSession = readJson<ActiveSession | null>(SESSION_KEY, null);
  const [apiSource, setApiSource] = useState<ApiSourceMode>(
    initialSession?.apiSource ?? 'aws',
  );
  const [activeTab, setActiveTab] = useState<AppTab>(
    initialSession ? 'monitor' : 'planner',
  );
  const [session, setSession] = useState<ActiveSession | null>(initialSession);
  const [trip, setTrip] = useState<TripResponse | null>(null);
  const [savedJourneys, setSavedJourneys] = useState<SavedJourneyEntry[]>(() =>
    readJson<SavedJourneyEntry[]>(SAVED_KEY, []),
  );
  const [alertHistory, setAlertHistory] = useState<AlertPayload[]>([]);
  const [loading, setLoading] = useState<boolean>(Boolean(initialSession));
  const [globalError, setGlobalError] = useState<string | null>(null);
  const [obsError, setObsError] = useState<string | null>(null);
  const [obsSuccess, setObsSuccess] = useState<string | null>(null);

  const persistSavedJourney = useCallback(
    (resp: TripResponse, source: ApiSourceMode, token: string) => {
      const onwardRunId = resp.decision.original_service.run_id;
      const meta = ONWARD_RUNS.find((r) => r.run_id === onwardRunId);
      const entry: SavedJourneyEntry = {
        tripId: resp.trip_id,
        tripToken: token,
        apiSource: source,
        onwardRunId,
        onwardCode: resp.decision.original_service.service_code,
        onwardDep: meta?.departure ?? '18:12',
        transferPreference: resp.transfer_preference,
        mode: resp.mode,
        stepIndex: resp.replay_state.step_index,
        lastStatus: resp.decision.status_label,
        savedAt: new Date().toISOString(),
      };
      setSavedJourneys((prev) => {
        const next = [entry, ...prev.filter((i) => i.tripId !== entry.tripId)].slice(0, 6);
        writeJson(SAVED_KEY, next);
        return next;
      });
    },
    [],
  );

  // Restore active session on page reload
  useEffect(() => {
    if (!initialSession) {
      setLoading(false);
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        const loaded = await getTrip(
          initialSession.apiSource,
          initialSession.tripId,
          initialSession.tripToken,
          initialSession.mockStep,
          {
            onward_run_id: initialSession.onwardRunId,
            transfer_preference: initialSession.transferPreference,
            mode: initialSession.mode === 'manual' ? 'manual' : 'replay',
          },
        );
        if (!cancelled) {
          setTrip(loaded);
          setAlertHistory((prev) => appendAlert(prev, loaded.decision.latest_alert));
          setGlobalError(null);
        }
      } catch (err) {
        if (!cancelled) {
          const msg = err instanceof Error ? err.message : 'Could not restore trip.';
          setGlobalError(`Could not restore previous session (${msg}).`);
          writeJson(SESSION_KEY, null);
          setSession(null);
          setActiveTab('planner');
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const handleCreateTrip = useCallback(
    async (input: CreateTripInput) => {
      setLoading(true);
      setGlobalError(null);
      setObsError(null);
      setObsSuccess(null);
      try {
        const created = await createTrip(apiSource, input);
        const token = created.trip_token || '';
        const nextSession: ActiveSession = {
          tripId: created.trip_id,
          tripToken: token,
          apiSource,
          mockStep: created.replay_state.step_index,
          onwardRunId: input.onward_run_id,
          transferPreference: input.transfer_preference,
          mode: input.mode,
        };
        writeJson(SESSION_KEY, nextSession);
        setSession(nextSession);
        setTrip(created);
        setAlertHistory(created.decision.latest_alert ? [created.decision.latest_alert] : []);
        persistSavedJourney(created, apiSource, token);
        setActiveTab('monitor');
      } catch (err) {
        setGlobalError(err instanceof Error ? err.message : 'Failed to create trip.');
      } finally {
        setLoading(false);
      }
    },
    [apiSource, persistSavedJourney],
  );

  const handleOpenSaved = useCallback(
    async (entry: SavedJourneyEntry) => {
      setLoading(true);
      setGlobalError(null);
      setObsError(null);
      setObsSuccess(null);
      try {
        const loaded = await getTrip(
          entry.apiSource,
          entry.tripId,
          entry.tripToken,
          entry.stepIndex,
          {
            onward_run_id: entry.onwardRunId,
            transfer_preference: entry.transferPreference,
            mode: entry.mode === 'manual' ? 'manual' : 'replay',
          },
        );
        const nextSession: ActiveSession = {
          tripId: entry.tripId,
          tripToken: entry.tripToken,
          apiSource: entry.apiSource,
          mockStep: loaded.replay_state.step_index,
          onwardRunId: entry.onwardRunId,
          transferPreference: entry.transferPreference,
          mode: entry.mode,
        };
        writeJson(SESSION_KEY, nextSession);
        setSession(nextSession);
        setTrip(loaded);
        setAlertHistory(loaded.decision.latest_alert ? [loaded.decision.latest_alert] : []);
        persistSavedJourney(loaded, entry.apiSource, entry.tripToken);
        setActiveTab('monitor');
      } catch (err) {
        setGlobalError(err instanceof Error ? err.message : 'Could not open saved trip.');
      } finally {
        setLoading(false);
      }
    },
    [persistSavedJourney],
  );

  const handleDeleteSaved = useCallback((tripId: string) => {
    setSavedJourneys((prev) => {
      const next = prev.filter((item) => item.tripId !== tripId);
      writeJson(SAVED_KEY, next);
      return next;
    });
  }, []);

  const handleJumpToStep = useCallback(
    async (targetStep: number) => {
      if (!trip || !session) return;
      if (targetStep === trip.replay_state.step_index) return;
      setLoading(true);
      setGlobalError(null);
      try {
        let updated: TripResponse;
        let activeSess = session;

        // Backend enforces forward-only replay; if user scrubs backward, transparently re-seed at target step
        if (targetStep < trip.replay_state.step_index && session.apiSource !== 'mock') {
          const fresh = await createTrip(session.apiSource, {
            corridor_id: trip.corridor_id,
            inbound_run_id: trip.decision.inbound.run_id,
            onward_run_id: session.onwardRunId,
            interchange_station_id: trip.interchange_station.station_id,
            destination_station_id: trip.destination_station.station_id,
            transfer_preference: session.transferPreference,
            mode: 'replay',
          });
          const token = fresh.trip_token || '';
          activeSess = {
            ...session,
            tripId: fresh.trip_id,
            tripToken: token,
            mockStep: targetStep,
          };
          updated =
            targetStep === 0
              ? fresh
              : await advanceReplay(session.apiSource, fresh.trip_id, token, targetStep);
          setAlertHistory(updated.decision.latest_alert ? [updated.decision.latest_alert] : []);
        } else {
          updated = await advanceReplay(
            session.apiSource,
            session.tripId,
            session.tripToken,
            targetStep,
            {
              onward_run_id: session.onwardRunId,
              transfer_preference: session.transferPreference,
              mode: 'replay',
            },
          );
          activeSess = { ...session, mockStep: updated.replay_state.step_index };
          if (targetStep < trip.replay_state.step_index) {
            setAlertHistory(updated.decision.latest_alert ? [updated.decision.latest_alert] : []);
          } else {
            setAlertHistory((prev) => appendAlert(prev, updated.decision.latest_alert));
          }
        }

        writeJson(SESSION_KEY, activeSess);
        setSession(activeSess);
        setTrip(updated);
        persistSavedJourney(updated, activeSess.apiSource, activeSess.tripToken);
      } catch (err) {
        setGlobalError(err instanceof Error ? err.message : 'Failed to switch step.');
      } finally {
        setLoading(false);
      }
    },
    [trip, session, persistSavedJourney],
  );

  const handleRestartReplay = useCallback(() => {
    void handleJumpToStep(0);
  }, [handleJumpToStep]);

  const handleSubmitObservation = useCallback(
    async (obs: SubmitObservationInput): Promise<boolean> => {
      if (!session) return false;
      setLoading(true);
      setObsError(null);
      setObsSuccess(null);
      try {
        const updated = await submitObservation(
          session.apiSource,
          session.tripId,
          session.tripToken,
          obs,
        );
        setTrip(updated);
        setAlertHistory((prev) => appendAlert(prev, updated.decision.latest_alert));
        persistSavedJourney(updated, session.apiSource, session.tripToken);
        setObsSuccess(
          `Applied update for ${obs.run_id.split(':')[1]} (${obs.observed_at.slice(11, 16)} IST).`,
        );
        return true;
      } catch (err) {
        if (err instanceof ApiError && err.status === 409) {
          setObsError(
            'Rejected (409 Conflict): observation time is duplicate or older than the stored snapshot.',
          );
        } else {
          setObsError(err instanceof Error ? err.message : 'Observation rejected.');
        }
        return false;
      } finally {
        setLoading(false);
      }
    },
    [session, persistSavedJourney],
  );

  const handleSwitchToPlanner = useCallback(() => {
    setGlobalError(null);
    setObsError(null);
    setObsSuccess(null);
    setActiveTab('planner');
  }, []);

  const handleOpenMonitorTab = useCallback(() => {
    if (trip) {
      setActiveTab('monitor');
      return;
    }
    if (savedJourneys.length > 0) {
      void handleOpenSaved(savedJourneys[0]);
      return;
    }
    void handleCreateTrip(DEFAULT_REPLAY_INPUT);
  }, [trip, savedJourneys, handleOpenSaved, handleCreateTrip]);

  return (
    <div>
      <header className="topbar">
        <div className="topbar-inner">
          <button
            type="button"
            className="brand"
            onClick={() => setActiveTab(trip ? 'monitor' : 'planner')}
          >
            <BrandMark size={36} />
            <div>
              <div className="brand-word">RailMargin</div>
              <div className="brand-sub">Rail connection intelligence</div>
            </div>
          </button>

          <nav className="nav-tabs" aria-label="Primary navigation">
            <button
              type="button"
              className={`nav-tab ${activeTab === 'custom' ? 'active' : ''}`}
              onClick={() => setActiveTab('custom')}
            >
              <TrainIcon size={14} />
              <span>Custom journey</span>
            </button>
            <button
              type="button"
              className={`nav-tab ${activeTab === 'monitor' ? 'active' : ''}`}
              onClick={handleOpenMonitorTab}
            >
              <ActivityIcon size={14} />
              <span>Journey monitor</span>
            </button>
            <button
              type="button"
              className={`nav-tab ${activeTab === 'planner' ? 'active' : ''}`}
              onClick={() => setActiveTab('planner')}
            >
              <span>Plan a trip</span>
            </button>
            <button
              type="button"
              className={`nav-tab ${activeTab === 'insights' ? 'active' : ''}`}
              onClick={() => setActiveTab('insights')}
            >
              <ShieldCheckIcon size={14} />
              <span>Evidence</span>
            </button>
          </nav>


        </div>
      </header>

      <main className="container">
        {globalError && (
          <div className="toast-error">
            <span>{globalError} {apiSource !== 'mock' && <button className="text-link" onClick={() => { setApiSource('mock'); setActiveTab('planner'); setGlobalError(null); }}>Use offline replay instead</button>}</span>
            <button
              type="button"
              className="btn btn-outline btn-sm"
              onClick={() => setGlobalError(null)}
            >
              Dismiss
            </button>
          </div>
        )}

        {activeTab === 'custom' ? (
          <CustomJourneyLab />
        ) : activeTab === 'insights' ? (
          <InsightsView />
        ) : activeTab === 'monitor' && trip ? (
          <MonitoredTripView
            trip={trip}
            apiSource={session?.apiSource ?? apiSource}
            alertHistory={alertHistory}
            loading={loading}
            obsError={obsError}
            obsSuccess={obsSuccess}
            onJumpToStep={handleJumpToStep}
            onRestartReplay={handleRestartReplay}
            onSubmitObservation={handleSubmitObservation}
            onResetTrip={handleSwitchToPlanner}
          />
        ) : (
          <TripSetupCard
            apiSource={apiSource}
            loading={loading}
            savedJourneys={savedJourneys}
            onCreateTrip={handleCreateTrip}
            onOpenSaved={handleOpenSaved}
            onDeleteSaved={handleDeleteSaved}
          />
        )}
      </main>

      <footer className="footer">
        <div>
          <strong>Synthetic Data Disclosure:</strong> Corridor stations (Demo Junction),
          schedules, and replay observations dated 20 Dec 2026 IST are synthetic. Ticket and
          seat availability are unverified.
        </div>
        <div className="mono">RailMargin · Team Prahar · Winter Hacks 2026</div>
      </footer>
    </div>
  );
}

export default App;
