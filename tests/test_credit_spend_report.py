"""Read-only operator credit spend report tool forwards query params and surfaces 403."""
import json
import unittest

import httpx
from mcp.server.fastmcp.exceptions import ToolError

from somanylemons_mcp.task_bridge import TASK_TOOL_NAMES, invoke_task, task_schemas
from somanylemons_mcp.task_tools.client import (
    CREDIT_SPEND_REPORT_PATH,
    TaskApiClient,
    TaskApiConfig,
    TaskApiError,
)

REPORT = {
    "timezone": "America/Chicago",
    "window": {"start": "2026-12-26T05:00:00-06:00", "end": "2026-12-27T05:00:00-06:00"},
    "summary": {
        "credits": 4,
        "usd_cost": None,
        "cost_basis": "missing_unit_rate",
        "previous_credits": 2,
        "day_over_day_delta": 2,
        "day_over_day_pct_change": 100.0,
    },
    "daily": {
        "credits": 4,
        "usd_cost": None,
        "cost_basis": "missing_unit_rate",
        "previous_credits": 2,
        "day_over_day_delta": 2,
        "day_over_day_pct_change": 100.0,
    },
    "mtd": {
        "credits": 12,
        "usd_cost": None,
        "cost_basis": "missing_unit_rate",
        "previous_credits": 0,
        "day_over_day_delta": 12,
        "day_over_day_pct_change": None,
    },
    "accounts": [
        {
            "account_id": 7,
            "account_name": "Tenant Org",
            "credits": 4,
            "usd_cost": None,
            "cost_basis": "missing_unit_rate",
            "share_of_total": 1.0,
            "spike": False,
            "spike_pct_above_trailing": 0.0,
        }
    ],
    "campaigns": [
        {
            "campaign_id": 12,
            "campaign_name": "Texas outreach",
            "account_id": 7,
            "status": "active",
            "credits": 4,
            "usd_cost": None,
            "cost_basis": "missing_unit_rate",
            "prospects_processed": 3,
            "spike": False,
            "spike_pct_above_trailing": 0.0,
        }
    ],
    "signal_types": [
        {
            "signal_type": "in_market",
            "signal_key": "in_market",
            "run_count": 2,
            "credits": 4,
            "usd_cost": None,
            "cost_basis": "missing_unit_rate",
            "spike": False,
            "spike_pct_above_trailing": 0.0,
        }
    ],
    "anomalies": [],
    "pagination": {"limit": 50, "offset": 0, "accounts_total": 1, "campaigns_total": 1},
}


