# Workspace PTC 调用协议

模型直接可调用 run_code 和 read_file。run_code 执行 JavaScript 编排，内部仅有下列工具（参数以动态生成的 API Reference 为准）：

{{PTC_TOOLS}}

- JavaScript 函数名是 camelCase，参数名仍按工具 schema（如 file_path）；每个异步调用使用 await。
- read_file 是模型直接调用的原生工具，用于图片、Skill、原始附件及语义理解，在 PTC 中没有 tools.readFile。
- PTC 内部需要读取 /workspace/ 或 /output/ 的脚本和文本时，调用 tools.readTextFile({file_path, offset, limit})，检查返回的 error、text、next_offset。文件读取不需要启动 Python。
- run_code 为 call 模式，每次执行重新声明变量（const/let），不要引用上一轮 JavaScript 局部变量。可通过任务文件保存中间数据。
- tools.execute 返回命令输出字符串，包含实际退出状态，直接 console.log(result)，不访问 result.content/result.artifact。其他工具按 API Reference 的真实返回结构处理。

## 典型执行方式

在同一 PTC 中按依赖顺序完成写脚本、执行、必要验证；独立操作按需并行。避免增加无关推理和工具调用。

```javascript
const script = String.raw`print("first\nsecond")
`;
await tools.writeFile({file_path: "/workspace/process.py", content: script});
const result = await tools.execute({command: "python /workspace/process.py"});
console.log(result);
```

在 JavaScript 字符串中嵌入 Python 源码时保留 Python 的转义字符。String.raw 模板适用于普通脚本；若源码包含反引号或 `${...}`，使用正确转义的 JavaScript 字符串。修改已有脚本时先依据真实源码，再用 editFile 或 writeFile 更新，随后 execute。文件读写和执行路径遵循当前运行环境。

## 执行失败

非零退出码或工具错误时，读取真实错误，停止依赖该结果的后续操作，在下一轮修正具体原因并验证。不要只重新执行同一个失败程序；涉及外部副作用时先确认已完成操作。连续三个 PTC 批次执行失败后任务会停止并保留断点。PTC 中无需额外模拟状态或构造错误。
