"""
Generate reproducible evidence files for thesis Chapter 6.

Usage:
    python generate_ch6_evidence.py
"""

from __future__ import annotations

import json
import re
import subprocess
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).parent
EVIDENCE_ROOT = ROOT / "evidence"
BACKEND_URL = "http://127.0.0.1:8000"


def run_to_file(command: list[str], output_file: Path) -> int:
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="ignore")
    output_file.write_text(result.stdout + ("\n" + result.stderr if result.stderr else ""), encoding="utf-8")
    return int(result.returncode)


def write_text(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")


def _extract_float(pattern: str, text: str) -> float | None:
    m = re.search(pattern, text)
    return float(m.group(1)) if m else None


def _extract_int(pattern: str, text: str) -> int | None:
    m = re.search(pattern, text)
    return int(m.group(1)) if m else None


def main() -> None:
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = EVIDENCE_ROOT / f"ch6_{ts}"
    out_dir.mkdir(parents=True, exist_ok=True)

    run_meta = [
        f"timestamp={datetime.now().isoformat()}",
        f"cwd={ROOT}",
        f"backend_url={BACKEND_URL}",
    ]
    write_text(out_dir / "run_meta.txt", "\n".join(run_meta) + "\n")

    tests = [
        ("test_api.py", "test_api.log", "test_api.exit.txt"),
        ("latency_test.py", "latency_test.log", "latency_test.exit.txt"),
        ("performance_test.py", "performance_test.log", "performance_test.exit.txt"),
        ("bleu_test.py", "bleu_test.log", "bleu_test.exit.txt"),
    ]

    for script, log_name, exit_name in tests:
        code = run_to_file(["python", script], out_dir / log_name)
        write_text(out_dir / exit_name, f"exit_code={code}\n")

    logs = {name: (out_dir / name).read_text(encoding="utf-8", errors="ignore") for _, name, _ in tests}

    metrics = {
        "functional": {
            "total_tests": _extract_int(r"Total tests:\s*(\d+)", logs["test_api.log"]),
            "passed": _extract_int(r"Passed:\s*(\d+)", logs["test_api.log"]),
            "failed": _extract_int(r"Failed:\s*(\d+)", logs["test_api.log"]),
        },
        "latency": {
            "average_latency_s": _extract_float(r"Average latency:\s*([0-9.]+)\s*s", logs["latency_test.log"]),
            "requests": [
                {
                    "request": int(m.group(1)),
                    "status": int(m.group(2)),
                    "latency_s": float(m.group(3)),
                }
                for m in re.finditer(
                    r"Request\s+(\d+):\s+status=(\d+),\s+latency=([0-9.]+)\s+s",
                    logs["latency_test.log"],
                )
            ],
        },
        "performance": {
            "total_requests": _extract_int(r"Total requests:\s*(\d+)", logs["performance_test.log"]),
            "success_count": _extract_int(r"Success count:\s*(\d+)", logs["performance_test.log"]),
            "failure_count": _extract_int(r"Failure count:\s*(\d+)", logs["performance_test.log"]),
            "total_elapsed_ms": _extract_float(r"Total elapsed \(all\):\s*([0-9.]+)\s*ms", logs["performance_test.log"]),
            "average_response_ms": _extract_float(r"Average response:\s*([0-9.]+)\s*ms", logs["performance_test.log"]),
            "max_response_ms": _extract_float(r"Max response:\s*([0-9.]+)\s*ms", logs["performance_test.log"]),
            "min_response_ms": _extract_float(r"Min response:\s*([0-9.]+)\s*ms", logs["performance_test.log"]),
        },
        "quality": {
            "sample_count": _extract_int(r"Sample count used:\s*(\d+)", logs["bleu_test.log"]),
            "average_bleu": _extract_float(r"Average BLEU:\s*([0-9.]+)", logs["bleu_test.log"]),
        },
    }
    write_text(out_dir / "metrics.json", json.dumps(metrics, ensure_ascii=False, indent=2) + "\n")

    evidence_index = f"""# 第6章证据索引（自动生成）

## 1) 功能测试证据
- 原始日志：`test_api.log`
- 退出码：`test_api.exit.txt`
- 关键结果：Total={metrics["functional"]["total_tests"]}, Passed={metrics["functional"]["passed"]}, Failed={metrics["functional"]["failed"]}

## 2) 时延测试证据
- 原始日志：`latency_test.log`
- 退出码：`latency_test.exit.txt`
- 平均时延：{metrics["latency"]["average_latency_s"]} s
- 首次请求时延：{metrics["latency"]["requests"][0]["latency_s"] if metrics["latency"]["requests"] else "N/A"} s

## 3) 并发性能测试证据
- 原始日志：`performance_test.log`
- 退出码：`performance_test.exit.txt`
- 关键结果：Total={metrics["performance"]["total_requests"]}, Success={metrics["performance"]["success_count"]}, Failure={metrics["performance"]["failure_count"]}, Avg={metrics["performance"]["average_response_ms"]} ms

## 4) 生成质量测试证据
- 原始日志：`bleu_test.log`
- 退出码：`bleu_test.exit.txt`
- 关键结果：Sample={metrics["quality"]["sample_count"]}, Average BLEU={metrics["quality"]["average_bleu"]}

## 5) 运行环境证据
- 元数据：`run_meta.txt`
- 结构化指标：`metrics.json`
"""
    write_text(out_dir / "EVIDENCE_INDEX.md", evidence_index)

    claims_map = f"""# 第6章数据-证据对应表

| 第6章数据点 | 证据文件 | 提取方式 |
|---|---|---|
| 功能测试 {metrics["functional"]["passed"]}/{metrics["functional"]["total_tests"]} 通过 | `test_api.log` + `test_api.exit.txt` | 日志末尾 SUMMARY 字段 |
| 八大场景生成接口均返回 200 | `test_api.log` | `POST /generate_reminder (scene=...)` 各项 status code |
| 异常输入返回 400/404/422 | `test_api.log` | Negative tests 区域 |
| 平均时延 {metrics["latency"]["average_latency_s"]} s（本次证据运行） | `latency_test.log` | `Average latency` 行 |
| 首次请求时延 {metrics["latency"]["requests"][0]["latency_s"] if metrics["latency"]["requests"] else "N/A"} s（本次证据运行） | `latency_test.log` | `Request 1` 行 |
| 30 并发成功 {metrics["performance"]["success_count"]} 失败 {metrics["performance"]["failure_count"]} | `performance_test.log` + `performance_test.exit.txt` | PERFORMANCE SUMMARY 区域 |
| 并发平均响应 {metrics["performance"]["average_response_ms"]} ms | `performance_test.log` | `Average response` 行 |
| BLEU 样本数 {metrics["quality"]["sample_count"]}，平均 BLEU {metrics["quality"]["average_bleu"]} | `bleu_test.log` + `bleu_test.exit.txt` | BLEU EVALUATION SUMMARY 区域 |
| 结构化汇总（便于论文引用） | `metrics.json` | 自动解析原始日志生成 |
| 证据目录运行元数据（时间、Python） | `run_meta.txt` | 自动记录 |

> 注：不同时间运行性能数据会有波动，论文中应注明“以证据目录中该次测试结果为准”。
"""
    write_text(out_dir / "CH6_CLAIMS_TO_EVIDENCE.md", claims_map)

    print(str(out_dir))


if __name__ == "__main__":
    main()
