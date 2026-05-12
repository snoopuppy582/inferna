# Kubernetes Deployment

Deploy Inferna on Kubernetes using the kopf-based operator and Helm chart.

## Architecture

The Inferna Kubernetes Operator manages three custom resource types:

| Resource | Short Name | Purpose |
|----------|-----------|---------|
| `InfernaCluster` | `ic` | Deploy and manage the Inferna server (API + gRPC) |
| `InfernaWorker` | `iw` | Deploy GPU workers attached to a cluster |
| `InfernaModel` | `im` | Register models for inference |

All resources belong to the `inferna.io/v1alpha1` API group.

## Prerequisites

- Kubernetes 1.22+
- Helm 3.8+

## Installation

### 1. Install Custom Resource Definitions (CRDs)

Apply the CRDs to your cluster before deploying the operator:

```bash
kubectl apply -f operator/crds/
```

This registers three CRDs:

- `infernaclusters.inferna.io`
- `infernaworkers.inferna.io`
- `infernamodels.inferna.io`

### 2. Deploy the Operator via Helm

```bash
helm install inferna-operator ./operator/chart/
```

Verify the operator pod is running:

```bash
kubectl get pods -l app.kubernetes.io/name=inferna-operator
```

### 3. Customize the Installation (Optional)

Override default values with a custom `values.yaml`:

```bash
helm install inferna-operator ./operator/chart/ \
  --values my-values.yaml
```

Available configuration options (see [values.yaml](../operator/chart/values.yaml) for full reference):

| Parameter | Default | Description |
|-----------|---------|-------------|
| `replicaCount` | `1` | Number of operator replicas |
| `image.repository` | `ghcr.io/inferna/inferna-operator` | Operator image |
| `image.tag` | `latest` | Image tag |
| `image.pullPolicy` | `IfNotPresent` | Image pull policy |
| `serviceAccount.create` | `true` | Create service account |
| `rbac.create` | `true` | Create ClusterRole + binding |

## Usage Examples

### Deploy an Inferna Cluster

```bash
kubectl apply -f - <<EOF
apiVersion: inferna.io/v1alpha1
kind: InfernaCluster
metadata:
  name: my-cluster
spec:
  version: latest
  database: sqlite+aiosqlite:///./data/inferna.db
EOF
```

Check status:

```bash
kubectl get infernaclusters
kubectl describe infernacluster my-cluster
```

### Add a GPU Worker

```bash
kubectl apply -f - <<EOF
apiVersion: inferna.io/v1alpha1
kind: InfernaWorker
metadata:
  name: gpu-worker-1
spec:
  clusterRef: my-cluster
  gpuCount: 1
  nodeName: gpu-node-01
EOF
```

Notes:

- `clusterRef` must match an existing `InfernaCluster` name
- `gpuCount` specifies the number of GPUs to allocate
- `nodeName` is optional — pin worker to a specific node

### Register a Model

```bash
kubectl apply -f - <<EOF
apiVersion: inferna.io/v1alpha1
kind: InfernaModel
metadata:
  name: qwen-7b
spec:
  hfRepoId: Qwen/Qwen2.5-7B-Instruct
  requiredVRAM: 16
  engine: vllm
EOF
```

Supported engines: `vllm` (default), `sglang`.

## Operator Development

### Build the Operator Image

```bash
docker build -t ghcr.io/inferna/inferna-operator:latest ./operator/
```

### Run Locally (without Kubernetes)

The operator can be run against any cluster with a valid kubeconfig:

```bash
pip install -r operator/requirements.txt
kopf run operator/operator.py
```

### Testing the Operator

```bash
# Dry-run with kopf
kopf run operator/operator.py --verbose
```

## Troubleshooting

**Operator pod crashes on startup:**

Ensure CRDs are installed first:

```bash
kubectl apply -f operator/crds/
```

**InfernaCluster stuck in Creating:**

Check operator logs:

```bash
kubectl logs -l app.kubernetes.io/name=inferna-operator
```

**RBAC errors in logs:**

Verify the ClusterRole has the necessary permissions (check `operator/chart/templates/rbac.yaml`).

## Uninstallation

```bash
helm uninstall inferna-operator
kubectl delete -f operator/crds/
```

> **Warning**: Deleting CRDs will also delete all custom resources. If you want to keep your clusters, delete resources first:
>
> ```bash
> kubectl delete infernaclusters --all
> kubectl delete infernaworkers --all
> kubectl delete infernamodels --all
> helm uninstall inferna-operator
> kubectl delete -f operator/crds/
> ```
