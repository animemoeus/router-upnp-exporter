#!/usr/bin/env python3
"""Prometheus exporter that collects WAN metrics from a UPnP IGD router via `upnpc -s`."""

import os
import re
import signal
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("PORT", "9840"))
BIND_HOST = os.environ.get("BIND_HOST", "0.0.0.0")
UPNP_TIMEOUT = float(os.environ.get("UPNP_TIMEOUT", "8"))


def build_upnpc_command() -> list[str]:
    """Build the `upnpc` command line from environment variables."""
    cmd = ["upnpc"]
    multicast_if = os.environ.get("UPNP_MULTICAST_IF", "").strip()
    if multicast_if:
        cmd.extend(["-m", multicast_if])
    upnp_url = os.environ.get("UPNP_URL", "").strip()
    if upnp_url:
        cmd.extend(["-u", upnp_url])
    cmd.append("-s")
    return cmd


def parse_upnpc_output(output: str) -> dict[str, int]:
    """Parse `upnpc -s` stdout into integer metric values."""
    parsed: dict[str, int] = {}

    status_m = re.search(r"Status\s*:\s*(\w+),\s*uptime=(\d+)s", output)
    if status_m:
        parsed["connected"] = 1 if status_m.group(1).lower() == "connected" else 0
        parsed["uptime_seconds"] = int(status_m.group(2))

    bytes_m = re.search(r"Bytes:\s+Sent:\s+(\d+)\s+Recv:\s+(\d+)", output)
    if bytes_m:
        parsed["bytes_sent"] = int(bytes_m.group(1))
        parsed["bytes_received"] = int(bytes_m.group(2))

    pkts_m = re.search(r"Packets:\s+Sent:\s+(\d+)\s+Recv:\s+(\d+)", output)
    if pkts_m:
        parsed["packets_sent"] = int(pkts_m.group(1))
        parsed["packets_received"] = int(pkts_m.group(2))

    down_m = re.search(r"MaxBitRateDown\s*:\s*(\d+)\s*bps", output)
    if down_m:
        parsed["max_bitrate_down_bps"] = int(down_m.group(1))

    # Huawei EG8041V5 outputs `MaxBitRateUp 512000 bps` without a colon.
    up_m = re.search(r"MaxBitRateUp\s*:?\s*(\d+)\s*bps", output)
    if up_m:
        parsed["max_bitrate_up_bps"] = int(up_m.group(1))

    return parsed


def format_prometheus_metrics(parsed: dict[str, int], duration: float) -> str:
    """Format parsed UPnP metrics in Prometheus text exposition format (0.0.4)."""
    ok = 1 if ("connected" in parsed or "bytes_sent" in parsed) else 0
    lines = [
        "# HELP router_upnp_up Whether UPnP IGD scrape succeeded",
        "# TYPE router_upnp_up gauge",
        f"router_upnp_up {ok}",
        "# HELP router_upnp_scrape_duration_seconds Duration of the upnpc scrape in seconds",
        "# TYPE router_upnp_scrape_duration_seconds gauge",
        f"router_upnp_scrape_duration_seconds {duration:.4f}",
    ]

    if "connected" in parsed:
        lines.extend([
            "# HELP router_wan_connected WAN connection status (1=Connected)",
            "# TYPE router_wan_connected gauge",
            f"router_wan_connected {parsed['connected']}",
        ])

    if "uptime_seconds" in parsed:
        lines.extend([
            "# HELP router_wan_uptime_seconds WAN connection uptime in seconds",
            "# TYPE router_wan_uptime_seconds gauge",
            f"router_wan_uptime_seconds {parsed['uptime_seconds']}",
        ])

    if "bytes_sent" in parsed:
        lines.extend([
            "# HELP router_wan_bytes_sent_total Total WAN bytes sent",
            "# TYPE router_wan_bytes_sent_total counter",
            f"router_wan_bytes_sent_total {parsed['bytes_sent']}",
        ])

    if "bytes_received" in parsed:
        lines.extend([
            "# HELP router_wan_bytes_received_total Total WAN bytes received",
            "# TYPE router_wan_bytes_received_total counter",
            f"router_wan_bytes_received_total {parsed['bytes_received']}",
        ])

    if "packets_sent" in parsed:
        lines.extend([
            "# HELP router_wan_packets_sent_total Total WAN packets sent",
            "# TYPE router_wan_packets_sent_total counter",
            f"router_wan_packets_sent_total {parsed['packets_sent']}",
        ])

    if "packets_received" in parsed:
        lines.extend([
            "# HELP router_wan_packets_received_total Total WAN packets received",
            "# TYPE router_wan_packets_received_total counter",
            f"router_wan_packets_received_total {parsed['packets_received']}",
        ])

    if "max_bitrate_down_bps" in parsed:
        lines.extend([
            "# HELP router_wan_max_bitrate_down_bps Reported WAN downstream max bitrate in bps",
            "# TYPE router_wan_max_bitrate_down_bps gauge",
            f"router_wan_max_bitrate_down_bps {parsed['max_bitrate_down_bps']}",
        ])

    if "max_bitrate_up_bps" in parsed:
        lines.extend([
            "# HELP router_wan_max_bitrate_up_bps Reported WAN upstream max bitrate in bps",
            "# TYPE router_wan_max_bitrate_up_bps gauge",
            f"router_wan_max_bitrate_up_bps {parsed['max_bitrate_up_bps']}",
        ])

    return "\n".join(lines) + "\n"


def collect_metrics() -> str:
    """Execute `upnpc -s` and return Prometheus formatted metrics."""
    start = time.monotonic()
    try:
        res = subprocess.run(
            build_upnpc_command(),
            capture_output=True,
            text=True,
            timeout=UPNP_TIMEOUT,
        )
        parsed = parse_upnpc_output(res.stdout)
    except Exception:
        parsed = {}
    duration = time.monotonic() - start
    return format_prometheus_metrics(parsed, duration)


class MetricsHandler(BaseHTTPRequestHandler):
    """HTTP handler serving /metrics and /healthz."""

    def do_GET(self) -> None:
        if self.path == "/healthz":
            body = b"ok\n"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path == "/metrics":
            body = collect_metrics().encode("utf-8")
            self.send_response(200)
            self.send_header(
                "Content-Type", "text/plain; version=0.0.4; charset=utf-8"
            )
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        self.send_response(404)
        self.end_headers()

    def log_message(self, format: str, *args: object) -> None:
        return


def main() -> None:
    server = ThreadingHTTPServer((BIND_HOST, PORT), MetricsHandler)

    def _handle_signal(signum: int, _frame: object) -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    print(f"Listening on http://{BIND_HOST}:{PORT}/metrics", flush=True)
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
