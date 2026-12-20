export interface RailHubPreset {
  id: string;
  code: string;
  name: string;
  city: string;
  lat: number;
  lon: number;
  defaultInbound: { code: string; etaStart: string; etaEnd: string; platform: string };
  defaultOnward: Array<{
    id: string;
    code: string;
    departure: string;
    platform: string;
    cancelled?: boolean;
  }>;
}

export const RAIL_HUB_PRESETS: RailHubPreset[] = [
  {
    id: 'ndls',
    code: 'NDLS',
    name: 'New Delhi Junction',
    city: 'Delhi',
    lat: 28.6419,
    lon: 77.2193,
    defaultInbound: { code: '12301', etaStart: '17:50', etaEnd: '17:58', platform: '3' },
    defaultOnward: [
      { id: 'n1', code: '12004', departure: '18:18', platform: '4' },
      { id: 'n2', code: '12418', departure: '18:28', platform: '4' },
      { id: 'n3', code: '12952', departure: '18:55', platform: '4' },
    ],
  },
  {
    id: 'cnb',
    code: 'CNB',
    name: 'Kanpur Central',
    city: 'Kanpur',
    lat: 26.4539,
    lon: 80.3511,
    defaultInbound: { code: '12452', etaStart: '06:10', etaEnd: '06:22', platform: '2' },
    defaultOnward: [
      { id: 'c1', code: '12034', departure: '06:35', platform: '3' },
      { id: 'c2', code: '22436', departure: '06:50', platform: '3' },
      { id: 'c3', code: '12398', departure: '07:15', platform: '5' },
    ],
  },
  {
    id: 'umb',
    code: 'UMB',
    name: 'Ambala Cantt',
    city: 'Ambala',
    lat: 30.3385,
    lon: 76.8261,
    defaultInbound: { code: '12012', etaStart: '19:05', etaEnd: '19:15', platform: '1' },
    defaultOnward: [
      { id: 'u1', code: '12926', departure: '19:30', platform: '2' },
      { id: 'u2', code: '12058', departure: '19:45', platform: '2' },
      { id: 'u3', code: '12498', departure: '20:10', platform: '4' },
    ],
  },
  {
    id: 'pryj',
    code: 'PRYJ',
    name: 'Prayagraj Junction',
    city: 'Prayagraj',
    lat: 25.4448,
    lon: 81.8252,
    defaultInbound: { code: '12417', etaStart: '07:05', etaEnd: '07:16', platform: '6' },
    defaultOnward: [
      { id: 'p1', code: '12302', departure: '07:32', platform: '1' },
      { id: 'p2', code: '22435', departure: '07:50', platform: '1' },
      { id: 'p3', code: '12560', departure: '08:20', platform: '2' },
    ],
  },
];

export interface LiveFogReading {
  stationCode: string;
  city: string;
  temperatureC: number;
  humidityPct: number;
  visibilityMeters: number;
  weatherCode: number;
  observedTime: string;
  fogLevel: 'dense_fog' | 'moderate_fog' | 'mist' | 'clear';
  fogLabel: string;
  suggestedExtraMin: number;
}

function classifyFog(visibilityMeters: number, weatherCode: number): {
  fogLevel: LiveFogReading['fogLevel'];
  fogLabel: string;
  suggestedExtraMin: number;
} {
  if (visibilityMeters < 400 || weatherCode === 45 || weatherCode === 48) {
    return { fogLevel: 'dense_fog', fogLabel: 'Dense fog advisory', suggestedExtraMin: 5 };
  }
  if (visibilityMeters < 1000) {
    return { fogLevel: 'moderate_fog', fogLabel: 'Moderate fog', suggestedExtraMin: 3 };
  }
  if (visibilityMeters < 4000) {
    return { fogLevel: 'mist', fogLabel: 'Mist / winter haze', suggestedExtraMin: 0 };
  }
  return { fogLevel: 'clear', fogLabel: 'Good visibility', suggestedExtraMin: 0 };
}

export async function fetchLiveFog(hub: RailHubPreset): Promise<LiveFogReading> {
  const url = `https://api.open-meteo.com/v1/forecast?latitude=${hub.lat}&longitude=${hub.lon}&timezone=Asia%2FKolkata&current=temperature_2m,relative_humidity_2m,weather_code,visibility`;
  const res = await fetch(url, { signal: AbortSignal.timeout(10000) });
  if (!res.ok) {
    throw new Error(`Weather API HTTP ${res.status}`);
  }
  const data = (await res.json()) as {
    current: {
      temperature_2m: number;
      relative_humidity_2m: number;
      weather_code: number;
      visibility: number;
      time: string;
    };
  };
  if (!data.current || !Number.isFinite(data.current.visibility)) throw new Error("Visibility unavailable");
  const vis = Math.round(data.current.visibility);
  const wCode = data.current.weather_code ?? 0;
  const fog = classifyFog(vis, wCode);
  return {
    stationCode: hub.code,
    city: hub.city,
    temperatureC: data.current.temperature_2m,
    humidityPct: Math.round(data.current.relative_humidity_2m),
    visibilityMeters: vis,
    weatherCode: wCode,
    observedTime: data.current.time,
    ...fog,
  };
}
