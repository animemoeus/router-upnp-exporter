# router-upnp-exporter

Prometheus exporter berbasis Docker untuk memantau statistik WAN dari router UPnP IGD (seperti Huawei EG8041V5) dengan menjalankan `upnpc -s` dari image Alpine yang ringan.

## Quick Start

1. Pastikan UPnP di router sudah diaktifkan dan diklik **Apply**.
2. (Opsional) Salin `.env.example` ke `.env` jika ingin mengubah port, timeout, interface LAN, atau URL UPnP:

```bash
cp .env.example .env
```

3. Build dan jalankan container:

```bash
docker compose up -d --build
```

4. Cek output metrik:

```bash
curl -s http://localhost:9840/metrics
curl -s http://localhost:9840/healthz
```

`docker-compose.yml` memakai `network_mode: host` karena `upnpc` membutuhkan multicast SSDP untuk menemukan router di LAN.

## Metrik yang Diekspos

- `router_upnp_up` (gauge): `1` jika scrape `upnpc -s` berhasil, `0` jika gagal.
- `router_upnp_scrape_duration_seconds` (gauge): durasi eksekusi `upnpc -s`.
- `router_wan_connected` (gauge): `1` jika status WAN `Connected`.
- `router_wan_uptime_seconds` (gauge): lama koneksi WAN aktif dalam detik.
- `router_wan_bytes_sent_total` (counter): total byte terkirim ke WAN.
- `router_wan_bytes_received_total` (counter): total byte diterima dari WAN.
- `router_wan_packets_sent_total` (counter): total paket terkirim.
- `router_wan_packets_received_total` (counter): total paket diterima.
- `router_wan_max_bitrate_down_bps` (gauge): max bitrate downstream yang dilaporkan router (bps).
- `router_wan_max_bitrate_up_bps` (gauge): max bitrate upstream yang dilaporkan router (bps).

Counter byte UPnP umumnya 32-bit dan akan reset ke `0` setiap melewati ~4,29 GB. Gunakan `rate()` di PromQL agar grafik tetap normal saat reset.

## Konfigurasi Prometheus

Salin isi [prometheus.yml.example](prometheus.yml.example) ke `prometheus.yml` lalu reload atau restart Prometheus:

```yaml
scrape_configs:
  - job_name: 'router-eg8041v5'
    scrape_interval: 15s
    scrape_timeout: 10s
    static_configs:
      - targets: ['192.168.18.10:9840']
```

Ganti `192.168.18.10` dengan IP LAN server tempat exporter berjalan.

## Dashboard Grafana

Import file [grafana-dashboard.json](grafana-dashboard.json) di Grafana lewat **Dashboards -> New -> Import**, lalu pilih datasource Prometheus kamu.

Query utama yang dipakai:
- Download (bps): `rate(router_wan_bytes_received_total[1m]) * 8`
- Upload (bps): `rate(router_wan_bytes_sent_total[1m]) * 8`
- RX packets/s: `rate(router_wan_packets_received_total[1m])`
- TX packets/s: `rate(router_wan_packets_sent_total[1m])`

## Environment Variables

| Variable | Default | Keterangan |
| --- | --- | --- |
| `PORT` | `9840` | Port HTTP untuk `/metrics` dan `/healthz`. |
| `BIND_HOST` | `0.0.0.0` | Alamat bind HTTP server. |
| `UPNP_TIMEOUT` | `8` | Timeout eksekusi `upnpc -s` dalam detik. |
| `UPNP_MULTICAST_IF` | kosong | Interface LAN untuk SSDP (`upnpc -m <iface>`). |
| `UPNP_URL` | kosong | URL XML description UPnP (`upnpc -u <url>`) jika ingin skip SSDP discovery. |

## Firewall (UFW)

Jika Prometheus berjalan di bridge network Docker dan scrape gagal karena `context deadline exceeded` atau `connection refused` padahal `curl http://localhost:9840/metrics` berhasil, izinkan port `9840` dari subnet Docker:

```bash
sudo ufw allow from 172.16.0.0/12 to any port 9840 proto tcp
```

## Menjalankan Unit Test

```bash
python3 -m unittest -v test_exporter.py
```
