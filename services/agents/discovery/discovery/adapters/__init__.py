"""Job source adapter implementations."""

from .base import AdapterConfig, AdapterFetchError, JobSourceAdapter, infer_work_mode, strip_html
from .greenhouse import GreenhouseAdapter, GreenhouseConfig
from .jobicy import JobicyAdapter, JobicyConfig
from .lever import LeverAdapter, LeverConfig
from .manual import ManualImportAdapter, ManualJobInput
from .remotive import RemotiveAdapter, RemotiveConfig

__all__ = [
    "AdapterConfig",
    "AdapterFetchError",
    "GreenhouseAdapter",
    "GreenhouseConfig",
    "JobSourceAdapter",
    "JobicyAdapter",
    "JobicyConfig",
    "LeverAdapter",
    "LeverConfig",
    "ManualImportAdapter",
    "ManualJobInput",
    "RemotiveAdapter",
    "RemotiveConfig",
    "infer_work_mode",
    "strip_html",
]
