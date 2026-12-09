# flake8: noqa

# import apis into api package
from vpcloud_client.api.audit_api import AuditAPI
from vpcloud_client.api.cluster_validation_api import ClusterValidationAPI
from vpcloud_client.api.clusters_api import ClustersAPI
from vpcloud_client.api.fleet_operations_api import FleetOperationsAPI
from vpcloud_client.api.fleets_api import FleetsAPI
from vpcloud_client.api.kubernetes_api import KubernetesAPI
from vpcloud_client.api.kubernetes_audit_api import KubernetesAuditAPI
from vpcloud_client.api.logs_api import LogsAPI
from vpcloud_client.api.machine_images_api import MachineImagesAPI
from vpcloud_client.api.metrics_api import MetricsAPI
from vpcloud_client.api.monitoring_api import MonitoringAPI
from vpcloud_client.api.node_operations_api import NodeOperationsAPI
from vpcloud_client.api.nodes_api import NodesAPI
from vpcloud_client.api.ssh_keys_api import SSHKeysAPI
from vpcloud_client.api.storage_api import StorageAPI


import typing as _typing

if not _typing.TYPE_CHECKING:
    import warnings as _warnings

    _API_CLASSES = frozenset({
        "AuditAPI",
        "ClusterValidationAPI",
        "ClustersAPI",
        "FleetOperationsAPI",
        "FleetsAPI",
        "KubernetesAPI",
        "KubernetesAuditAPI",
        "LogsAPI",
        "MachineImagesAPI",
        "MetricsAPI",
        "MonitoringAPI",
        "NodeOperationsAPI",
        "NodesAPI",
        "SSHKeysAPI",
        "StorageAPI",
    })

    def __getattr__(name):
        # Keep old *Api names working with a warning during migration.
        new = name[:-3] + "API" if name.endswith("Api") else None
        if new in _API_CLASSES:
            _warnings.warn(
                f"{__name__}.{name} is deprecated; use {new}.",
                DeprecationWarning,
                stacklevel=2,
            )
            return globals()[new]
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
