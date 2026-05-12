interface StatusBadgeProps {
  status: 'online' | 'offline' | 'busy' | 'degraded' | 'running' | 'deploying' | 'failed' | 'pending';
  size?: 'sm' | 'md';
}

const statusConfig = {
  online: { color: 'bg-emerald-500/10 text-emerald-400 border-emerald-500/30', dot: 'bg-emerald-500' },
  offline: { color: 'bg-rose-500/10 text-rose-400 border-rose-500/30', dot: 'bg-rose-500' },
  busy: { color: 'bg-amber-500/10 text-amber-400 border-amber-500/30', dot: 'bg-amber-500' },
  degraded: { color: 'bg-orange-500/10 text-orange-400 border-orange-500/30', dot: 'bg-orange-500' },
  running: { color: 'bg-emerald-500/10 text-emerald-400 border-emerald-500/30', dot: 'bg-emerald-500' },
  deploying: { color: 'bg-amber-500/10 text-amber-400 border-amber-500/30', dot: 'bg-amber-500 animate-pulse' },
  failed: { color: 'bg-rose-500/10 text-rose-400 border-rose-500/30', dot: 'bg-rose-500' },
  pending: { color: 'bg-slate-500/10 text-slate-400 border-slate-500/30', dot: 'bg-slate-500 animate-pulse' },
};

export function StatusBadge({ status, size = 'md' }: StatusBadgeProps) {
  const config = statusConfig[status];
  const sizeClasses = size === 'sm' ? 'px-2 py-0.5 text-xs' : 'px-2.5 py-1 text-sm';
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border ${config.color} ${sizeClasses} font-medium`}>
      <span className={`w-1.5 h-1.5 rounded-full ${config.dot}`} />
      {status.charAt(0).toUpperCase() + status.slice(1)}
    </span>
  );
}
