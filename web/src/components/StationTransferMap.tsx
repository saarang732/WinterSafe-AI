import type { TransferBand } from '../types';

interface StationTransferMapProps {
  transferBand: TransferBand;
  inboundCode: string;
  onwardCode: string;
}

export function StationTransferMap({
  transferBand,
  inboundCode,
  onwardCode,
}: StationTransferMapProps) {
  const fromPlat = transferBand.inbound_platform;
  const toPlat = transferBand.onward_platform ?? '3';

  const isSame = transferBand.category === 'same_platform';
  const isLong = transferBand.category === 'long_crossing';
  const isUnknown = transferBand.category === 'unknown_platform';

  const routeColor = isSame
    ? '#2757a8'
    : isLong
      ? '#b65a2c'
      : isUnknown
        ? '#D97706'
        : '#2757a8';

  const startY =
    fromPlat === '3' ? 88 : fromPlat === '2' ? 48 : fromPlat === '8' ? 168 : 128;
  const endY = toPlat === '2' ? 48 : toPlat === '8' ? 168 : 88;
  const bridgeX = isLong ? 290 : 210;

  const pathD = isSame
    ? `M 118 ${startY} L 382 ${endY}`
    : `M 118 ${startY} L ${bridgeX} ${startY} L ${bridgeX} ${endY} L 382 ${endY}`;

  return (
    <div className="station-map-wrap">
      <svg
        viewBox="0 0 500 212"
        className="station-map-svg"
        role="img"
        aria-label={`Demo Junction transfer map from Platform ${fromPlat ?? 'unknown'} to Platform ${toPlat}`}
      >
        <defs>
          <pattern id="trackHatch" width="8" height="8" patternUnits="userSpaceOnUse">
            <line x1="0" y1="8" x2="8" y2="0" stroke="rgba(148,163,184,0.16)" strokeWidth="1" />
          </pattern>
        </defs>

        {/* Station Concourse Background */}
        <rect x="0" y="0" width="500" height="212" rx="12" fill="#0B1019" />

        {/* Footbridges */}
        <rect x="196" y="24" width="28" height="164" rx="6" fill="#131B29" stroke="rgba(255,255,255,0.1)" strokeWidth="1" />
        <text x="210" y="18" textAnchor="middle" className="map-micro">
          Near FOB
        </text>
        <rect x="276" y="24" width="28" height="164" rx="6" fill="#131B29" stroke="rgba(255,255,255,0.1)" strokeWidth="1" />
        <text x="290" y="18" textAnchor="middle" className="map-micro">
          Far Overbridge
        </text>

        {/* Track Lanes & Platforms */}
        {[
          { plat: '2', y: 48, label: 'Platform 2 · Northbound / Inbound' },
          { plat: '3', y: 88, label: 'Platform 3 · Southbound Onward' },
          { plat: '4–7', y: 128, label: 'Express Through Tracks (No stop)' },
          { plat: '8', y: 168, label: 'Platform 8 · Fog Diversion Siding' },
        ].map((row) => {
          const isActiveFrom = fromPlat === row.plat;
          const isActiveTo = toPlat === row.plat;
          const isThrough = row.plat === '4–7';
          return (
            <g key={row.plat}>
              <rect
                x="18"
                y={row.y - 13}
                width="464"
                height="26"
                rx="6"
                fill={
                  isThrough
                    ? 'url(#trackHatch)'
                    : isActiveFrom || isActiveTo
                      ? 'rgba(255,255,255,0.08)'
                      : 'rgba(255,255,255,0.025)'
                }
                stroke={
                  isActiveFrom || isActiveTo
                    ? routeColor
                    : 'rgba(255,255,255,0.08)'
                }
                strokeWidth={isActiveFrom || isActiveTo ? 1.6 : 1}
              />
              <text x="28" y={row.y + 4} className="map-plat-text" style={{ fill: '#F8FAFC' }}>
                {row.plat === '4–7' ? '×' : `P${row.plat}`}
              </text>
              <text x="58" y={row.y + 4} className="map-lane-label" style={{ fill: '#94A3B8' }}>
                {row.label}
              </text>
            </g>
          );
        })}

        {/* Active Animated Transfer Route */}
        <path
          d={pathD}
          fill="none"
          stroke={routeColor}
          strokeWidth="4"
          strokeLinecap="round"
          strokeLinejoin="round"
          strokeDasharray="7 6"
          className="map-route-dash"
        />

        {/* Inbound Train Marker */}
        <g transform={`translate(118, ${startY})`}>
          <circle r="8" fill={routeColor} />
          <circle r="3.5" fill="#FFFFFF" />
          <rect x="-32" y="-26" width="64" height="16" rx="4" fill="#0F172A" />
          <text x="0" y="-15" textAnchor="middle" className="map-pill-text">
            {inboundCode}
          </text>
        </g>

        {/* Onward Train Marker */}
        <g transform={`translate(382, ${endY})`}>
          <circle r="8" fill="#0F172A" />
          <circle r="3.5" fill="#FFFFFF" />
          <rect x="-32" y="-26" width="64" height="16" rx="4" fill="#2757a8" />
          <text x="0" y="-15" textAnchor="middle" className="map-pill-text">
            {onwardCode}
          </text>
        </g>

        {/* Transfer Duration Callout */}
        <rect
          x={bridgeX - 42}
          y={192}
          width="84"
          height="16"
          rx="4"
          fill={routeColor}
        />
        <text x={bridgeX} y="203" textAnchor="middle" className="map-pill-text">
          {transferBand.min_minutes}–{transferBand.max_minutes} min walk
        </text>
      </svg>
    </div>
  );
}
