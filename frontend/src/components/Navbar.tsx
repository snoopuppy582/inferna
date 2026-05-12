import { useLocation } from 'react-router-dom'

const routeTitles: Record<string, string> = {
  '/': 'Dashboard',
  '/nodes': 'GPU Nodes',
  '/models': 'Model Registry',
  '/playground': 'Playground',
}

export default function Navbar() {
  const location = useLocation()
  const title = routeTitles[location.pathname] || 'Inferna'

  return (
    <header className="h-14 bg-slate-900/80 backdrop-blur border-b border-slate-700/50 flex items-center justify-between px-4 md:px-6 flex-shrink-0">
      <div className="flex items-center gap-3">
        <div className="flex items-center gap-2">
          <div className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
          <h1 className="text-lg font-semibold tracking-tight">
            <span className="text-emerald-400">Inferna</span>
            <span className="text-slate-500 mx-2">/</span>
            <span className="text-slate-300">{title}</span>
          </h1>
        </div>
      </div>

      <div className="flex items-center gap-3">
        <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
          <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
          Cluster: Online
        </span>
      </div>
    </header>
  )
}
