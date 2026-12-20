import type { CreateTripInput } from '../types';

export const CORRIDOR_ID = 'demo-fog-corridor-v1';
export const INTERCHANGE_STATION_ID = 'DEMO_JCT';
export const DESTINATION_STATION_ID = 'DEST_SOUTH';
export const SERVICE_DATE = '2026-12-20';

export const INBOUND_RUNS = [
  {
    run_id: '2026-12-20:WS-101',
    service_code: 'WS-101',
    label: 'WS-101 · Fog Express (Northgate → Demo Junction, sched. 17:45)',
  },
];

export const ONWARD_RUNS = [
  {
    run_id: '2026-12-20:WS-212',
    service_code: 'WS-212',
    departure: '18:12',
    platform: '3',
    label: 'WS-212 · 18:12 IST (Platform 3 → South Terminal)',
  },
  {
    run_id: '2026-12-20:WS-218',
    service_code: 'WS-218',
    departure: '18:18',
    platform: '3',
    label: 'WS-218 · 18:18 IST (Platform 3 → South Terminal)',
  },
  {
    run_id: '2026-12-20:WS-242',
    service_code: 'WS-242',
    departure: '18:42',
    platform: '3',
    label: 'WS-242 · 18:42 IST (Platform 3 → South Terminal)',
  },
];

export const DEFAULT_REPLAY_INPUT: CreateTripInput = {
  corridor_id: CORRIDOR_ID,
  inbound_run_id: '2026-12-20:WS-101',
  onward_run_id: '2026-12-20:WS-212',
  interchange_station_id: INTERCHANGE_STATION_ID,
  destination_station_id: DESTINATION_STATION_ID,
  transfer_preference: 'standard',
  mode: 'replay',
};

export const REPLAY_STEP_LABELS = [
  '17:35 · Fresh update',
  '17:46 · Overdue check 1',
  '17:47 · Overdue check 2 (heads-up)',
  '17:49 · Platform 8 & new ETA',
];

