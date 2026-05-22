param(
  [string]$Input = ".\毕业论文-面向独居老人的生成式语音提醒系统的设计与实现.md",
  [string]$Output = ".\毕业论文-pandoc.docx",
  [string]$ReferenceDoc = ""
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path $Input)) {
  throw "未找到输入文件：$Input"
}

$args = @(
  $Input,
  "-o", $Output,
  "--from", "markdown",
  "--to", "docx",
  "--toc",
  "--toc-depth=3",
  "--number-sections",
  "--top-level-division=chapter"
)

if ($ReferenceDoc -ne "") {
  if (-not (Test-Path $ReferenceDoc)) {
    throw "未找到参考模板 docx：$ReferenceDoc"
  }
  $args += @("--reference-doc", $ReferenceDoc)
} else {
  Write-Host "提示：未指定 --reference-doc。要严格对齐学院模板，请把“附件Z-3：学院本科毕业论文（设计）撰写参考模板.docx”的路径传入 -ReferenceDoc。"
}

Write-Host ("pandoc " + ($args -join " "))
pandoc @args

Write-Host "已生成：$Output"