class CreditSpendReportToolTests(unittest.IsolatedAsyncioTestCase):
    async def _call(self, arguments, response, status=200):
        calls = []

        def handler(request):
            calls.append(request)
            return httpx.Response(status, json=response)

        result = await invoke_task(
            "get_credit_spend_report",
            arguments,
            api_url="https://example.com",
            api_key="operator-key",
            transport=httpx.MockTransport(handler),
        )
        return calls, result

    @staticmethod
    def _payload(result):
        content = result[0] if isinstance(result, tuple) else result
        return json.loads(content[0].text)

    async def test_tool_is_registered_as_strictly_read_only(self):
        tools = {tool.name: tool for tool in await task_schemas()}
        self.assertIn("get_credit_spend_report", TASK_TOOL_NAMES)
        tool = tools["get_credit_spend_report"]
        self.assertTrue(tool.annotations.readOnlyHint)
        self.assertFalse(tool.annotations.destructiveHint)
        self.assertTrue(tool.annotations.idempotentHint)
        self.assertEqual(tool.annotations.title, "Get credit spend report")
        self.assertEqual(tool.inputSchema.get("required", []), [])
        self.assertEqual(
            set(tool.inputSchema["properties"]),
            {
                "start_date",
                "end_date",
                "timezone",
                "account_id",
                "campaign_id",
                "signal_type",
                "limit",
                "offset",
            },
        )
        self.assertEqual(tool.inputSchema["properties"]["timezone"]["default"], "America/Chicago")
        self.assertEqual(tool.inputSchema["properties"]["limit"]["default"], 50)
        self.assertEqual(tool.inputSchema["properties"]["limit"]["maximum"], 200)
        self.assertEqual(
            set(tool.inputSchema["properties"]["signal_type"]["anyOf"][0]["enum"]),
            {
                "in_market",
                "news_website_event",
                "contact_enrichment",
                "verification",
                "ai_email_generation",
                "other",
            },
        )
        self.assertIn("HTTP 403", tool.description)
        self.assertIn("can_view_all", tool.description)
        self.assertNotIn("\u2014", tool.description)

    async def test_default_call_forwards_timezone_limit_and_offset(self):
        calls, result = await self._call({}, {"success": True, "data": REPORT})
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].method, "GET")
        self.assertEqual(calls[0].url.path, CREDIT_SPEND_REPORT_PATH)
        self.assertEqual(
            dict(calls[0].url.params),
            {"timezone": "America/Chicago", "limit": "50", "offset": "0"},
        )
        self.assertEqual(calls[0].headers["x-api-key"], "operator-key")
        payload = self._payload(result)
        self.assertEqual(payload["summary"]["credits"], 4)
        self.assertEqual(payload["daily"]["credits"], 4)
        self.assertEqual(payload["mtd"]["credits"], 12)
        self.assertEqual(payload["accounts"][0]["account_id"], 7)
        self.assertEqual(payload["campaigns"][0]["campaign_id"], 12)
        self.assertEqual(payload["signal_types"][0]["signal_type"], "in_market")
        self.assertEqual(payload["anomalies"], [])
        self.assertEqual(payload["pagination"]["limit"], 50)
        self.assertIsNone(payload["summary"]["usd_cost"])
        self.assertEqual(payload["summary"]["cost_basis"], "missing_unit_rate")

    async def test_optional_filters_are_forwarded(self):
        calls, result = await self._call(
            {
                "start_date": "2026-12-26",
                "end_date": "2026-12-27T05:00:00",
                "timezone": "UTC",
                "account_id": 7,
                "campaign_id": 12,
                "signal_type": "in_market",
                "limit": 25,
                "offset": 10,
            },
            {"success": True, "data": {**REPORT, "timezone": "UTC"}},
        )
        self.assertEqual(
            dict(calls[0].url.params),
            {
                "start_date": "2026-12-26",
                "end_date": "2026-12-27T05:00:00",
                "timezone": "UTC",
                "account_id": "7",
                "campaign_id": "12",
                "signal_type": "in_market",
                "limit": "25",
                "offset": "10",
            },
        )
        self.assertEqual(self._payload(result)["timezone"], "UTC")

    async def test_invalid_parameters_are_rejected_before_http(self):
        calls = []

        def handler(request):
            calls.append(request)
            return httpx.Response(200, json={"success": True, "data": REPORT})

        for arguments in (
            {"limit": 0},
            {"limit": 201},
            {"offset": -1},
            {"account_id": 0},
            {"campaign_id": 0},
            {"signal_type": "unknown"},
            {"timezone": ""},
            {"start_date": ""},
        ):
            with self.subTest(arguments=arguments), self.assertRaisesRegex(ToolError, "validation error"):
                await invoke_task(
                    "get_credit_spend_report",
                    arguments,
                    api_url="https://example.com",
                    api_key="operator-key",
                    transport=httpx.MockTransport(handler),
                )
        self.assertEqual(calls, [])

    async def test_http_403_is_surfaced_with_the_backend_detail(self):
        calls = []

        def handler(request):
            calls.append(request)
            return httpx.Response(
                403,
                json={"detail": "An operator API key with can_view_all is required."},
            )

        with self.assertRaises(Exception) as caught:
            await invoke_task(
                "get_credit_spend_report",
                {},
                api_url="https://example.com",
                api_key="tenant-key",
                transport=httpx.MockTransport(handler),
            )
        message = str(caught.exception)
        self.assertIn("HTTP 403", message)
        self.assertIn("An operator API key with can_view_all is required.", message)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].method, "GET")
        self.assertEqual(calls[0].url.path, CREDIT_SPEND_REPORT_PATH)

    async def test_client_allows_only_get_on_the_operator_report_path(self):
        calls = []

        def handler(request):
            calls.append(request)
            return httpx.Response(200, json={"success": True, "data": REPORT})

        client = TaskApiClient(
            TaskApiConfig("https://example.com", "operator-key", auth_scheme="X-API-Key"),
            transport=httpx.MockTransport(handler),
        )
        data = await client.request("GET", CREDIT_SPEND_REPORT_PATH, params={"limit": 50})
        self.assertEqual(data["summary"]["credits"], 4)
        self.assertEqual(calls[0].method, "GET")

        with self.assertRaisesRegex(TaskApiError, "read-only operator credit spend report"):
            await client.request("POST", CREDIT_SPEND_REPORT_PATH, body={})
        with self.assertRaisesRegex(TaskApiError, "read-only operator credit spend report"):
            await client.request("GET", "/api/v1/operator/other-report")
        self.assertEqual(len(calls), 1)
