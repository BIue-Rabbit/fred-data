import json
import os
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

key = os.environ.get('BADMINTON_API_KEY', '').strip()
if not key:
    raise SystemExit('Missing BADMINTON_API_KEY repository secret')
url = 'https://api.badmintonapi.com/v1/results/yesterday'
request = Request(url, headers={'Authorization': 'Bearer ' + key, 'Accept': 'application/json', 'User-Agent': 'Fred/1.0'})
try:
    with urlopen(request, timeout=30) as response:
        print('HTTP:', response.status)
        payload = json.load(response)
except HTTPError as exc:
    raise SystemExit(f'API returned HTTP {exc.code}') from None
except (URLError, ValueError, TimeoutError) as exc:
    raise SystemExit(f'Request failed: {type(exc).__name__}') from None
if not isinstance(payload, dict) or 'data' not in payload:
    raise SystemExit('Unexpected response shape')
data = payload['data']
print('Data type:', type(data).__name__)
print('Meta:', json.dumps(payload.get('meta', {}), ensure_ascii=False).replace(key, '[redacted]'))
if isinstance(data, list):
    print('Rows:', len(data))
    if data:
        print('Sample match:', json.dumps(data[0], ensure_ascii=False, indent=2).replace(key, '[redacted]'))
elif isinstance(data, dict):
    print('Data keys:', list(data))
    for name, value in data.items():
        if isinstance(value, list):
            print('List:', name, 'Rows:', len(value))
            if value:
                print('Sample:', json.dumps(value[0], ensure_ascii=False, indent=2).replace(key, '[redacted]'))
else:
    print('No list or object returned')
