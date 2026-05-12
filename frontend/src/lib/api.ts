export interface NodeInfo {
  id: string;
  hostname: string;
  ip: string;
  location?: string;
  status: 'online' | 'offline' | 'busy' | 'degraded';
  gpu_model?: string;
  gpu_count?: number;
  vram_total?: number;
  vram_used?: number;
  cpu_cores?: number;
  ram_total?: number;
  gpus?: Array<{
    id: number;
    name: string;
    utilization: number;
    vram_used: number;
    vram_total: number;
    temperature: number;
  }>;
}

export interface ModelInfo {
  id: string;
  name: string;
  hf_repo?: string;
  format: string;
  params?: number;
  vram_required?: number;
}

export interface DeploymentInfo {
  id: string;
  model_id: string;
  model_name: string;
  node_id: string;
  node_hostname: string;
  status: 'running' | 'deploying' | 'failed' | 'pending';
  started_at?: string;
  engine_config?: Record<string, unknown>;
}

export interface ClusterStatus {
  total_nodes: number;
  online_nodes: number;
  total_gpus: number;
  models_running: number;
  status: 'healthy' | 'degraded' | 'offline';
}

export interface AlertEvent {
  id: string;
  type: string;
  message: string;
  level: 'info' | 'warning' | 'error';
  timestamp: string;
}

const BASE_URL = '/api/v1'

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE_URL}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  })

  if (!response.ok) {
    const error = await response.json().catch(() => ({ message: response.statusText }))
    throw new Error(error.message || `HTTP ${response.status}`)
  }

  return response.json()
}

export const api = {
  getNodes: () => request<NodeInfo[]>('/nodes'),
  getModels: () => request<ModelInfo[]>('/models'),
  getDeployments: () => request<DeploymentInfo[]>('/deployments'),
  getNode: (id: string) => request<NodeInfo>(`/nodes/${id}`),
  getNodeMetrics: (id: string) => request<Array<{ timestamp: string; value: number }>>(`/nodes/${id}/metrics`),
  getModel: (id: string) => request<ModelInfo>(`/models/${id}`),
  registerNode: (data: unknown) =>
    request<any>('/nodes', { method: 'POST', body: JSON.stringify(data) }),
  deployModel: (data: unknown) =>
    request<any>('/deployments', { method: 'POST', body: JSON.stringify(data) }),
  deleteDeployment: (id: string) =>
    request<any>(`/deployments/${id}`, { method: 'DELETE' }),
  getClusterStatus: () => request<ClusterStatus>('/cluster/status'),
}
