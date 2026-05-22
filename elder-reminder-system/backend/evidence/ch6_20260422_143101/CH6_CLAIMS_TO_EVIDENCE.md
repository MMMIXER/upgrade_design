# 第6章数据-证据对应表

| 第6章数据点 | 证据文件 | 提取方式 |
|---|---|---|
| 功能测试 17/17 通过 | `test_api.log` + `test_api.exit.txt` | 日志末尾 SUMMARY 字段 |
| 八大场景生成接口均返回 200 | `test_api.log` | `POST /generate_reminder (scene=...)` 各项 status code |
| 异常输入返回 400/404/422 | `test_api.log` | Negative tests 区域 |
| 平均时延 0.223 s（本次证据运行） | `latency_test.log` | `Average latency` 行 |
| 首次请求时延 0.249 s（本次证据运行） | `latency_test.log` | `Request 1` 行 |
| 30 并发成功 30 失败 0 | `performance_test.log` + `performance_test.exit.txt` | PERFORMANCE SUMMARY 区域 |
| 并发平均响应 7318.45 ms | `performance_test.log` | `Average response` 行 |
| BLEU 样本数 50，平均 BLEU 0.281 | `bleu_test.log` + `bleu_test.exit.txt` | BLEU EVALUATION SUMMARY 区域 |
| 结构化汇总（便于论文引用） | `metrics.json` | 自动解析原始日志生成 |
| 证据目录运行元数据（时间、Python版本） | `run_meta.txt` | 自动记录 |

> 注：不同时间运行性能数据会有波动，论文中应注明“以证据目录中该次测试结果为准”。
