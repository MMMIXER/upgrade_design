import re, json, pathlib

def read_text_auto(p: pathlib.Path) -> str:
    b = p.read_bytes()
    for enc in ("utf-8", "utf-16", "utf-16-le", "gbk"):
        try:
            return b.decode(enc)
        except Exception:
            pass
    return b.decode("utf-8", errors="ignore")

d = pathlib.Path(r"evidence/ch6_20260422_143101")
logs = {n: read_text_auto(d / n) for n in ["test_api.log", "latency_test.log", "performance_test.log", "bleu_test.log"]}
metrics = {}

m_total = re.search(r"Total tests:\s*(\d+)", logs["test_api.log"])
m_pass = re.search(r"Passed:\s*(\d+)", logs["test_api.log"])
m_fail = re.search(r"Failed:\s*(\d+)", logs["test_api.log"])
metrics["functional"] = {
    "total_tests": int(m_total.group(1)) if m_total else None,
    "passed": int(m_pass.group(1)) if m_pass else None,
    "failed": int(m_fail.group(1)) if m_fail else None,
}

m_avg_lat = re.search(r"Average latency:\s*([0-9.]+)\s*s", logs["latency_test.log"])
reqs = []
for mm in re.finditer(r"Request\s+(\d+):\s+status=(\d+),\s+latency=([0-9.]+)\s+s", logs["latency_test.log"]):
    reqs.append({"request": int(mm.group(1)), "status": int(mm.group(2)), "latency_s": float(mm.group(3))})
metrics["latency"] = {"average_latency_s": float(m_avg_lat.group(1)) if m_avg_lat else None, "requests": reqs}

def grab(pat):
    m = re.search(pat, logs["performance_test.log"])
    return float(m.group(1)) if m else None

def grab_int(pat):
    m = re.search(pat, logs["performance_test.log"])
    return int(m.group(1)) if m else None

metrics["performance"] = {
    "total_requests": grab_int(r"Total requests:\s*(\d+)"),
    "success_count": grab_int(r"Success count:\s*(\d+)"),
    "failure_count": grab_int(r"Failure count:\s*(\d+)"),
    "total_elapsed_ms": grab(r"Total elapsed \(all\):\s*([0-9.]+)\s*ms"),
    "average_response_ms": grab(r"Average response:\s*([0-9.]+)\s*ms"),
    "max_response_ms": grab(r"Max response:\s*([0-9.]+)\s*ms"),
    "min_response_ms": grab(r"Min response:\s*([0-9.]+)\s*ms"),
}

m_sample = re.search(r"Sample count used:\s*(\d+)", logs["bleu_test.log"])
m_bleu = re.search(r"Average BLEU:\s*([0-9.]+)", logs["bleu_test.log"])
metrics["quality"] = {
    "sample_count": int(m_sample.group(1)) if m_sample else None,
    "average_bleu": float(m_bleu.group(1)) if m_bleu else None,
}

(d / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")

md = []
md.append("# 第6章证据索引（自动生成）")
md.append("")
md.append("本目录包含第6章所有关键数据的原始日志与结构化提取结果。")
md.append("")
md.append("## 1) 功能测试证据")
md.append("- 原始日志：`test_api.log`")
md.append("- 退出码：`test_api.exit.txt`")
md.append(f"- 关键结果：Total={metrics['functional']['total_tests']}, Passed={metrics['functional']['passed']}, Failed={metrics['functional']['failed']}")
md.append("")
md.append("## 2) 时延测试证据")
md.append("- 原始日志：`latency_test.log`")
md.append("- 退出码：`latency_test.exit.txt`")
md.append(f"- 平均时延：{metrics['latency']['average_latency_s']} s")
if metrics["latency"]["requests"]:
    md.append(f"- 首次请求时延：{metrics['latency']['requests'][0]['latency_s']} s")
md.append("")
md.append("## 3) 并发性能测试证据")
md.append("- 原始日志：`performance_test.log`")
md.append("- 退出码：`performance_test.exit.txt`")
p = metrics["performance"]
md.append(f"- 关键结果：Total={p['total_requests']}, Success={p['success_count']}, Failure={p['failure_count']}, Avg={p['average_response_ms']} ms")
md.append("")
md.append("## 4) 生成质量测试证据")
md.append("- 原始日志：`bleu_test.log`")
md.append("- 退出码：`bleu_test.exit.txt`")
q = metrics["quality"]
md.append(f"- 关键结果：Sample={q['sample_count']}, Average BLEU={q['average_bleu']}")
md.append("")
md.append("## 5) 运行环境证据")
md.append("- 元数据：`run_meta.txt`")
md.append("- 结构化指标：`metrics.json`")
(d / "EVIDENCE_INDEX.md").write_text("\n".join(md), encoding="utf-8")
print("ok")
