# Errors

Every failed call raises `ParcelError` or one of its subclasses.

## Timeouts

A request stops after 10 seconds and raises `ParcelTimeout`. Pass `timeout=30` to `create_client` to wait longer.

## Retry a failed request

`create_client(retries=3)` repeats a request that got a 502 or 503 answer. Other answers are never repeated.

```python
# retries only apply to GET requests
client = create_client(token="YOUR_TOKEN", retries=3)
```
