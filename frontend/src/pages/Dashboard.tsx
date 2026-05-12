import { useState, useEffect, useCallback } from 'react';
import { api, ClusterStatus, AlertEvent } from '../lib/api';
import { useSSE } from '../hooks/useSSE';
import { MetricChart } from '../components/MetricChart';
import { NodeCard } from '../components/NodeCard';
import { StatusBadge } from '../components/StatusBadge';

interface NodeData {
  id: string;
  hostname: string;
  gpu_model: string;
  status: 'online' | 'offline' | 'busy' | 'degraded';
  vram_used: number;
  vram_total: number;
}

function SkeletonCard() {
  return (
    <div className="bg-slate-800/50 backdrop-blur border border-slate-700/50 rounded-xl p-5 animate-pulse">
      <div className="h-4 bg-slate-700/50 rounded w-24 mb-3" />
      <div className="h-8 bg-slate-700/50 rounded w-16" />
    </div>
  );
}

export default function Dashboard() {
  const [clusterStatus, setClusterStatus] = useState<ClusterStatus | null>(null);
  const [nodes, setNodes] = useState<NodeData[]>([]);
  const [alerts, setAlerts] = useState<AlertEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [gpuUtilData, setGpuUtilData] = useState<Array<{ timestamp: string; value: number }>>([]);
  const [vramData, setVramData] = useState<Array<{ timestamp: string; value: number }>>([]);

  const fetchData = useCallback(async () => {
    try {
      const [status, nodesData] = await Promise.all([
        api.getClusterStatus(),
        api.getNodes(),
      ]);
      setClusterStatus(status);
      setNodes(nodesData as NodeData[]);

      // Generate mock chart data for MVP
      const now = Date.now();
      const mockGpuUtil = Array.from({ length: 12 }, (_, i) => ({
        timestamp: new Date(now - (11 - i) * 5 * 60 * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
        value: Math.round(45 + Math.random() * 40),
      }));
      const mockVram = Array.from({ length: 12 }, (_, i) => ({
        timestamp: new Date(now - (11 - i) * 5 * 60 * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
        value: Math.round(30 + Math.random() * 50),
      }));
      setGpuUtilData(mockGpuUtil);
      setVramData(mockVram);
    } catch {
      // Silently handle errors for MVP
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  const handleSSEMessage = useCallback((event: string, data: unknown) => {
    if (event === 'node.update') {
      fetchData();
    }
    if (event === 'cluster.alert') {
      const alert = data as AlertEvent;
      setAlerts(prev => [alert, ...prev].slice(0, 10));
    }
  }, [fetchData]);

  useSSE('/api/v1/events', {
    onMessage: handleSSEMessage,
    enabled: true,
  });

  const clusterStatusColor = clusterStatus?.status === 'healthy' ? 'online' : clusterStatus?.status === 'degraded' ? 'degraded' : 'offline';

  if (loading) {
    return (
      <div className="space-y-6">
        <div>
          <h2 className="text-2xl font-bold text-slate-100">Dashboard</h2>
          <p className="text-slate-400 mt-1">Cluster overview and real-time metrics</p>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {[1, 2, 3, 4].map(i => <SkeletonCard key={i} />)}
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="bg-slate-800/50 backdrop-blur border border-slate-700/50 rounded-xl p-4 h-72 animate-pulse" />
          <div className="bg-slate-800/50 backdrop-blur border border-slate-700/50 rounded-xl p-4 h-72 animate-pulse" />
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-slate-100">Dashboard</h2>
        <p className="text-slate-400 mt-1">Cluster overview and real-time metrics</p>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-slate-800/50 backdrop-blur border border-slate-700/50 rounded-xl p-5">
          <p className="text-sm text-slate-400">Total Nodes</p>
          <p className="text-3xl font-mono font-bold text-slate-100 mt-2">
            {clusterStatus?.total_nodes ?? 0}
          </p>
          <p className="text-xs text-slate-500 mt-1">
            {clusterStatus?.online_nodes ?? 0} online
          </p>
        </div>

        <div className="bg-slate-800/50 backdrop-blur border border-slate-700/50 rounded-xl p-5">
          <p className="text-sm text-slate-400">Total GPUs</p>
          <p className="text-3xl font-mono font-bold text-slate-100 mt-2">
            {clusterStatus?.total_gpus ?? 0}
          </p>
        </div>

        <div className="bg-slate-800/50 backdrop-blur border border-slate-700/50 rounded-xl p-5">
          <p className="text-sm text-slate-400">Models Running</p>
          <p className="text-3xl font-mono font-bold text-emerald-400 mt-2">
            {clusterStatus?.models_running ?? 0}
          </p>
        </div>

        <div className="bg-slate-800/50 backdrop-blur border border-slate-700/50 rounded-xl p-5">
          <p className="text-sm text-slate-400">Cluster Status</p>
          <div className="mt-2">
            <StatusBadge status={clusterStatusColor} />
          </div>
        </div>
      </div>

      {/* Charts Row */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <MetricChart
          data={gpuUtilData}
          color="#10b981"
          title="GPU Utilization"
          unit="%"
        />
        <MetricChart
          data={vramData}
          color="#f59e0b"
          title="VRAM Usage"
          unit="%"
        />
      </div>

      {/* Bottom Row: Recent Nodes + Alerts */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* Recent Nodes */}
        <div className="lg:col-span-2 bg-slate-800/50 backdrop-blur border border-slate-700/50 rounded-xl p-5">
          <h3 className="text-sm font-medium text-slate-400 mb-4">Cluster Nodes</h3>
          {nodes.length === 0 ? (
            <div className="text-center py-8">
              <p className="text-slate-500 text-sm">No nodes registered yet</p>
              <p className="text-slate-600 text-xs mt-1">Register a node to get started</p>
            </div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {nodes.slice(0, 6).map(node => (
                <NodeCard
                  key={node.id}
                  hostname={node.hostname}
                  gpuModel={node.gpu_model || 'Unknown'}
                  status={node.status}
                  vramUsed={node.vram_used || 0}
                  vramTotal={node.vram_total || 0}
                />
              ))}
            </div>
          )}
        </div>

        {/* Recent Alerts */}
        <div className="bg-slate-800/50 backdrop-blur border border-slate-700/50 rounded-xl p-5">
          <h3 className="text-sm font-medium text-slate-400 mb-4">Recent Alerts</h3>
          {alerts.length === 0 ? (
            <div className="text-center py-8">
              <p className="text-slate-500 text-sm">No alerts</p>
              <p className="text-slate-600 text-xs mt-1">Cluster is running smoothly</p>
            </div>
          ) : (
            <div className="space-y-3">
              {alerts.map((alert, i) => (
                <div key={`${alert.timestamp}-${i}`} className="flex items-start gap-3 p-3 rounded-lg bg-slate-900/50 border border-slate-700/30">
                  <span className={`mt-1 w-2 h-2 rounded-full flex-shrink-0 ${
                    alert.level === 'error' ? 'bg-rose-500' : alert.level === 'warning' ? 'bg-amber-500' : 'bg-emerald-500'
                  }`} />
                  <div className="min-w-0">
                    <p className="text-sm text-slate-300 truncate">{alert.message}</p>
                    <p className="text-xs text-slate-500 mt-0.5">
                      {new Date(alert.timestamp).toLocaleTimeString()}
                    </p>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
