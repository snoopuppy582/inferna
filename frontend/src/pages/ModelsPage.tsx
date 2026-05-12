import { useState, useEffect, useCallback } from 'react';
import { api, ModelInfo, DeploymentInfo, NodeInfo } from '../lib/api';
import { useSSE } from '../hooks/useSSE';
import { StatusBadge } from '../components/StatusBadge';
import { Modal } from '../components/Modal';

function formatParams(params?: number): string {
  if (!params) return '—';
  if (params >= 1e9) return `${(params / 1e9).toFixed(1)}B`;
  if (params >= 1e6) return `${(params / 1e6).toFixed(1)}M`;
  return params.toString();
}

function formatVram(mb?: number): string {
  if (!mb) return '—';
  if (mb >= 1024) return `${(mb / 1024).toFixed(1)} GB`;
  return `${mb} MB`;
}

export default function ModelsPage() {
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [deployments, setDeployments] = useState<DeploymentInfo[]>([]);
  const [nodes, setNodes] = useState<NodeInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showDeployModal, setShowDeployModal] = useState(false);
  const [deployForm, setDeployForm] = useState({
    modelId: '',
    nodeId: '',
    quantization: 'none',
    tensorParallelSize: '1',
  });
  const [deploying, setDeploying] = useState(false);

  const fetchData = useCallback(async () => {
    try {
      const [modelsData, deploymentsData, nodesData] = await Promise.all([
        api.getModels(),
        api.getDeployments(),
        api.getNodes(),
      ]);
      setModels(modelsData);
      setDeployments(deploymentsData);
      setNodes(nodesData);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to fetch data');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  const handleSSEMessage = useCallback((event: string) => {
    if (event === 'deployment.update' || event === 'node.update') {
      fetchData();
    }
  }, [fetchData]);

  useSSE('/api/v1/events', {
    onMessage: handleSSEMessage,
    enabled: true,
  });

  const handleDeploy = async () => {
    if (!deployForm.modelId || !deployForm.nodeId) return;

    setDeploying(true);
    try {
      await api.deployModel({
        model_id: deployForm.modelId,
        node_id: deployForm.nodeId,
        engine_config: {
          quantization: deployForm.quantization,
          tensor_parallel_size: parseInt(deployForm.tensorParallelSize, 10),
        },
      });
      setShowDeployModal(false);
      setDeployForm({ modelId: '', nodeId: '', quantization: 'none', tensorParallelSize: '1' });
      fetchData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to deploy model');
    } finally {
      setDeploying(false);
    }
  };

  const handleDeleteDeployment = async (id: string) => {
    try {
      await api.deleteDeployment(id);
      fetchData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to stop deployment');
    }
  };

  if (loading) {
    return (
      <div className="space-y-6">
        <div>
          <h2 className="text-2xl font-bold text-slate-100">Model Registry</h2>
          <p className="text-slate-400 mt-1">Deploy and manage AI models across the cluster</p>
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
          <h2 className="text-2xl font-bold text-slate-100">Model Registry</h2>
          <p className="text-slate-400 mt-1">Deploy and manage AI models across the cluster</p>
        </div>
        <button
          type="button"
          onClick={() => setShowDeployModal(true)}
          className="inline-flex items-center gap-2 px-4 py-2 bg-emerald-500/10 text-emerald-400 border border-emerald-500/30 rounded-lg hover:bg-emerald-500/20 transition-colors text-sm font-medium"
        >
          <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" role="img" aria-label="Add icon">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 4v16m8-8H4" />
          </svg>
          Deploy New Model
        </button>
      </div>

      {error && (
        <div className="bg-rose-500/10 border border-rose-500/30 rounded-xl p-4 flex items-start gap-3">
          <svg className="w-5 h-5 text-rose-500 mt-0.5 flex-shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" role="img" aria-label="Error icon">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-2.5L13.732 4c-.77-.833-1.964-.833-2.732 0L4.082 16.5c-.77.833.192 2.5 1.732 2.5z" />
          </svg>
          <div className="flex-1">
            <p className="text-rose-400 text-sm font-medium">Operation failed</p>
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

      {/* Registered Models Table */}
      <div className="bg-slate-800/50 backdrop-blur border border-slate-700/50 rounded-xl overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-700/50">
          <h3 className="text-sm font-medium text-slate-300">Registered Models</h3>
        </div>
        {models.length === 0 ? (
          <div className="text-center py-12">
            <p className="text-slate-500 text-sm">No models registered</p>
            <p className="text-slate-600 text-xs mt-1">Add models to the registry to deploy them</p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-slate-700/50">
                  <th className="text-left py-3 px-4 text-slate-400 font-medium">Name</th>
                  <th className="text-left py-3 px-4 text-slate-400 font-medium hidden md:table-cell">HF Repo</th>
                  <th className="text-left py-3 px-4 text-slate-400 font-medium">Format</th>
                  <th className="text-left py-3 px-4 text-slate-400 font-medium hidden sm:table-cell">Params</th>
                  <th className="text-left py-3 px-4 text-slate-400 font-medium hidden lg:table-cell">VRAM Req</th>
                </tr>
              </thead>
              <tbody>
                {models.map(model => (
                  <tr key={model.id} className="border-b border-slate-700/30 hover:bg-slate-700/20 transition-colors">
                    <td className="py-3 px-4 font-medium text-slate-100">{model.name}</td>
                    <td className="py-3 px-4 text-slate-400 font-mono text-xs hidden md:table-cell">{model.hf_repo || '—'}</td>
                    <td className="py-3 px-4">
                      <span className="inline-flex px-2 py-0.5 rounded text-xs font-medium bg-slate-700/50 text-slate-300">
                        {model.format}
                      </span>
                    </td>
                    <td className="py-3 px-4 text-slate-300 font-mono text-xs hidden sm:table-cell">
                      {formatParams(model.params)}
                    </td>
                    <td className="py-3 px-4 text-slate-300 font-mono text-xs hidden lg:table-cell">
                      {formatVram(model.vram_required)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Active Deployments Table */}
      <div className="bg-slate-800/50 backdrop-blur border border-slate-700/50 rounded-xl overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-700/50">
          <h3 className="text-sm font-medium text-slate-300">Active Deployments</h3>
        </div>
        {deployments.length === 0 ? (
          <div className="text-center py-12">
            <p className="text-slate-500 text-sm">No active deployments</p>
            <p className="text-slate-600 text-xs mt-1">Deploy a model to get started</p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-slate-700/50">
                  <th className="text-left py-3 px-4 text-slate-400 font-medium">Model</th>
                  <th className="text-left py-3 px-4 text-slate-400 font-medium hidden md:table-cell">Node</th>
                  <th className="text-left py-3 px-4 text-slate-400 font-medium">Status</th>
                  <th className="text-left py-3 px-4 text-slate-400 font-medium hidden sm:table-cell">Started</th>
                  <th className="text-left py-3 px-4 text-slate-400 font-medium">Actions</th>
                </tr>
              </thead>
              <tbody>
                {deployments.map(deployment => (
                  <tr key={deployment.id} className="border-b border-slate-700/30 hover:bg-slate-700/20 transition-colors">
                    <td className="py-3 px-4 font-medium text-slate-100">{deployment.model_name}</td>
                    <td className="py-3 px-4 text-slate-400 hidden md:table-cell">{deployment.node_hostname}</td>
                    <td className="py-3 px-4">
                      <StatusBadge status={deployment.status} size="sm" />
                    </td>
                    <td className="py-3 px-4 text-slate-400 text-xs hidden sm:table-cell">
                      {deployment.started_at ? new Date(deployment.started_at).toLocaleString() : '—'}
                    </td>
                    <td className="py-3 px-4">
                      <button
                        onClick={() => handleDeleteDeployment(deployment.id)}
                        className="text-rose-400 hover:text-rose-300 transition-colors text-xs font-medium"
                      >
                        Stop
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Deploy Modal */}
      <Modal isOpen={showDeployModal} onClose={() => setShowDeployModal(false)} title="Deploy New Model">
        <div className="space-y-4">
          <div>
            <label className="block text-sm font-medium text-slate-300 mb-1.5">Model</label>
            <select
              value={deployForm.modelId}
              onChange={e => setDeployForm(prev => ({ ...prev, modelId: e.target.value }))}
              className="w-full bg-slate-950 border border-slate-700/50 rounded-lg px-3 py-2 text-sm text-slate-200 focus:outline-none focus:border-emerald-500/50"
            >
              <option value="">Select a model...</option>
              {models.map(m => (
                <option key={m.id} value={m.id}>{m.name}</option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-sm font-medium text-slate-300 mb-1.5">Target Node</label>
            <select
              value={deployForm.nodeId}
              onChange={e => setDeployForm(prev => ({ ...prev, nodeId: e.target.value }))}
              className="w-full bg-slate-950 border border-slate-700/50 rounded-lg px-3 py-2 text-sm text-slate-200 focus:outline-none focus:border-emerald-500/50"
            >
              <option value="">Select a node...</option>
              {nodes.filter(n => n.status === 'online').map(n => (
                <option key={n.id} value={n.id}>{n.hostname} ({n.gpu_model})</option>
              ))}
            </select>
          </div>

          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="block text-sm font-medium text-slate-300 mb-1.5">Quantization</label>
              <select
                value={deployForm.quantization}
                onChange={e => setDeployForm(prev => ({ ...prev, quantization: e.target.value }))}
                className="w-full bg-slate-950 border border-slate-700/50 rounded-lg px-3 py-2 text-sm text-slate-200 focus:outline-none focus:border-emerald-500/50"
              >
                <option value="none">None</option>
                <option value="awq">AWQ</option>
                <option value="gptq">GPTQ</option>
                <option value="squeezellm">SqueezeLLM</option>
              </select>
            </div>

            <div>
              <label className="block text-sm font-medium text-slate-300 mb-1.5">Tensor Parallel</label>
              <select
                value={deployForm.tensorParallelSize}
                onChange={e => setDeployForm(prev => ({ ...prev, tensorParallelSize: e.target.value }))}
                className="w-full bg-slate-950 border border-slate-700/50 rounded-lg px-3 py-2 text-sm text-slate-200 focus:outline-none focus:border-emerald-500/50"
              >
                <option value="1">1x</option>
                <option value="2">2x</option>
                <option value="4">4x</option>
                <option value="8">8x</option>
              </select>
            </div>
          </div>

          <button
            onClick={handleDeploy}
            disabled={deploying || !deployForm.modelId || !deployForm.nodeId}
            className="w-full py-2.5 bg-emerald-500 hover:bg-emerald-600 disabled:bg-slate-700 disabled:text-slate-500 text-white rounded-lg text-sm font-medium transition-colors"
          >
            {deploying ? 'Deploying...' : 'Deploy Model'}
          </button>
        </div>
      </Modal>
    </div>
  );
}
