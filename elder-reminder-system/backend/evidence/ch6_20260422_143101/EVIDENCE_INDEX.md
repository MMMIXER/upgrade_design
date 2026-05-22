# 第6章证据索引（自动生成）

本目录包含第6章所有关键数据的原始日志与结构化提取结果。

## 1) 功能测试证据
- 原始日志：`test_api.log`
- 退出码：`test_api.exit.txt`
- 关键结果：Total=17, Passed=17, Failed=0

## 2) 时延测试证据
- 原始日志：`latency_test.log`
- 退出码：`latency_test.exit.txt`
- 平均时延：0.223 s
- 首次请求时延：0.249 s

## 3) 并发性能测试证据
- 原始日志：`performance_test.log`
- 退出码：`performance_test.exit.txt`
- 关键结果：Total=30, Success=30, Failure=0, Avg=7318.45 ms

## 4) 生成质量测试证据
- 原始日志：`bleu_test.log`
- 退出码：`bleu_test.exit.txt`
- 关键结果：Sample=50, Average BLEU=0.281

## 5) 运行环境证据
- 元数据：`run_meta.txt`
- 结构化指标：`metrics.json`