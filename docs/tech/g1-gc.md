# G1 GC 简要介绍

G1 把堆划分成大小相等的 **Region**（1~32MB），Eden / Survivor / Old 只是 Region 的角色标签，可以交错分布。

## 回收流程

1. **Young GC**：Eden 满触发，复制存活对象到 Survivor
2. **并发标记**：堆占用达到 `InitiatingHeapOccupancyPercent`（默认 45%）时启动
3. **Mixed GC**：回收所有 Young Region + 部分「垃圾最多」的 Old Region

!!! tip "设计目标"
    G1 的核心承诺是**可预测的停顿**：`-XX:MaxGCPauseMillis=200`，
    它按 Region 的回收价值排序，在目标时间内挑一批 Region 收。

```bash
# 观察 G1 行为
java -Xlog:gc*:file=gc.log:time,uptime,level,tags -jar app.jar
```

常见调优入口见[原理剖析：G1 调优笔记](../deep/index.md)。
