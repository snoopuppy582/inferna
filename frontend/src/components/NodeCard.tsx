import { Link } from 'react-router-dom';
import { StatusBadge } from './StatusBadge';

interface NodeCardProps {
  hostname: string;
  gpuModel: string;
  status: 'online' | 'offline' | 'busy' | 'degraded';
  vramUsed: number;
  vramTotal: number;
}

export function NodeCard({ hostname, gpuModel, status, vramUsed, vramTotal }: NodeCardProps) {
  const vramPercent = vramTotal > 0 ? Math.round((vramUsed / vramTotal) * 100) : 0;

  return (
    <Link
      to={`/nodes`}
      className="block bg-slate-800/50 backdrop-blur border border-slate-700/50 rounded-xl p-4 hover:border-slate-600/50 transition-colors group"
    >
      <div className="flex items-start justify-between mb-3">
        <div>
          <h3 className="text-sm font-semibold text-slate-100 group-hover:text-emerald-400 transition-colors">
            {hostname}
          </h3>
          <p className="text-xs text-slate-500 mt-0.5">{gpuModel}</p>
        </div>
        <StatusBadge status={status} size="sm" />
      </div>

      <div className="space-y-2">
        <div className="flex items-center justify-between text-xs">
          <span className="text-slate-400">VRAM</span>
          <span className="text-slate-300 font-mono">
            {vramUsed} / {vramTotal} MB
          </span>
        </div>
        <div className="h-1.5 bg-slate-700/50 rounded-full overflow-hidden">
          <div
            className={`h-full rounded-full transition-all ${
              vramPercent > 90 ? 'bg-rose-500' : vramPercent > 70 ? 'bg-amber-500' : 'bg-emerald-500'
            }`}
            style={{ width: `${vramPercent}%` }}
          />
        </div>
      </div>
    </Link>
  );
}
