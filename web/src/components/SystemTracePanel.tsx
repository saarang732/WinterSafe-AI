import { useEffect, useState } from 'react';
import { downloadJson } from '../utils/download';
import { subscribeApiTraces, type ApiTraceEntry } from '../api/client';

export function SystemTracePanel() {
  const [traces, setTraces] = useState<ApiTraceEntry[]>([]);

  useEffect(() => {
    return subscribeApiTraces(setTraces);
  }, []);

  if (traces.length === 0) {
    return (
      <div className="trace-empty">
        HTTP requests made by this browser appear here with status codes and round-trip latency. Offline replay produces no HTTP traces.
      </div>
    );
  }

  return (
    <><button className="btn btn-outline btn-sm" onClick={() => downloadJson('railmargin-api-traces.json', traces)}>Export API traces</button>
    <div className="trace-list">
      {traces.map((entry) => (
        <div key={entry.id} className="trace-row">
          <div className="trace-top">
            <span className={`trace-status ${entry.ok ? 'trace-ok' : 'trace-err'}`}>
              {entry.status || 'ERR'}
            </span>
            <span className="mono trace-method">{entry.method}</span>
            <span className="mono trace-path">{entry.path}</span>
            <span className="mono trace-ms">{entry.latencyMs}ms</span>
          </div>
          <div className="trace-summary">
            <span>{entry.summary}</span>
            <span className="mono">{entry.timestamp}</span>
          </div>
        </div>
      ))}
    </div></>
  );
}
