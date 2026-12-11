[![Project Graduated](https://docs.outscale.com/fr/userguide/_images/Project-Graduated-green.svg)](https://docs.outscale.com/en/userguide/Open-Source-Projects.html) [![](https://dcbadge.limes.pink/api/server/HUVtY5gT6s?style=flat&theme=default-inverted)](https://discord.gg/HUVtY5gT6s)

# Outscale Python SDK

<p align="center">
  <img alt="Outscale Python SDK" src="https://img.icons8.com/?size=100&id=2866&format=png&color=000000" width="100px">
</p>

---

## 🌐 Links

- Documentation: <https://docs.outscale.com/api.html?python#3ds-outscale-api>
- Project repository: <https://github.com/outscale/osc-sdk-python>
- Outscale website: <https://outscale.com/>
- Join our community on [Discord](https://discord.gg/HUVtY5gT6s)

---

## 📄 Table of Contents

- [Overview](#-overview)
- [Requirements](#-requirements)
- [Installation](#-installation)
- [Configuration](#-configuration)
- [Usage](#usage)
- [Examples](#-examples)
- [Known Issues & Troubleshooting](#-known-issues--troubleshooting)
- [License](#-license)
- [Contributing](#-contributing)

---

## 🧭 Overview

**Outscale Python SDK** (`osc-sdk-python`) is the official Python SDK to interact with the [OUTSCALE API](https://docs.outscale.com/api.html?python#3ds-outscale-api).

It allows you to:

- Configure multiple profiles through environment variables or credential files.
- Call OUTSCALE APIs with the async `AsyncClient` (OSC, OKS, and other services).
- Customize retry, rate limiting, and request logging.

You will need an Outscale account and API credentials. If you do not have one yet, please visit the [Outscale website](https://outscale.com/).

---

## ✅ Requirements

- Python 3.10+
- `pip` (Python package manager)
- Access to the OUTSCALE API (valid access key / secret key or basic auth)
- Network access to the Outscale API endpoints

---

## ⚙ Installation

Build and install from the **`v2`** branch:

```bash
git clone -b v2 https://github.com/outscale/osc-sdk-python
cd osc-sdk-python
make package
```

Then install the built wheel (version matches `osc_sdk_python/VERSION`):

```bash
pip install dist/osc_sdk_python-*.whl
```

For local development without installing the wheel:

```bash
pip install -e .
```

---

## 🛠 Configuration

When you use the SDK, you can choose a **profile**. Profiles can be defined via **environment variables** or in a **credentials file**.
Environment variables take precedence over files.

In the credentials file, you can set a default profile named `default`. It will be used if you do not explicitly specify a profile.

### Environment variables

The SDK understands the following environment variables:

```bash
export OSC_PROFILE=<PROFILE>            # default: "default"

# or explicit credentials:
export OSC_ACCESS_KEY=<ACCESS_KEY>
export OSC_SECRET_KEY=<SECRET_KEY>

# optional:
export OSC_REGION=<REGION>              # default: eu-west-2
export OSC_PROTOCOL=<PROTOCOL>          # default: https
export OSC_CONFIG_FILE=<PATH>           # default: ~/.osc/config.json
```

Retry and rate-limit settings are not environment variables; pass them to `AsyncClient` (see [Retry Options](#retry-options) and [Rate Limit Options](#rate-limit-options)).

### Credentials files

By default, the SDK looks for a JSON configuration file at `~/.osc/config.json`.

Example:

```json
{
  "default": {
    "access_key": "<ACCESS_KEY>",
    "secret_key": "<SECRET_KEY>",
    "region": "<REGION>"
  },
  "profile_1": {
    "access_key": "<ACCESS_KEY>",
    "secret_key": "<SECRET_KEY>",
    "region": "<REGION>"
  },
  "profile_2": {
    "access_key": "<ACCESS_KEY>",
    "secret_key": "<SECRET_KEY>",
    "region": "<REGION>"
  }
}
```

Precedence order:

1. Explicit constructor arguments
2. Environment variables
3. Credentials file
4. SDK defaults

### Basic Authentication

You can also use `osc-sdk-python` with **basic authentication** using your account email and password.
Note that some API calls may be blocked with this method. See the [authentication documentation](https://docs.outscale.com/api#authentication) for more details.

Example:

```python
import asyncio

from osc_sdk_python import AsyncClient


async def main():
    async with AsyncClient(
        email="your@email.com",
        password="yourAccountPassword",
    ) as client:
        keys = await client.osc.read_access_keys()


if __name__ == "__main__":
    asyncio.run(main())
```

---

### Usage

Use `AsyncClient` for SDK calls:

```python
import asyncio

from osc_sdk_python import AsyncClient


async def main():
    async with AsyncClient(profile="default") as client:
        vms = await client.osc.read_vms()
        print(vms)


if __name__ == "__main__":
    asyncio.run(main())
```

Typed request and response models under `osc_sdk_python.generated.*` are exposed on `AsyncClient` with snake_case names such as `await client.osc.read_vms(...)`.

### Multi-Service Client

Use `AsyncClient` to access multiple services from one SDK object:

```python
import asyncio

from osc_sdk_python import AsyncClient


async def main():
    async with AsyncClient(profile="default") as client:
        vms = await client.osc.read_vms()
        projects = await client.oks.list_projects()


if __name__ == "__main__":
    asyncio.run(main())
```

### Retry Options

The following options can be provided when initializing `AsyncClient` to customize the retry behavior of the SDK:

* `max_retries` (integer, default `3`)
* `retry_backoff_factor` (float, default `1.0`)
* `retry_backoff_jitter` (float, default `3.0`)
* `retry_backoff_max` (float, default `30`)

These configure the SDK retry policy used by the async httpx transport.

Example:

```python
from osc_sdk_python import AsyncClient

client = AsyncClient(
    max_retries=5,
    retry_backoff_factor=0.5,
    retry_backoff_jitter=1.0,
    retry_backoff_max=120,
)
```

### Rate Limit Options

You can also configure rate limiting when initializing `AsyncClient`:

* `limiter_max_requests` (integer, default `5`)
* `limiter_window` (integer seconds, default `1`)

Example:

```python
from osc_sdk_python import AsyncClient

client = AsyncClient(
    limiter_max_requests=20,
    limiter_window=5,
    timeout=60,  # optional; default 60 seconds per request
)
```

### Error Handling

Public SDK methods raise SDK-owned exceptions. Catch `SdkError` for any SDK failure, or a specific subclass such as `SdkClientError`, `SdkServerError`, `SdkTransportError`, `SdkValidationError`, `SdkConfigurationError`, or `SdkResponseError`.

```python
from osc_sdk_python import AsyncClient, SdkError


async def main():
    try:
        async with AsyncClient(profile="default") as client:
            print(await client.osc.read_vms())
    except SdkError as err:
        print(err)
```

More usage patterns and logging examples are documented in:

* [docs/examples.md](docs/examples.md)

---

## 🧪 Examples

Some example topics covered in `docs/examples.md`:

* Listing VMs and volumes
* Async usage with `AsyncClient`
* Using profiles and regions
* Enabling and reading logs

---

## 🧩 Known Issues & Troubleshooting

Common issues (such as UTF-8 / locale errors when reading the API spec) and their workarounds are documented in:

* [docs/troubleshooting.md](docs/troubleshooting.md)

---

## 📜 License

**Outscale Python SDK** is released under the BSD-3-Clause.

© 2025 OUTSCALE SAS

See [LICENSE](./LICENSE) for full details.

---

## 🤝 Contributing

We welcome contributions to SDK V2 on the **`v2`** branch.

Please read [CONTRIBUTING.md](CONTRIBUTING.md) and [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) before opening a pull request. Run `make test-lint`, `make test-typecheck`, and `make test-unit` locally; integration tests need Outscale credentials (see CONTRIBUTING).
