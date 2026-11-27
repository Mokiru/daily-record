# Java 时间戳到底怎么来的

`System.currentTimeMillis()` 看似简单，链路其实穿过三层：

1. **Java 层**：`System.currentTimeMillis()` → native 方法
2. **JVM 层**：`java.lang.System.currentTimeMillis0` → `os::javaTimeMillis()`
3. **OS 层**：Linux 上优先走 `clock_gettime(CLOCK_REALTIME)`，vDSO 加速下**无需系统调用**

!!! abstract "关键结论"
    - 精度取决于 OS 时钟源（Linux 通常纳秒级计数，但毫秒接口会截断）
    - 它是**挂钟时间**，会受 NTP 校时、闰秒影响；测耗时应该用 `System.nanoTime()`（单调时钟 `CLOCK_MONOTONIC`）

```java
long wall = System.currentTimeMillis(); // 挂钟：可回拨
long mono = System.nanoTime();          // 单调：只前进，适合计时
```
