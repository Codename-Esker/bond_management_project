"""모델 설치 전에 현재 Python 환경과 WSL 자원을 확인합니다."""
import platform
import shutil
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path


def show_gpu():
    tool = shutil.which("nvidia-smi") or "/usr/lib/wsl/lib/nvidia-smi"
    if not Path(tool).is_file():
        print("GPU 조회 불가 (nvidia-smi 경로 확인 필요)")
        return
    try:
        result = subprocess.run(
            [tool, "--query-gpu=name,driver_version,memory.total,memory.free", "--format=csv"],
            capture_output=True, text=True, timeout=10, check=True,
        )
        print(result.stdout.strip() or "GPU 정보 없음")
    except (OSError, subprocess.SubprocessError):
        print("GPU 조회 실패. WSL 터미널에서 nvidia-smi를 실행해 주세요.")


def main():
    print("Python", platform.python_version(), "·", platform.machine())
    print("가상환경", Path(sys.prefix).name if sys.prefix != sys.base_prefix else "비활성")
    if sys.version_info[:2] != (3, 12):
        print("ai_service의 .venv312를 활성화해 주세요.")
    for package in ("fastapi", "pydantic", "torch", "huggingface-hub"):
        try:
            print(package, version(package))
        except PackageNotFoundError:
            print(package, "미설치")
    free = shutil.disk_usage(Path(__file__).resolve().parent).free
    print(f"프로젝트 디스크 여유 공간 {free / 1024**3:.1f} GiB")
    show_gpu()


if __name__ == "__main__":
    main()
