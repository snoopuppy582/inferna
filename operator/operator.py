"""Inferna Kubernetes Operator.

Manages InfernaCluster, InfernaWorker, and InfernaModel custom resources.
Uses the kopf framework for event-driven reconciliation.
"""

import kopf
import logging

logger = logging.getLogger("inferna-operator")


# ---------------------------------------------------------------------------
# InfernaCluster
# ---------------------------------------------------------------------------

@kopf.on.create("inferna.io", "v1alpha1", "infernaclusters")
def create_cluster(spec, name, namespace, logger, **kwargs):
    """Handle InfernaCluster creation — deploy server Deployment + Service.

    This is a v1alpha1 stub. Production reconciliation would create:
      - A Deployment for the Inferna server
      - A Service to expose the server API
      - Optional ConfigMap for configuration
    """
    replicas = spec.get("replicas", 1)
    version = spec.get("version", "latest")
    database = spec.get("database", "sqlite+aiosqlite:///./data/inferna.db")

    logger.info(
        "Creating InfernaCluster: %s (replicas=%d, version=%s, namespace=%s)",
        name, replicas, version, namespace,
    )
    logger.info("Database: %s", database)

    return {
        "status": "created",
        "cluster-name": name,
        "replicas": replicas,
        "version": version,
    }


@kopf.on.update("inferna.io", "v1alpha1", "infernaclusters")
def update_cluster(spec, old, new, name, namespace, logger, **kwargs):
    """Handle InfernaCluster updates — rollout new version or scale."""
    logger.info("Updating InfernaCluster: %s (namespace=%s)", name, namespace)
    return {"status": "updated", "cluster-name": name}


@kopf.on.delete("inferna.io", "v1alpha1", "infernaclusters")
def delete_cluster(spec, name, namespace, logger, **kwargs):
    """Handle InfernaCluster deletion — cleanup child resources."""
    logger.info("Deleting InfernaCluster: %s (namespace=%s)", name, namespace)


# ---------------------------------------------------------------------------
# InfernaWorker
# ---------------------------------------------------------------------------

@kopf.on.create("inferna.io", "v1alpha1", "infernaworkers")
def create_worker(spec, name, namespace, logger, **kwargs):
    """Handle InfernaWorker creation — deploy worker StatefulSet with GPU.

    Requires 'clusterRef' to identify the parent cluster.
    This is a v1alpha1 stub. Production reconciliation would create:
      - A StatefulSet with GPU resource requests
      - NodeSelector for GPU-enabled nodes
      - Service for worker-to-server communication
    """
    cluster_ref = spec.get("clusterRef")
    if not cluster_ref:
        raise kopf.PermanentError(
            f"InfernaWorker {name}: 'clusterRef' is required"
        )

    gpu_count = spec.get("gpuCount", 1)
    node_name = spec.get("nodeName")

    logger.info(
        "Creating InfernaWorker: %s for cluster %s (gpuCount=%d, namespace=%s)",
        name, cluster_ref, gpu_count, namespace,
    )
    if node_name:
        logger.info("Worker will be pinned to node: %s", node_name)

    return {
        "status": "created",
        "worker-name": name,
        "cluster-ref": cluster_ref,
        "gpu-count": gpu_count,
    }


@kopf.on.update("inferna.io", "v1alpha1", "infernaworkers")
def update_worker(spec, old, new, name, namespace, logger, **kwargs):
    """Handle InfernaWorker updates."""
    logger.info("Updating InfernaWorker: %s (namespace=%s)", name, namespace)
    return {"status": "updated", "worker-name": name}


@kopf.on.delete("inferna.io", "v1alpha1", "infernaworkers")
def delete_worker(spec, name, namespace, logger, **kwargs):
    """Handle InfernaWorker deletion."""
    logger.info("Deleting InfernaWorker: %s (namespace=%s)", name, namespace)


# ---------------------------------------------------------------------------
# InfernaModel
# ---------------------------------------------------------------------------

@kopf.on.create("inferna.io", "v1alpha1", "infernamodels")
def create_model(spec, name, namespace, logger, **kwargs):
    """Handle InfernaModel creation — register model via API.

    Requires 'hfRepoId' to identify the Hugging Face model repository.
    This is a v1alpha1 stub. Production reconciliation would:
      - Call the Inferna API to register the model
      - Optionally trigger a deployment
    """
    hf_repo_id = spec.get("hfRepoId")
    if not hf_repo_id:
        raise kopf.PermanentError(
            f"InfernaModel {name}: 'hfRepoId' is required"
        )

    engine = spec.get("engine", "vllm")
    required_vram = spec.get("requiredVRAM")

    logger.info(
        "Registering model: %s (hfRepoId=%s, engine=%s, namespace=%s)",
        name, hf_repo_id, engine, namespace,
    )
    if required_vram:
        logger.info("Required VRAM: %d GB", required_vram)

    return {
        "status": "registered",
        "model-name": name,
        "hf-repo-id": hf_repo_id,
        "engine": engine,
    }


@kopf.on.update("inferna.io", "v1alpha1", "infernamodels")
def update_model(spec, old, new, name, namespace, logger, **kwargs):
    """Handle InfernaModel updates."""
    logger.info("Updating InfernaModel: %s (namespace=%s)", name, namespace)
    return {"status": "updated", "model-name": name}


@kopf.on.delete("inferna.io", "v1alpha1", "infernamodels")
def delete_model(spec, name, namespace, logger, **kwargs):
    """Handle InfernaModel deletion."""
    logger.info("Deleting InfernaModel: %s (namespace=%s)", name, namespace)
