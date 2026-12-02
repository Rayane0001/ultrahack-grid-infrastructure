"""Download the Kokoro TTS model (about 350 MB, into models/) and the Elia data the scenes plot (into data/)."""
import json, pathlib, urllib.parse, urllib.request

ROOT = pathlib.Path(__file__).parent
MODELS = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
ELIA = "https://opendata.elia.be/api/explore/v2.1/catalog/datasets/ods134/records?"

(ROOT / "models").mkdir(exist_ok=True)
for name in ("kokoro-v1.0.onnx", "voices-v1.0.bin"):
    if not (ROOT / "models" / name).exists():
        urllib.request.urlretrieve(MODELS + name, ROOT / "models" / name)

day = ROOT / "data" / "ods134_2026-11-09.json"  # Tihange 3 evening, UTC quarter-hours
if not day.exists():
    q = urllib.parse.urlencode({"select": "datetime,imbalanceprice,systemimbalance", "order_by": "datetime", "limit": 100,
                                "where": 'datetime>="2026-11-09T14:00:00" and datetime<="2026-11-09T23:00:00"'})
    req = urllib.request.Request(ELIA + q, headers={"User-Agent": "onrecord-video"})
    rows = json.load(urllib.request.urlopen(req, timeout=60))["results"]
    assert any(r["imbalanceprice"] == 1234.34 for r in rows), "ods134 no longer shows the 1,234.34 peak"
    day.parent.mkdir(exist_ok=True)
    day.write_text(json.dumps(rows, indent=0))
print("ok")
