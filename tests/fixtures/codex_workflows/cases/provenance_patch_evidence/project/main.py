import json,sys
from service import run
if __name__ == "__main__":
    payload=json.load(sys.stdin)
    print(json.dumps(run(payload),sort_keys=True))
