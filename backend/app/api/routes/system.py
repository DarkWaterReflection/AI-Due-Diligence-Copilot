"""GET /health and GET /metrics — operational endpoints.

``/health`` reports liveness plus a best-effort readiness probe of each service
dependency (built lazily; a service that cannot construct is reported ``down``
without failing the whole probe). ``/metrics`` projects the observability
registry into the spec's metric set.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ...core.config import Settings
from ...core.container import Container
from ...core.observability import MetricsRegistry
from ...models.api import ComponentHealth, HealthResponse, MetricsResponse
from ..deps import container, metrics, settings

router = APIRouter(tags=["system"])

# Service accessors probed by the readiness check.
_PROBES = ("rag", "llm", "ingestion", "financial", "risk", "missing_info")


@router.get("/health", response_model=HealthResponse)
async def health(
    cfg: Settings = Depends(settings),
    box: Container = Depends(container),
) -> HealthResponse:
    components: dict[str, ComponentHealth] = {}
    overall = ComponentHealth.ok
    for name in _PROBES:
        try:
            getattr(box, name)()
            components[name] = ComponentHealth.ok
        except Exception:  # noqa: BLE001 - a down dependency degrades, not fails
            components[name] = ComponentHealth.down
            overall = ComponentHealth.degraded
    # An unset LLM key is a common, expected local state — surface it clearly.
    if not cfg.anthropic_api_key:
        components["anthropic_api_key"] = ComponentHealth.degraded
        if overall == ComponentHealth.ok:
            overall = ComponentHealth.degraded
    return HealthResponse(
        status=overall, version=cfg.version, components=components
    )


@router.get("/metrics", response_model=MetricsResponse)
async def get_metrics_endpoint(
    obs: MetricsRegistry = Depends(metrics),
) -> MetricsResponse:
    return obs.snapshot()
