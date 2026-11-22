import json
import sys
from engine import run_query
if __name__ == "__main__":
    try:
        result = run_query(json.load(sys.stdin))
    except ValueError:
        result = {"error":"invalid_request"}
    print(json.dumps(result,ensure_ascii=False))
