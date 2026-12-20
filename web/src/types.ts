export type TransferPreference = 'standard' | 'extra_time';
export type TripMode = 'replay' | 'manual';
export type DecisionStatus = 'on_track' | 'at_risk' | 'likely_miss' | 'status_unavailable';
export type FreshnessState = 'fresh' | 'stale' | 'expired' | 'unavailable';
export type TrainState = 'estimated' | 'arrived' | 'departed' | 'cancelled' | 'unavailable';
export type ApiSourceMode = 'aws' | 'local' | 'mock';

export interface TimeWindow {
  earliest: string | null;
  latest: string | null;
}

export interface TransferBand {
  category: 'same_platform' | 'nearby_known' | 'long_crossing' | 'unknown_platform';
  inbound_platform: string | null;
  onward_platform: string | null;
  min_minutes: number;
  max_minutes: number;
  extra_time_applied: boolean;
}

export interface ServiceDetails {
  run_id: string;
  service_code: string;
  departure_scheduled: string;
  departure_window: TimeWindow;
  departure_basis: 'scheduled_assumption' | 'observed_estimate' | 'actual_departed' | 'cancelled';
  platform: string | null;
  train_state: TrainState;
  arrival_cutoff: string | null;
  margin_minutes: number | null;
  earliest_shortfall_minutes?: number | null;
}

export interface RecommendedCandidate extends ServiceDetails {
  arrival_at_destination_scheduled: string | null;
  transfer_band: TransferBand;
  is_next_day: boolean;
  is_provisional: boolean;
  ticket_seat_status: 'unverified';
  selection_reason: string;
}

export interface WithdrawnCandidate {
  run_id: string;
  service_code: string | null;
  departure_scheduled: string | null;
  previous_margin_minutes: number | null;
  new_margin_minutes: number | null;
  reason: string;
}

export interface ExtraTimePreview {
  transfer_band_min_minutes: number;
  transfer_band_max_minutes: number;
  original_arrival_cutoff: string | null;
  original_margin_minutes: number | null;
  recommended_run_id: string | null;
  recommended_margin_minutes: number | null;
}

export interface AlertPayload {
  alert_id: string;
  event_id?: string | null;
  episode_id: string;
  trigger_type: string;
  title: string;
  message: string;
  created_at: string;
  delivery_state: string;
}

export interface AlertEpisode {
  episode_id: string;
  state: 'none' | 'watching' | 'alerted' | 'resolved';
  consecutive_risk_checks: number;
  consecutive_ontrack_checks: number;
  last_recommended_run_id: string | null;
}

export interface Decision {
  evaluated_at: string;
  status: DecisionStatus;
  status_label: string;
  next_action: string;
  headline: string;
  reason: string;
  freshness: {
    state: FreshnessState;
    age_minutes: number | null;
    observed_at: string | null;
    widening_applied_minutes: number;
    source: string | null;
  };
  inbound: {
    run_id: string;
    service_code: string;
    train_state: TrainState;
    platform: string | null;
    eta_raw: TimeWindow | null;
    eta_effective: TimeWindow | null;
  };
  transfer_band: TransferBand;
  ready_window: TimeWindow;
  original_service: ServiceDetails;
  recommended_candidate: RecommendedCandidate | null;
  withdrawn_candidate: WithdrawnCandidate | null;
  no_backup_message: string | null;
  extra_time_preview: ExtraTimePreview | null;
  alert_episode?: AlertEpisode;
  latest_alert?: AlertPayload | null;
}

export interface ReplayState {
  step_index: number;
  total_steps: number;
  step_id: string;
  synthetic_clock: string;
}

export interface TripResponse {
  trip_id: string;
  trip_token?: string;
  is_synthetic: boolean;
  mode: TripMode | 'operator_replay';
  corridor_id: string;
  interchange_station: { station_id: string; name: string };
  destination_station: { station_id: string; name: string };
  transfer_preference: TransferPreference;
  replay_state: ReplayState;
  decision: Decision;
}

export interface CreateTripInput {
  corridor_id: string;
  inbound_run_id: string;
  onward_run_id: string;
  interchange_station_id: string;
  destination_station_id: string;
  transfer_preference: TransferPreference;
  mode: TripMode;
}

export interface SubmitObservationInput {
  run_id: string;
  stop_id: string;
  observed_at: string;
  source: 'manual_rider' | 'synthetic_replay' | 'scheduled_timetable' | 'operator_seed';
  timing_bounds: { earliest: string; latest: string } | null;
  platform: string | null;
  train_state: TrainState;
}
