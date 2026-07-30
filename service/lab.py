"""Pkl model adapter and correlated telemetry builder."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, Mapping


ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "model" / "endpoints.pkl"
DEFAULTS = {
    "requestCount": 12_000,
    "spansPerRequest": 8,
    "rolloutPercent": 40,
    "batchSize": 512,
    "traceOverrideEnabled": True,
    "overrideIncludesPath": False,
    "prefixEnabled": True,
}
LIMITS = {
    "requestCount": (1_000, 100_000),
    "spansPerRequest": (1, 20),
    "rolloutPercent": (0, 100),
    "batchSize": (64, 2_048),
}

TRACE_ID = "73f10b9d42a6428da1fb437fa99b271e"
SPAN_ID = "af218ccb81f2d7a0"


def _integer(raw: Mapping[str, Any], name: str) -> int:
    low, high = LIMITS[name]
    try:
        value = int(raw.get(name, DEFAULTS[name]))
    except (TypeError, ValueError):
        value = DEFAULTS[name]
    return max(low, min(high, value))


def _boolean(raw: Mapping[str, Any], name: str) -> bool:
    value = raw.get(name, DEFAULTS[name])
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off"}:
        return False
    return bool(DEFAULTS[name])


def normalize_params(raw: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        "requestCount": _integer(raw, "requestCount"),
        "spansPerRequest": _integer(raw, "spansPerRequest"),
        "rolloutPercent": _integer(raw, "rolloutPercent"),
        "batchSize": _integer(raw, "batchSize"),
        "traceOverrideEnabled": _boolean(raw, "traceOverrideEnabled"),
        "overrideIncludesPath": _boolean(raw, "overrideIncludesPath"),
        "prefixEnabled": _boolean(raw, "prefixEnabled"),
    }


def _pkl_binary() -> str:
    configured = os.environ.get("PKL_BIN")
    if configured:
        return configured
    found = shutil.which("pkl")
    if found:
        return found
    raise RuntimeError("Pkl runtime not found; install Pkl 0.32.1")


def run_model(raw: Mapping[str, Any]) -> Dict[str, Any]:
    params = normalize_params(raw)
    command = [_pkl_binary(), "eval", "-f", "json"]
    for name, value in params.items():
        encoded = str(value).lower() if isinstance(value, bool) else str(value)
        command.extend(["-p", f"{name}={encoded}"])
    command.append(str(MODEL))
    completed = subprocess.run(
        command,
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
        timeout=5,
    )
    result = json.loads(completed.stdout)
    result["engine"] = {
        "language": "Pkl",
        "runtime": "Pkl 0.32.1",
        "model": "model/endpoints.pkl",
    }
    return result


def _attribute(key: str, value: Any) -> Dict[str, Any]:
    if isinstance(value, bool):
        encoded = {"boolValue": value}
    elif isinstance(value, int):
        encoded = {"intValue": str(value)}
    else:
        encoded = {"stringValue": str(value)}
    return {"key": key, "value": encoded}


def _metric(
    name: str,
    description: str,
    unit: str,
    value: int,
    signal: str = "traces",
) -> Dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "unit": unit,
        "gauge": {
            "dataPoints": [
                {
                    "asInt": str(value),
                    "timeUnixNano": "1785443400000000000",
                    "attributes": [
                        _attribute("signal", signal),
                        _attribute("service.name", "checkout-api"),
                    ],
                }
            ]
        },
    }


def build_telemetry(model: Mapping[str, Any]) -> Dict[str, Any]:
    traces_signal = model["signals"]["traces"]
    metrics_signal = model["signals"]["metrics"]
    logs_signal = model["signals"]["logs"]
    summary = model["summary"]
    config = model["configuration"]

    span_attributes = [
        _attribute("otel.signal", "traces"),
        _attribute("otel.exporter.otlp.endpoint.source", traces_signal["source"]),
        _attribute("server.address", "collector.example"),
        _attribute("url.full", traces_signal["endpoint"]),
        _attribute("http.response.status_code", traces_signal["statusCode"]),
        _attribute("otel.exporter.endpoint.path_valid", traces_signal["pathValid"]),
        _attribute("otel.exporter.rejected_spans", summary["rejectedSpans"]),
    ]
    traces = {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [
                        _attribute("service.name", "otel-exporter-diagnostic"),
                        _attribute("deployment.environment.name", "production"),
                    ]
                },
                "scopeSpans": [
                    {
                        "scope": {
                            "name": "otlp-endpoint-path-lab",
                            "version": "1.0.0",
                        },
                        "spans": [
                            {
                                "traceId": TRACE_ID,
                                "spanId": SPAN_ID,
                                "name": "OTLP/HTTP POST traces",
                                "kind": 3,
                                "startTimeUnixNano": "1785443400000000000",
                                "endTimeUnixNano": "1785443400037000000",
                                "attributes": span_attributes,
                                "events": [
                                    {
                                        "timeUnixNano": "1785443400036000000",
                                        "name": "export.path.mismatch",
                                        "attributes": [
                                            _attribute(
                                                "endpoint.actual",
                                                traces_signal["endpoint"],
                                            ),
                                            _attribute(
                                                "endpoint.expected",
                                                traces_signal["expectedEndpoint"],
                                            ),
                                            _attribute(
                                                "configuration.precedence",
                                                config["precedence"],
                                            ),
                                        ],
                                    }
                                ],
                                "status": {
                                    "code": 2 if traces_signal["statusCode"] != 200 else 1,
                                    "message": (
                                        "collector returned 404 for pathless traces endpoint"
                                        if traces_signal["statusCode"] != 200
                                        else ""
                                    ),
                                },
                            }
                        ],
                    }
                ],
            }
        ]
    }

    metric_values = [
        _metric(
            "lab.otlp.trace.coverage",
            "Accepted trace coverage across the rollout.",
            "bp",
            summary["traceCoverageBps"],
        ),
        _metric(
            "lab.otlp.export.rejected_spans",
            "Spans rejected because the trace endpoint path did not exist.",
            "{span}",
            summary["rejectedSpans"],
        ),
        _metric(
            "lab.otlp.export.path_valid",
            "Whether the resolved endpoint matches the collector route.",
            "1",
            int(traces_signal["pathValid"]),
        ),
        _metric(
            "lab.otlp.export.path_valid",
            "Whether the resolved endpoint matches the collector route.",
            "1",
            int(metrics_signal["pathValid"]),
            "metrics",
        ),
        _metric(
            "lab.otlp.export.path_valid",
            "Whether the resolved endpoint matches the collector route.",
            "1",
            int(logs_signal["pathValid"]),
            "logs",
        ),
        _metric(
            "lab.otlp.export.rejected_batches",
            "Trace export batches rejected with HTTP 404.",
            "{batch}",
            summary["rejectedBatches"],
        ),
    ]
    metrics = {
        "resourceMetrics": [
            {
                "resource": {
                    "attributes": [
                        _attribute("service.name", "otel-exporter-diagnostic")
                    ]
                },
                "scopeMetrics": [
                    {
                        "scope": {
                            "name": "otlp-endpoint-path-lab",
                            "version": "1.0.0",
                        },
                        "metrics": metric_values,
                    }
                ],
            }
        ]
    }

    log_records = []
    for signal_name, signal in model["signals"].items():
        failed = signal["statusCode"] != 200
        log_records.append(
            {
                "timeUnixNano": "1785443400038000000",
                "observedTimeUnixNano": "1785443400039000000",
                "severityNumber": 17 if failed else 9,
                "severityText": "ERROR" if failed else "INFO",
                "body": {
                    "stringValue": (
                        f"OTLP {signal_name} export returned {signal['statusCode']}"
                    )
                },
                "traceId": TRACE_ID,
                "spanId": SPAN_ID,
                "attributes": [
                    _attribute("otel.signal", signal_name),
                    _attribute("url.full", signal["endpoint"]),
                    _attribute("http.response.status_code", signal["statusCode"]),
                    _attribute("otel.exporter.endpoint.source", signal["source"]),
                    _attribute("otel.exporter.endpoint.path_policy", signal["pathPolicy"]),
                ],
            }
        )
    logs = {
        "resourceLogs": [
            {
                "resource": {
                    "attributes": [
                        _attribute("service.name", "otel-exporter-diagnostic")
                    ]
                },
                "scopeLogs": [
                    {
                        "scope": {
                            "name": "otlp-endpoint-path-lab",
                            "version": "1.0.0",
                        },
                        "logRecords": log_records,
                    }
                ],
            }
        ]
    }

    return {
        "traces": traces,
        "metrics": metrics,
        "logs": logs,
        "correlation": {
            "traceId": TRACE_ID,
            "spanId": SPAN_ID,
            "generalEndpoint": config["OTEL_EXPORTER_OTLP_ENDPOINT"],
            "traceOverride": config["OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"],
            "effectiveTraceEndpoint": traces_signal["endpoint"],
            "expectedTraceEndpoint": traces_signal["expectedEndpoint"],
        },
    }
