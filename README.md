# netbox-drawio

[English](README.md) | [简体中文](README.zh-CN.md)

Automated bilingual (**English / Simplified Chinese**) Draw.io network architecture diagram, native rack SVG, and vector A3 PDF generator plugin for **NetBox 4.7+**.

- **Zero third-party Python dependencies** (`dependencies = []`, pure standard library)
- **Cross-platform** (Linux / macOS / Windows)
- **Dual mode**: NetBox Web plugin UI (`/plugins/drawio/`) + standalone CLI (`netbox-drawio`)

## Features

- **Logical Network Architecture**: Auto-detects 2-tier flat vs. 3-tier tiered layouts; supports `straight` and full 90° `orthogonal` routing, `rounded` and `sharp` corners.
- **Physical Network Architecture**: Multi-plane color coding, topology-adaptive layout, dynamic server port orientation, LACP/Bond ellipses, and numbered XGE badges.
- **Security Architecture**: Data-driven security domains, authentic cable links, TAP/mirror and audit flows.
- **Rack Elevations**: Included as a Draw.io page plus native NetBox rack elevation SVG export and A3 landscape vector PDF archive.
- **Obstacle-Avoiding Router & XML Auditor**: Proactive node/label/border avoidance, parallel track spreading, and automated geometry audit.
- **Dynamic Legends & Title Block**: Per-page self-contained legends with version, author, reviewer, and revision notes.
- **Topology Compliance & Appendix**: Automated checks for boundary HA, core redundancy, connectivity, bandwidth labels, and rack U spacing, plus Markdown inventory tables.
- **Bilingual UI & Output (`zh` / `en`)**: Instant language switcher in the Web UI and `--lang {zh,en}` in the CLI.

## Compatibility

See [COMPATIBILITY.md](COMPATIBILITY.md) for the full matrix:

| OS / Platform | NetBox | Plugin | Python | Dependencies |
| --- | --- | --- | --- | --- |
| Linux / macOS / Windows | 4.7.x | 1.1.x | 3.10 – 3.12 | None (stdlib only) |

## Installation

### Option A: Wheel from GitHub Releases (recommended)

```bash
pip install https://github.com/thly918/netbox-drawio/releases/download/v1.1.0/netbox_drawio-1.1.0-py3-none-any.whl
```

### Option B: From source

```bash
pip install git+https://github.com/thly918/netbox-drawio.git@v1.1.0
```

For `netbox-docker`, add the wheel URL above to `plugin_requirements.txt` and rebuild the image.

### Enable in NetBox

1. Add to `configuration/plugins.py`:

```python
PLUGINS = [
    "netbox_drawio",
]

PLUGINS_CONFIG = {
    "netbox_drawio": {},
}
```

2. Initialize the generic custom field schema (idempotent; keeps existing `arch_*` custom field names intact for seamless upgrades):

```bash
python manage.py init_drawio_fields
```

*(The legacy alias `python manage.py init_arch_drawio_fields` remains supported.)*

3. Collect static files and restart NetBox:

```bash
python manage.py collectstatic --no-input
```

## Usage

### Web UI

Open **NetBox Draw.io → Generate Architecture Diagrams** (`/plugins/drawio/`):

- Switch between **中文** and **English** at the top-right (or via `?lang=zh` / `?lang=en`; auto-detected from `LANGUAGE_CODE` / `Accept-Language`).
- Download individual Logical / Physical / Security `.drawio` files or native rack `.svg` files.
- Export combined multi-page `.drawio`, Markdown appendix `.md`, or optional A3 landscape vector `.pdf`.

### Standalone CLI

Set `NETBOX_URL` and `NETBOX_TOKEN`, then run `netbox-drawio`:

```bash
# English output with split diagrams, native rack SVG, PDF, and appendix
netbox-drawio --lang en --site <site-slug> --split --with-rack-svg --pdf --with-appendix --out-dir ./output

# Chinese output with orthogonal routing and sharp 90° corners
netbox-drawio --lang zh --site <site-slug> --routing orthogonal --corner-style sharp --out-dir ./output

# Compliance & layout audit only (no files written)
netbox-drawio --lang en --site <site-slug> --check-only
```

On Windows PowerShell:

```powershell
$env:NETBOX_URL = "http://localhost:8000"
$env:NETBOX_TOKEN = "<your-token>"
netbox-drawio --lang en --site <site-slug> --check-only
```

Environment variable `NETBOX_DRAWIO_LANG` sets the default CLI language (`zh` or `en`).

## Optional Vector PDF Render Service

To enable PDF export from the Web UI, run the stdlib-only `pdf_service` on a host with Chromium, Google Chrome, or Microsoft Edge and a local copy of Draw.io's `viewer-static.min.js` placed at `netbox_drawio/assets/viewer-static.min.js`:

```bash
python3 -m netbox_drawio.pdf_service
```

Environment variables:

- `NETBOX_DRAWIO_PDF_PORT` (fallback `ARCH_PDF_PORT`): listening port (default `18089`).
- `NETBOX_DRAWIO_PDF_BIND_HOSTS` (fallback `ARCH_PDF_BIND_HOSTS`): comma-separated loopback/bridge IPs. Defaults to `127.0.0.1` (plus `172.17.0.1` on Linux when locally bindable). Wildcard addresses (`0.0.0.0`, `::`, `*`) are refused.
- `NETBOX_DRAWIO_PDF_SERVICE_URL` (fallback `ARCH_PDF_SERVICE_URL`): URL used by NetBox containers (default `http://host.docker.internal:18089/render-pdf`).
- `NETBOX_DRAWIO_CHROMIUM` (fallback `ARCH_PDF_CHROMIUM`): explicit browser executable path.
- `NETBOX_DRAWIO_VIEWER_JS`: explicit path to `viewer-static.min.js`.

> `viewer-static.min.js` is host-only and never bundled inside `.whl` or `.tar.gz` distributions.

## Testing

Run the offline cross-platform synthetic layout audit matrix (both `zh` and `en`, no NetBox instance required):

```bash
PYTHONPATH=. python3 tests/test_layout_and_export.py synthetic
```

## License

[Apache License 2.0](LICENSE)
