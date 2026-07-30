import unittest

from service.lab import build_telemetry, normalize_params, run_model


class ModelTests(unittest.TestCase):
    def test_default_override_fails_only_traces(self):
        result = run_model({})
        self.assertEqual(result["engine"]["language"], "Pkl")
        self.assertEqual(result["signals"]["traces"]["statusCode"], 404)
        self.assertEqual(result["signals"]["metrics"]["statusCode"], 200)
        self.assertEqual(result["signals"]["logs"]["statusCode"], 200)
        self.assertEqual(result["summary"]["rejectedSpans"], 38_400)
        self.assertEqual(result["summary"]["traceCoverageBps"], 6_000)
        self.assertEqual(result["summary"]["healthySignals"], 2)

    def test_general_endpoint_appends_trace_path(self):
        result = run_model({"traceOverrideEnabled": False})
        traces = result["signals"]["traces"]
        self.assertEqual(
            traces["endpoint"],
            "https://collector.example:4318/otel/v1/traces",
        )
        self.assertEqual(traces["source"], "OTEL_EXPORTER_OTLP_ENDPOINT")
        self.assertEqual(traces["pathPolicy"], "append-v1-traces")
        self.assertEqual(traces["statusCode"], 200)
        self.assertEqual(result["summary"]["traceCoverageBps"], 10_000)

    def test_complete_signal_override_is_used_as_is_and_succeeds(self):
        result = run_model(
            {"traceOverrideEnabled": True, "overrideIncludesPath": True}
        )
        traces = result["signals"]["traces"]
        self.assertEqual(traces["source"], "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
        self.assertEqual(traces["pathPolicy"], "used-as-is")
        self.assertEqual(
            traces["endpoint"],
            "https://collector.example:4318/otel/v1/traces",
        )
        self.assertTrue(traces["pathValid"])
        self.assertEqual(result["summary"]["rejectedSpans"], 0)

    def test_collector_prefix_is_preserved_for_all_general_paths(self):
        result = run_model(
            {"traceOverrideEnabled": False, "prefixEnabled": False}
        )
        self.assertEqual(
            result["signals"]["traces"]["endpoint"],
            "https://collector.example:4318/v1/traces",
        )
        self.assertEqual(
            result["signals"]["metrics"]["endpoint"],
            "https://collector.example:4318/v1/metrics",
        )
        self.assertEqual(
            result["signals"]["logs"]["endpoint"],
            "https://collector.example:4318/v1/logs",
        )

    def test_rollout_scales_rejected_spans(self):
        result = run_model(
            {
                "requestCount": 20_000,
                "spansPerRequest": 5,
                "rolloutPercent": 25,
                "batchSize": 256,
            }
        )
        self.assertEqual(result["summary"]["totalSpans"], 100_000)
        self.assertEqual(result["summary"]["rejectedSpans"], 25_000)
        self.assertEqual(result["summary"]["traceCoverageBps"], 7_500)
        self.assertEqual(result["summary"]["rejectedBatches"], 98)

    def test_inputs_are_clamped_and_booleans_are_parsed(self):
        params = normalize_params(
            {
                "requestCount": "999999",
                "spansPerRequest": "-4",
                "rolloutPercent": "wat",
                "batchSize": "4",
                "traceOverrideEnabled": "off",
                "overrideIncludesPath": "yes",
            }
        )
        self.assertEqual(params["requestCount"], 100_000)
        self.assertEqual(params["spansPerRequest"], 1)
        self.assertEqual(params["rolloutPercent"], 40)
        self.assertEqual(params["batchSize"], 64)
        self.assertFalse(params["traceOverrideEnabled"])
        self.assertTrue(params["overrideIncludesPath"])


class TelemetryTests(unittest.TestCase):
    def setUp(self):
        self.model = run_model({})
        self.telemetry = build_telemetry(self.model)

    def test_payload_contains_correlated_traces_metrics_and_logs(self):
        correlation = self.telemetry["correlation"]
        span = self.telemetry["traces"]["resourceSpans"][0]["scopeSpans"][0]["spans"][0]
        records = self.telemetry["logs"]["resourceLogs"][0]["scopeLogs"][0]["logRecords"]
        self.assertEqual(span["traceId"], correlation["traceId"])
        self.assertTrue(all(record["traceId"] == correlation["traceId"] for record in records))
        self.assertEqual({record["severityText"] for record in records}, {"ERROR", "INFO"})

    def test_metrics_distinguish_path_health_by_signal(self):
        metrics = self.telemetry["metrics"]["resourceMetrics"][0]["scopeMetrics"][0]["metrics"]
        names = [metric["name"] for metric in metrics]
        self.assertIn("lab.otlp.trace.coverage", names)
        self.assertIn("lab.otlp.export.rejected_spans", names)
        self.assertEqual(names.count("lab.otlp.export.path_valid"), 3)

    def test_correlation_keeps_actual_and_expected_destinations(self):
        correlation = self.telemetry["correlation"]
        self.assertEqual(correlation["effectiveTraceEndpoint"], correlation["traceOverride"])
        self.assertNotEqual(
            correlation["effectiveTraceEndpoint"],
            correlation["expectedTraceEndpoint"],
        )
        self.assertTrue(correlation["expectedTraceEndpoint"].endswith("/v1/traces"))


if __name__ == "__main__":
    unittest.main()
