"""로컬 실습용 고정 질문만 전송합니다. DB와 큐를 사용하지 않습니다."""
import json
import socket
import sys
import time
import uuid
from http.client import HTTPConnection, HTTPException


def request(host, test):
    question = test == "qwen"
    path = "/manual/search" if question else "/health"
    payload = {"question": "신용회복 서류를 어떻게 교체하나요?", "ai": True}
    body = json.dumps(payload).encode() if question else None
    job = uuid.uuid4().hex
    if question:
        print("job_id=" + job, flush=True)
    conn = HTTPConnection(host, 8020, timeout=150 if question else 5)
    start = time.monotonic()
    try:
        conn.request("POST" if question else "GET", path, body,
                     {"Content-Type": "application/json", "X-Job-ID": job})
        response = conn.getresponse()
        if response.status != 200:
            raise SystemExit(f"{host} {path} HTTP {response.status}")
        data = json.loads(response.read(1024 * 1024))
    except socket.gaierror:
        raise SystemExit(f"{host} DNS 조회 실패")
    except ConnectionRefusedError:
        raise SystemExit(f"{host}:8020 연결 거부")
    except TimeoutError:
        raise SystemExit(f"{host} {path} 시간 초과")
    except (OSError, HTTPException, ValueError) as exc:
        raise SystemExit(f"{host} {path} 응답 오류 {type(exc).__name__}")
    finally:
        conn.close()
    if not isinstance(data, dict):
        raise SystemExit("JSON 형식 오류")
    if question:
        items = data.get("results")
        if not (data.get("mode") == "ai" and isinstance(items, list) and items
                and isinstance(items[0], dict) and items[0].get("id") == "M09"):
            raise SystemExit("Qwen M09 판정 미확인 · 위 job_id로 AI 로그 확인")
        print(f"PASS · mode=ai · M09 · 요청부터 응답까지 {time.monotonic()-start:.2f}초")
    else:
        if data.get("status") != "ok" or data.get("mode") != "rules+local":
            raise SystemExit("예상한 채권관리 FastAPI 응답과 다릅니다.")
        print(f"{host}:8020 HTTP 200 · model_loaded={data.get('model_loaded')}")


if __name__ == "__main__":
    request(sys.argv[1], sys.argv[2])
