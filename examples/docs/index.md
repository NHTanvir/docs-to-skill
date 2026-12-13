# Parcel Client

Parcel Client is a made-up Python library for tracking packages. It exists only as sample docs.

## Install

```bash
# install from a local checkout
python -m pip install ./parcel-client
```

## First request

Create a client, then ask for a package. See [errors](guides/errors.md#timeouts) for what can go wrong.

```python
from parcel import create_client

client = create_client(token="YOUR_TOKEN")
print(client.track("PX-100").status)
```
