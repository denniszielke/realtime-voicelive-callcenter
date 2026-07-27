"""Shared Application Insights / OpenTelemetry bootstrap.

Both call-answering apps (`src/realtime-app`, `src/voicelive-app`) and the
hosted agent (`src/agents/bike-support`) call `configure_observability()`
once at startup so every request, outbound SDK call (to ACS, AI Foundry,
Storage) and log line is exported to Application Insights automatically --
no hand-rolled span/metric plumbing (tasks.md: "make sure that the code is
instrumented and can be observed via application insights").
"""

from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)

# Azure SDK + Azure Monitor exporter loggers that emit a line per outbound HTTP
# call and per telemetry batch ("Request URL...", "Transmission succeeded...").
# Left at INFO they drown out the app's own logs, so we pin them to WARNING.
_NOISY_LOGGERS = (
    "azure.core.pipeline.policies.http_logging_policy",
    "azure.monitor.opentelemetry.exporter",
    "azure.identity",
)


def _silence_noisy_loggers() -> None:
    for name in _NOISY_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)


def configure_observability(service_name: str) -> None:
    """Configure standard logging plus, when available, Azure Monitor OpenTelemetry.

    Reads ``APPLICATIONINSIGHTS_CONNECTION_STRING`` from the environment (see
    `.env.example`). When it isn't set (e.g. local development without an
    Azure Monitor resource), this only sets up console logging so the app
    still runs -- it does not fail startup.
    """
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )
    _silence_noisy_loggers()

    connection_string = os.environ.get("APPLICATIONINSIGHTS_CONNECTION_STRING")
    if not connection_string:
        logger.warning(
            "APPLICATIONINSIGHTS_CONNECTION_STRING is not set; telemetry for "
            "%s will only be visible in local console logs.",
            service_name,
        )
        return

    # Imported lazily so services that (for local dev) skip App Insights don't
    # need the package installed either.
    from azure.monitor.opentelemetry import configure_azure_monitor
    from opentelemetry.sdk.resources import Resource

    configure_azure_monitor(
        connection_string=connection_string,
        resource=Resource.create({"service.name": service_name}),
    )
    # configure_azure_monitor re-touches Azure SDK logging, so re-silence after it.
    _silence_noisy_loggers()
    logger.info("Application Insights telemetry configured for %s", service_name)
