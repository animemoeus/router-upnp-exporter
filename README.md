# router-upnp-exporter

Because your ISP thought giving you SNMP, SSH, or basic human dignity on a Huawei EG8041V5 would be too reckless.

Instead of installing `node_exporter` on a locked-down ONT that breaks a sweat rendering its own web UI, this tiny Alpine Docker container politely asks the router for its WAN numbers over UPnP IGD by running `upnpc -s`, then hands them to Prometheus. Yes, in 2026, we are parsing CLI output from a 2000s multicast protocol just to draw a bandwidth graph. Welcome to homelabbing.

![Huawei EG8041V5 Grafana Dashboard](assets/grafana-dashboard.png)

## Quick Start

1. Log into your router, enable UPnP (**Network Application -> UPnP Configuration**), and actually click **Apply**. (Checking the box and staring at it does nothing.)

   ![Huawei EG8041V5 UPnP Configuration](assets/upnp-config.png)
2. Optionally copy `.env.example` to `.env` if you want to change the default port, timeout, LAN interface, or UPnP URL:

```bash
cp .env.example .env
```

3. Build and start the container:

```bash
docker compose up -d --build
```

4. Make sure the router remembered how to answer:

```bash
curl -s http://localhost:9840/metrics
curl -s http://localhost:9840/healthz
```

`docker-compose.yml` uses `network_mode: host` because Docker bridge networks refuse to forward SSDP multicast. You can fight multicast routing for a weekend if you like, or you can leave that line alone.

## Exposed Metrics

- `router_upnp_up` (gauge): `1` when `upnpc -s` actually returned something useful, `0` when the router went silent again.
- `router_upnp_scrape_duration_seconds` (gauge): how long the router took to answer a single question.
- `router_wan_connected` (gauge): `1` if WAN status claims to be `Connected`.
- `router_wan_uptime_seconds` (gauge): seconds since the last time your internet decided to take a nap.
- `router_wan_bytes_sent_total` (counter): total bytes sent over WAN.
- `router_wan_bytes_received_total` (counter): total bytes received over WAN.
- `router_wan_packets_sent_total` (counter): total packets sent over WAN.
- `router_wan_packets_received_total` (counter): total packets received over WAN.
- `router_wan_max_bitrate_down_bps` (gauge): whatever optimistic downstream max bitrate the router feels like reporting (bps).
- `router_wan_max_bitrate_up_bps` (gauge): same story, upstream (bps).

UPnP byte counters are usually 32-bit, so they roll back to `0` every ~4.29 GB as if broadband stopped evolving in 1999. Always wrap them in `rate()` in PromQL unless you enjoy staring at terrifying vertical cliffs on your graphs.

## Prometheus Configuration

Copy [prometheus.yml.example](prometheus.yml.example) into your `prometheus.yml`, then reload or restart Prometheus:

```yaml
scrape_configs:
  - job_name: 'router-eg8041v5'
    scrape_interval: 15s
    scrape_timeout: 10s
    static_configs:
      - targets: ['192.168.18.10:9840']
```

Replace `192.168.18.10` with the LAN IP of the host running this container. Hardcoding someone else's IP and wondering why it times out is a classic, feel free to skip it.

## Grafana Dashboard

Import [grafana-dashboard.json](grafana-dashboard.json) in Grafana via **Dashboards -> New -> Import**, pick your Prometheus datasource, and pretend your ISP router is enterprise hardware.

Main queries included:
- Download (bps): `rate(router_wan_bytes_received_total[$__rate_interval]) * 8`
- Upload (bps): `rate(router_wan_bytes_sent_total[$__rate_interval]) * 8`
- RX packets/s: `rate(router_wan_packets_received_total[$__rate_interval])`
- TX packets/s: `rate(router_wan_packets_sent_total[$__rate_interval])`

## Environment Variables

| Variable | Default | Description |
| --- | --- | --- |
| `PORT` | `9840` | HTTP port for `/metrics` and `/healthz`. |
| `BIND_HOST` | `0.0.0.0` | Address the HTTP server binds to. |
| `UPNP_TIMEOUT` | `8` | Timeout in seconds before giving up on `upnpc -s`. |
| `UPNP_MULTICAST_IF` | empty | LAN interface name for SSDP (`upnpc -m <iface>`), useful when your server has more than one NIC. |
| `UPNP_URL` | empty | Direct UPnP XML description URL (`upnpc -u <url>`) if you want to skip SSDP discovery altogether. |

## Firewall (UFW)

If `curl http://localhost:9840/metrics` works fine while Prometheus inside a Docker bridge network complains about `context deadline exceeded` or `connection refused`, congratulations: UFW is protecting you from yourself. Let the Docker subnet in:

```bash
sudo ufw allow from 172.16.0.0/12 to any port 9840 proto tcp
```

## Running Unit Tests

Yes, there are actual unit tests for a script that regexes `upnpc -s` (including the Huawei quirk where `MaxBitRateUp` casually skips its colon):

```bash
python3 -m unittest -v test_exporter.py
```
