interface SkeletonProps {
  className?: string;
  count?: number;
}

export function Skeleton({ className = "", count = 1 }: SkeletonProps) {
  return (
    <>
      {Array.from({ length: count }, (_, i) => (
        <div
          key={`skel-${Date.now()}-${i}`}
          className={`animate-pulse bg-slate-700/50 rounded ${className}`}
        />
      ))}
    </>
  );
}

export function CardSkeleton() {
  return (
    <div className="bg-slate-800/50 backdrop-blur border border-slate-700/50 rounded-xl p-4 space-y-3">
      <Skeleton className="h-4 w-3/4" />
      <Skeleton className="h-8 w-1/2" />
      <Skeleton className="h-4 w-full" />
      <Skeleton className="h-4 w-2/3" />
    </div>
  );
}

export function TableSkeleton({ rows = 3 }: { rows?: number }) {
  const rowKeys = Array.from({ length: rows }, (_, i) => `table-row-${Date.now()}-${i}`);
  return (
    <div className="bg-slate-800/50 backdrop-blur border border-slate-700/50 rounded-xl p-6 space-y-4">
      <Skeleton className="h-10 w-full" />
      {rowKeys.map(key => (
        <Skeleton key={key} className="h-12 w-full" />
      ))}
    </div>
  );
}
