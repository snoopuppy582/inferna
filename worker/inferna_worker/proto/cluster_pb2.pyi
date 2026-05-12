from google.protobuf.internal import containers as _containers
from google.protobuf.internal import enum_type_wrapper as _enum_type_wrapper
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class ModelStatus(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    PENDING: _ClassVar[ModelStatus]
    DOWNLOADING: _ClassVar[ModelStatus]
    LOADING: _ClassVar[ModelStatus]
    READY: _ClassVar[ModelStatus]
    FAILED: _ClassVar[ModelStatus]
    UNLOADING: _ClassVar[ModelStatus]

PENDING: ModelStatus
DOWNLOADING: ModelStatus
LOADING: ModelStatus
READY: ModelStatus
FAILED: ModelStatus
UNLOADING: ModelStatus

class GPUInfo(_message.Message):
    __slots__ = ("model", "vram_total_gb", "vram_used_gb", "util_percent", "uuid")
    MODEL_FIELD_NUMBER: _ClassVar[int]
    VRAM_TOTAL_GB_FIELD_NUMBER: _ClassVar[int]
    VRAM_USED_GB_FIELD_NUMBER: _ClassVar[int]
    UTIL_PERCENT_FIELD_NUMBER: _ClassVar[int]
    UUID_FIELD_NUMBER: _ClassVar[int]
    model: str
    vram_total_gb: float
    vram_used_gb: float
    util_percent: float
    uuid: str
    def __init__(
        self,
        model: _Optional[str] = ...,
        vram_total_gb: _Optional[float] = ...,
        vram_used_gb: _Optional[float] = ...,
        util_percent: _Optional[float] = ...,
        uuid: _Optional[str] = ...,
    ) -> None: ...

class NodeInfo(_message.Message):
    __slots__ = ("hostname", "ip", "geolocation", "gpu_info", "cpu_cores", "ram_gb", "cuda_version")
    HOSTNAME_FIELD_NUMBER: _ClassVar[int]
    IP_FIELD_NUMBER: _ClassVar[int]
    GEOLOCATION_FIELD_NUMBER: _ClassVar[int]
    GPU_INFO_FIELD_NUMBER: _ClassVar[int]
    CPU_CORES_FIELD_NUMBER: _ClassVar[int]
    RAM_GB_FIELD_NUMBER: _ClassVar[int]
    CUDA_VERSION_FIELD_NUMBER: _ClassVar[int]
    hostname: str
    ip: str
    geolocation: str
    gpu_info: _containers.RepeatedCompositeFieldContainer[GPUInfo]
    cpu_cores: int
    ram_gb: float
    cuda_version: str
    def __init__(
        self,
        hostname: _Optional[str] = ...,
        ip: _Optional[str] = ...,
        geolocation: _Optional[str] = ...,
        gpu_info: _Optional[_Iterable[_Union[GPUInfo, _Mapping]]] = ...,
        cpu_cores: _Optional[int] = ...,
        ram_gb: _Optional[float] = ...,
        cuda_version: _Optional[str] = ...,
    ) -> None: ...

class RegisterRequest(_message.Message):
    __slots__ = ("node_info", "registration_token")
    NODE_INFO_FIELD_NUMBER: _ClassVar[int]
    REGISTRATION_TOKEN_FIELD_NUMBER: _ClassVar[int]
    node_info: NodeInfo
    registration_token: str
    def __init__(
        self,
        node_info: _Optional[_Union[NodeInfo, _Mapping]] = ...,
        registration_token: _Optional[str] = ...,
    ) -> None: ...

class RegisterResponse(_message.Message):
    __slots__ = ("node_id", "accepted", "message")
    NODE_ID_FIELD_NUMBER: _ClassVar[int]
    ACCEPTED_FIELD_NUMBER: _ClassVar[int]
    MESSAGE_FIELD_NUMBER: _ClassVar[int]
    node_id: str
    accepted: bool
    message: str
    def __init__(
        self, node_id: _Optional[str] = ..., accepted: bool = ..., message: _Optional[str] = ...
    ) -> None: ...

class MetricSnapshot(_message.Message):
    __slots__ = (
        "gpu_util_percent",
        "vram_used_gb",
        "vram_total_gb",
        "cpu_percent",
        "ram_used_gb",
        "timestamp",
    )
    GPU_UTIL_PERCENT_FIELD_NUMBER: _ClassVar[int]
    VRAM_USED_GB_FIELD_NUMBER: _ClassVar[int]
    VRAM_TOTAL_GB_FIELD_NUMBER: _ClassVar[int]
    CPU_PERCENT_FIELD_NUMBER: _ClassVar[int]
    RAM_USED_GB_FIELD_NUMBER: _ClassVar[int]
    TIMESTAMP_FIELD_NUMBER: _ClassVar[int]
    gpu_util_percent: float
    vram_used_gb: float
    vram_total_gb: float
    cpu_percent: float
    ram_used_gb: float
    timestamp: int
    def __init__(
        self,
        gpu_util_percent: _Optional[float] = ...,
        vram_used_gb: _Optional[float] = ...,
        vram_total_gb: _Optional[float] = ...,
        cpu_percent: _Optional[float] = ...,
        ram_used_gb: _Optional[float] = ...,
        timestamp: _Optional[int] = ...,
    ) -> None: ...

class Command(_message.Message):
    __slots__ = ("type", "payload", "command_id")
    TYPE_FIELD_NUMBER: _ClassVar[int]
    PAYLOAD_FIELD_NUMBER: _ClassVar[int]
    COMMAND_ID_FIELD_NUMBER: _ClassVar[int]
    type: str
    payload: str
    command_id: str
    def __init__(
        self,
        type: _Optional[str] = ...,
        payload: _Optional[str] = ...,
        command_id: _Optional[str] = ...,
    ) -> None: ...

class HeartbeatRequest(_message.Message):
    __slots__ = ("node_id", "metrics")
    NODE_ID_FIELD_NUMBER: _ClassVar[int]
    METRICS_FIELD_NUMBER: _ClassVar[int]
    node_id: str
    metrics: MetricSnapshot
    def __init__(
        self,
        node_id: _Optional[str] = ...,
        metrics: _Optional[_Union[MetricSnapshot, _Mapping]] = ...,
    ) -> None: ...

class HeartbeatResponse(_message.Message):
    __slots__ = ("received", "pending_commands")
    RECEIVED_FIELD_NUMBER: _ClassVar[int]
    PENDING_COMMANDS_FIELD_NUMBER: _ClassVar[int]
    received: bool
    pending_commands: _containers.RepeatedCompositeFieldContainer[Command]
    def __init__(
        self,
        received: bool = ...,
        pending_commands: _Optional[_Iterable[_Union[Command, _Mapping]]] = ...,
    ) -> None: ...

class DeployModelRequest(_message.Message):
    __slots__ = ("node_id", "model_id", "hf_repo_id", "engine_config_json", "deployment_id")
    NODE_ID_FIELD_NUMBER: _ClassVar[int]
    MODEL_ID_FIELD_NUMBER: _ClassVar[int]
    HF_REPO_ID_FIELD_NUMBER: _ClassVar[int]
    ENGINE_CONFIG_JSON_FIELD_NUMBER: _ClassVar[int]
    DEPLOYMENT_ID_FIELD_NUMBER: _ClassVar[int]
    node_id: str
    model_id: str
    hf_repo_id: str
    engine_config_json: str
    deployment_id: str
    def __init__(
        self,
        node_id: _Optional[str] = ...,
        model_id: _Optional[str] = ...,
        hf_repo_id: _Optional[str] = ...,
        engine_config_json: _Optional[str] = ...,
        deployment_id: _Optional[str] = ...,
    ) -> None: ...

class DeployModelResponse(_message.Message):
    __slots__ = ("accepted", "status", "message")
    ACCEPTED_FIELD_NUMBER: _ClassVar[int]
    STATUS_FIELD_NUMBER: _ClassVar[int]
    MESSAGE_FIELD_NUMBER: _ClassVar[int]
    accepted: bool
    status: ModelStatus
    message: str
    def __init__(
        self,
        accepted: bool = ...,
        status: _Optional[_Union[ModelStatus, str]] = ...,
        message: _Optional[str] = ...,
    ) -> None: ...

class LogRequest(_message.Message):
    __slots__ = ("node_id", "deployment_id")
    NODE_ID_FIELD_NUMBER: _ClassVar[int]
    DEPLOYMENT_ID_FIELD_NUMBER: _ClassVar[int]
    node_id: str
    deployment_id: str
    def __init__(
        self, node_id: _Optional[str] = ..., deployment_id: _Optional[str] = ...
    ) -> None: ...

class LogEntry(_message.Message):
    __slots__ = ("line", "timestamp", "stream")
    LINE_FIELD_NUMBER: _ClassVar[int]
    TIMESTAMP_FIELD_NUMBER: _ClassVar[int]
    STREAM_FIELD_NUMBER: _ClassVar[int]
    line: str
    timestamp: int
    stream: str
    def __init__(
        self,
        line: _Optional[str] = ...,
        timestamp: _Optional[int] = ...,
        stream: _Optional[str] = ...,
    ) -> None: ...

class GetStatusRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetStatusResponse(_message.Message):
    __slots__ = ("node_info", "active_deployments")
    NODE_INFO_FIELD_NUMBER: _ClassVar[int]
    ACTIVE_DEPLOYMENTS_FIELD_NUMBER: _ClassVar[int]
    node_info: NodeInfo
    active_deployments: _containers.RepeatedScalarFieldContainer[str]
    def __init__(
        self,
        node_info: _Optional[_Union[NodeInfo, _Mapping]] = ...,
        active_deployments: _Optional[_Iterable[str]] = ...,
    ) -> None: ...

class UnloadModelRequest(_message.Message):
    __slots__ = ("node_id", "deployment_id")
    NODE_ID_FIELD_NUMBER: _ClassVar[int]
    DEPLOYMENT_ID_FIELD_NUMBER: _ClassVar[int]
    node_id: str
    deployment_id: str
    def __init__(
        self, node_id: _Optional[str] = ..., deployment_id: _Optional[str] = ...
    ) -> None: ...

class UnloadModelResponse(_message.Message):
    __slots__ = ("success", "message")
    SUCCESS_FIELD_NUMBER: _ClassVar[int]
    MESSAGE_FIELD_NUMBER: _ClassVar[int]
    success: bool
    message: str
    def __init__(self, success: bool = ..., message: _Optional[str] = ...) -> None: ...
