import { useState, useEffect, useCallback } from 'react';
import { api, NodeInfo } from '../lib/api';
import { useSSE } from '../hooks/useSSE';
import { StatusBadge } from '../components/StatusBadge';
import { Modal } from '../components/Modal';

const registrationCommand = `curl -X POST http://localhost:8000/api/v1/nodes \\
  -H "Content-Type: application/json" \\
  -d '{"hostname": "gpu-node-01", "ip": "192.168.1.100"}'`;

export default function NodesPage() {
  const [nodes, setNodes] = useState<NodeInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [expandedNodeId, setExpandedNodeId] = useState<string | null>(null);
  const [showAddModal, setShowAddModal] = useState(false);
  const [copied, setCopied] = useState(false);

  const fetchData = useCallback(async () => {
    try {
      const data = await api.getNodes();
      setNodes(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to fetch nodes');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  const handleSSEMessage = useCallback((event: string) => {
    if (event === 'node.update') {
      fetchData();
    }
  }, [fetchData]);

  useSSE('/api/v1/events', {
    onMessage: handleSSEMessage,
    enabled: true,
  });

  const handleCopyCommand = async () => {
    try {
      await navigator.clipboard.writeText(registrationCommand);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // Fallback for older browsers
    }
  };

  if (loading) {
    return (
      <div className="space-y-6">
        <div>
          <h2 className="text-2xl font-bold text-slate-100">GPU Nodes</h2>
          <p className="text-slate-400 mt-1">Manage and monitor cluster nodes</p>
        </div>
        <div className="bg-slate-800/50 backdrop-blur border border-slate-700/50 rounded-xl p-6 animate-pulse">
          <div className="h-10 bg-slate-700/50 rounded mb-4" />
          {[1, 2, 3].map(i => (
            <div key={i} className="h-12 bg-slate-700/30 rounded mb-2" />
          ))}
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-2xl font-bold text-slate-100">GPU Nodes</h2>
          <p className="text-slate-400 mt-1">Manage and monitor cluster nodes</p>
        </div>
        <button
          type="button"
          onClick={() => setShowAddModal(true)}
          className="inline-flex items-center gap-2 px-4 py-2 bg-emerald-500/10 text-emerald-400 border border-emerald-500/30 rounded-lg hover:bg-emerald-500/20 transition-colors text-sm font-medium"
        >
          <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" role="img" aria-label="Add icon">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 4v16m8-8H4" />
          </svg>
          Add Node
        </button>
      </div>

      {error && (
        <div className="bg-rose-500/10 border border-rose-500/30 rounded-xl p-4 flex items-start gap-3">
          <svg className="w-5 h-5 text-rose-500 mt-0.5 flex-shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" role="img" aria-label="Error icon">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-2.5L13.732 4c-.77-.833-1.964-.833-2.732 0L4.082 16.5c-.77.833.192 2.5 1.732 2.5z" />
          </svg>
          <div className="flex-1">
            <p className="text-rose-400 text-sm font-medium">Failed to load nodes</p>
            <p className="text-rose-300/70 text-xs mt-1">{error}</p>
          </div>
          <button
            type="button"
            onClick={() => setError(null)}
            className="text-rose-400 hover:text-rose-300 text-sm font-medium flex-shrink-0"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Node Table */}
      <div className="bg-slate-800/50 backdrop-blur border border-slate-700/50 rounded-xl overflow-hidden">
        {nodes.length === 0 ? (
          <div className="text-center py-16">
            <svg className="w-12 h-12 mx-auto text-slate-600 mb-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M5 12h14M5 12a2 2 0 01-2-2V6a2 2 0 012-2h14a2 2 0 012 2v4a2 2 0 01-2 2M5 12a2 2 0 00-2 2v4a2 2 0 002 2h14a2 2 0 002-2v-4a2 2 0 00-2-2" />
            </svg>
            <p className="text-slate-400 font-medium">No nodes registered</p>
            <p className="text-slate-500 text-sm mt-1">Click "Add Node" to register your first GPU node</p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-slate-700/50">
                  <th className="text-left py-3 px-4 text-slate-400 font-medium">Hostname</th>
                  <th className="text-left py-3 px-4 text-slate-400 font-medium">IP</th>
                  <th className="text-left py-3 px-4 text-slate-400 font-medium hidden lg:table-cell">Location</th>
                  <th className="text-left py-3 px-4 text-slate-400 font-medium">GPU Model</th>
                  <th className="text-left py-3 px-4 text-slate-400 font-medium">Status</th>
                  <th className="text-left py-3 px-4 text-slate-400 font-medium hidden md:table-cell">VRAM</th>
                  <th className="text-left py-3 px-4 text-slate-400 font-medium hidden xl:table-cell">CPU/RAM</th>
                  <th className="text-left py-3 px-4 text-slate-400 font-medium">Actions</th>
                </tr>
              </thead>
              <tbody>
                {nodes.map(node => (
                  <>
                    <tr
                      key={node.id}
                      className="border-b border-slate-700/30 hover:bg-slate-700/20 transition-colors cursor-pointer"
                      onClick={() => setExpandedNodeId(expandedNodeId === node.id ? null : node.id)}
                    >
                      <td className="py-3 px-4 font-medium text-slate-100">{node.hostname}</td>
                      <td className="py-3 px-4 text-slate-400 font-mono text-xs">{node.ip}</td>
                      <td className="py-3 px-4 text-slate-400 hidden lg:table-cell">{node.location || '—'}</td>
                      <td className="py-3 px-4 text-slate-300">{node.gpu_model || '—'}</td>
                      <td className="py-3 px-4">
                        <StatusBadge status={node.status} size="sm" />
                      </td>
                      <td className="py-3 px-4 hidden md:table-cell">
                        <span className="font-mono text-xs text-slate-300">
                          {node.vram_used ? `${node.vram_used} MB` : '—'}
                        </span>
                      </td>
                      <td className="py-3 px-4 hidden xl:table-cell">
                        <span className="text-xs text-slate-400">
                          {node.cpu_cores ? `${node.cpu_cores} cores` : '—'}
                          {node.ram_total ? ` / ${Math.round(node.ram_total / 1024)} GB` : ''}
                        </span>
                      </td>
                      <td className="py-3 px-4">
                        <button className="text-slate-400 hover:text-slate-200 transition-colors">
                          <svg className={`w-4 h-4 transition-transform ${expandedNodeId === node.id ? 'rotate-180' : ''}`} fill="none" viewBox="0 0 24 24" stroke="currentColor">
                            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
                          </svg>
                        </button>
                      </td>
                    </tr>
                    {/* Expanded GPU Details */}
                    {expandedNodeId === node.id && node.gpus && node.gpus.length > 0 && (
                      <tr>
                        <td colSpan={8} className="py-0 px-4">
                          <div className="bg-slate-900/50 border-t border-slate-700/30 p-4">
                            <h4 className="text-xs font-medium text-slate-400 mb-3">GPU Details</h4>
                            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                              {node.gpus.map(gpu => (
                                <div key={gpu.id} className="bg-slate-800/50 rounded-lg p-3 border border-slate-700/30">
                                  <div className="flex items-center justify-between mb-2">
                                    <span className="text-sm font-medium text-slate-200">GPU {gpu.id}</span>
                                    <span className="text-xs text-slate-500">{gpu.name}</span>
                                  </div>
                                  <div className="space-y-2">
                                    <div>
                                      <div className="flex justify-between text-xs mb-1">
                                        <span className="text-slate-400">Utilization</span>
                                        <span className="text-slate-300 font-mono">{gpu.utilization}%</span>
                                      </div>
                                      <div className="h-1 bg-slate-700/50 rounded-full overflow-hidden">
                                        <div
                                          className="h-full rounded-full bg-emerald-500 transition-all"
                                          style={{ width: `${gpu.utilization}%` }}
                                        />
                                      </div>
                                    </div>
                                    <div>
                                      <div className="flex justify-between text-xs mb-1">
                                        <span className="text-slate-400">VRAM</span>
                                        <span className="text-slate-300 font-mono">
                                          {gpu.vram_used} / {gpu.vram_total} MB
                                        </span>
                                      </div>
                                      <div className="h-1 bg-slate-700/50 rounded-full overflow-hidden">
                                        <div
                                          className={`h-full rounded-full transition-all ${
                                            gpu.vram_used / gpu.vram_total > 0.9 ? 'bg-rose-500' : 'bg-amber-500'
                                          }`}
                                          style={{ width: `${(gpu.vram_used / gpu.vram_total) * 100}%` }}
                                        />
                                      </div>
                                    </div>
                                    <div className="flex justify-between text-xs">
                                      <span className="text-slate-400">Temperature</span>
                                      <span className={`font-mono ${gpu.temperature > 80 ? 'text-rose-400' : 'text-slate-300'}`}>
                                        {gpu.temperature}°C
                                      </span>
                                    </div>
                                  </div>
                                </div>
                              ))}
                            </div>
                          </div>
                        </td>
                      </tr>
                    )}
                  </>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Add Node Modal */}
      <Modal isOpen={showAddModal} onClose={() => setShowAddModal(false)} title="Add New Node">
        <div className="space-y-4">
          <p className="text-sm text-slate-400">
            Run this command on your GPU node to register it with the cluster:
          </p>
          <div className="relative">
            <pre className="bg-slate-950 border border-slate-700/50 rounded-lg p-4 text-xs font-mono text-slate-300 overflow-x-auto whitespace-pre-wrap">
              {registrationCommand}
            </pre>
            <button
              onClick={handleCopyCommand}
              className="absolute top-2 right-2 p-1.5 rounded-md bg-slate-800 hover:bg-slate-700 transition-colors text-slate-400 hover:text-slate-200"
              title="Copy to clipboard"
            >
              {copied ? (
                <svg className="w-4 h-4 text-emerald-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
                </svg>
              ) : (
                <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z" />
                </svg>
              )}
            </button>
          </div>
          <p className="text-xs text-slate-500">
            The node will appear in the table once it connects successfully.
          </p>
        </div>
      </Modal>
    </div>
  );
}
