import os
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from subprocess import CompletedProcess
from unittest.mock import patch

import exporter

SAMPLE_HUAWEI_OUTPUT = """upnpc: miniupnpc library test client, version 2.3.3.
 (c) 2005-2025 Thomas Bernard.
More information at https://miniupnp.tuxfamily.org/ or http://miniupnp.free.fr/

List of UPNP devices found on the network :
 desc: http://192.168.18.1:49652/49652gatedesc.xml
 st: urn:schemas-upnp-org:device:InternetGatewayDevice:1

Found an IGD with a reserved IP address (10.101.12.87) : http://192.168.18.1:49652/upnp/control/WANIPConn1
Local LAN ip address : 192.168.18.10
Connection Type : IP_Routed
Status : Connected, uptime=170s, LastConnectionError : ERROR_NONE
  Time started : Thu Dec 24 22:29:41 2026
MaxBitRateDown : 512000 bps (512 Kbps)   MaxBitRateUp 512000 bps (512 Kbps)
ExternalIPAddress = 10.101.12.87
Bytes:   Sent: 161579420        Recv: 18544408
Packets: Sent:   240705 Recv:   181520
"""

DISCONNECTED_OUTPUT = """Status : Disconnected, uptime=0s, LastConnectionError : ERROR_NONE
Bytes:   Sent: 0        Recv: 0
Packets: Sent: 0        Recv: 0
"""


class TestExporter(unittest.TestCase):
    def test_parse_huawei_output(self) -> None:
        parsed = exporter.parse_upnpc_output(SAMPLE_HUAWEI_OUTPUT)
        self.assertEqual(
            parsed,
            {
                "connected": 1,
                "uptime_seconds": 170,
                "bytes_sent": 161579420,
                "bytes_received": 18544408,
                "packets_sent": 240705,
                "packets_received": 181520,
                "max_bitrate_down_bps": 512000,
                "max_bitrate_up_bps": 512000,
            },
        )

    def test_format_huawei_metrics(self) -> None:
        parsed = exporter.parse_upnpc_output(SAMPLE_HUAWEI_OUTPUT)
        text = exporter.format_prometheus_metrics(parsed, 0.12345)
        self.assertIn("router_upnp_up 1\n", text)
        self.assertIn("router_upnp_scrape_duration_seconds 0.1235\n", text)
        self.assertIn("router_wan_connected 1\n", text)
        self.assertIn("router_wan_uptime_seconds 170\n", text)
        self.assertIn("router_wan_bytes_sent_total 161579420\n", text)
        self.assertIn("router_wan_bytes_received_total 18544408\n", text)
        self.assertIn("router_wan_packets_sent_total 240705\n", text)
        self.assertIn("router_wan_packets_received_total 181520\n", text)
        self.assertIn("router_wan_max_bitrate_down_bps 512000\n", text)
        self.assertIn("router_wan_max_bitrate_up_bps 512000\n", text)

    def test_disconnected_output(self) -> None:
        parsed = exporter.parse_upnpc_output(DISCONNECTED_OUTPUT)
        text = exporter.format_prometheus_metrics(parsed, 0.05)
        self.assertIn("router_upnp_up 1\n", text)
        self.assertIn("router_wan_connected 0\n", text)
        self.assertIn("router_wan_uptime_seconds 0\n", text)
        self.assertIn("router_wan_bytes_sent_total 0\n", text)

    def test_empty_output(self) -> None:
        parsed = exporter.parse_upnpc_output("No IGD UPnP Device found on the network !")
        self.assertEqual(parsed, {})
        text = exporter.format_prometheus_metrics(parsed, 1.5)
        self.assertIn("router_upnp_up 0\n", text)
        self.assertNotIn("router_wan_connected", text)

    def test_build_upnpc_command(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(exporter.build_upnpc_command(), ["upnpc", "-s"])

        with patch.dict(
            os.environ,
            {
                "UPNP_MULTICAST_IF": "eth0",
                "UPNP_URL": "http://192.168.18.1:49652/49652gatedesc.xml",
            },
            clear=True,
        ):
            self.assertEqual(
                exporter.build_upnpc_command(),
                [
                    "upnpc",
                    "-m",
                    "eth0",
                    "-u",
                    "http://192.168.18.1:49652/49652gatedesc.xml",
                    "-s",
                ],
            )

    def test_http_endpoints(self) -> None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), exporter.MetricsHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz") as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(resp.read(), b"ok\n")

            fake_proc = CompletedProcess(
                args=["upnpc", "-s"], returncode=0, stdout=SAMPLE_HUAWEI_OUTPUT
            )
            with patch("exporter.subprocess.run", return_value=fake_proc):
                with urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/metrics"
                ) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertIn("text/plain", resp.headers.get("Content-Type", ""))
                    body = resp.read().decode("utf-8")
                    self.assertIn("router_upnp_up 1\n", body)
                    self.assertIn("router_wan_bytes_sent_total 161579420\n", body)

            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/not-found")
            self.assertEqual(ctx.exception.code, 404)
            ctx.exception.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
