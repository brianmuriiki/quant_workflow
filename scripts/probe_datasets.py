
import os
from dotenv import load_dotenv
from brain_research.authentication import authenticate

load_dotenv()

base_url = os.getenv(
    "BRAIN_BASE_URL",
    "https://api.worldquantbrain.com"
)

session = authenticate()

params = {
    "instrumentType": "EQUITY",
    "region": "CHN",
    "delay": 1,
    "universe": "LARGE",
    "limit": 5,
    "offset": 0,
}

response = session.get(
    f"{base_url}/data-sets",
    params=params,
    timeout=(10, 90),
)

print("HTTP status:", response.status_code)
print("Response type:", response.headers.get("Content-Type"))
print("Response preview:", response.text[:1500])
