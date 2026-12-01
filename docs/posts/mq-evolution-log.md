---
date: 2026-12-01
categories: [Java, 消息队列]
tags: [NIO, mmap, 刷盘策略, CommitLog]
---

# 从单线程 echo 到混合 CommitLog：一次 MQ 的演进式开发日志

这篇日志记录我这一天怎么写一个消息队列的雏形。我没有一开始就画好"标准架构图"再照着填，而是**先写一个能跑的最烂版本，然后被一个个具体问题逼着改**，最后才长成现在这样。每一步我都尽量讲清楚：当时撞上了什么问题、为什么会这样、我试了什么、又引出了什么新问题。

如果你也想知道"工业级 MQ 为什么长那样"，跟着这条踩坑路径走一遍，比直接看结论记得牢。

## 第 0 步：起点，一个"看起来是 NIO"的 echo 服务

我先用 `Selector` + `SocketChannel` 写了个服务端：一个线程跑 `select()` 循环，谁可读就读谁，读出一帧就解码、处理、回包。能跑，客户端发什么我回什么。

```java
while (running) {
    selector.select();
    for (SelectionKey key : selector.selectedKeys()) {
        if (key.isReadable()) {
            byte[] frame = readFrame(key);   // 读
            handle(frame);                  // 解码 + 业务 + 写回，全在这
        }
    }
}
```

当时我觉得：用了 `Selector`，这就是 NIO 了，应该比 BIO 强吧？

## 第 1 步：第一个问题——我的 NIO 怎么和 BIO 没区别？

压测时我发现吞吐很差。盯着代码看才意识到：**`handle()` 里的解码、业务、写回，全都跑在那唯一一个 selector 线程上**。一个连接要是连续来 100 条消息，这个线程就被它占满，其他连接全等着。这哪是 NIO 的优势，简直是"单线程串行处理所有连接"，比 BIO 的每连接一线程还差。

我先把 BIO 和 NIO 的本质区别想清楚，才知道改哪里：

- **BIO**：`InputStream.read()` 是阻塞的。线程不知道有没有数据，就卡在 read 上等。**"等"这件事本身占着一个线程**。一万个连接就得一万个线程各自干等，哪怕 99% 时间没数据。
- **NIO**：`SocketChannel.read()` 非阻塞，没数据立刻返回 0；`select()` 一次性问内核"现在哪些连接有数据"。**没数据的连接根本不占线程**。

所以 NIO 的正确姿势是：**selector 线程只管"搬字节"（读进来、写出去），绝不处理业务**。业务交给另一个线程池。我改成：

```java
// selector 线程：只读字节、拼帧，拼好就丢给线程池，立刻返回
decoder.decode(channel, frame -> workers.execute(() -> process(frame)));

// worker 线程池：解码命令、处理业务、写回响应
```

改完 selector 线程再也不被某个连接的慢业务卡住了。这才是 NIO"少量线程撑海量连接"的意义。

**顺带搞懂的两件事**（都是这一步逼出来的）：

- **半包怎么办？** `read` 一次可能只读到半条消息。关键是把"已读到的半截"保存在**连接级**的缓冲区里（跟着 `SelectionKey` 的 attachment 走），下次可读事件接着填，填满才处理。`read` 返回 0 就 break 等下次，绝不拿半条消息去处理。
- **同一个连接会不会被并发读？** 不会。一个连接只注册到一个 selector，只被那一个线程串行读；线程池只拿到"拼好的完整帧"，不碰连接缓冲区。**有状态的读绑死单线程，无状态的完整帧才跨线程**——记住这条，并发就乱不了。

## 第 2 步：要存消息了，先写最朴素的版本

echo 跑通后，下一步是"消息不丢"。我先不想复杂的，最朴素：**每个 topic 一个文件，来一条追加一条，每条都立刻刷盘**。用 `RandomAccessFile`：

```java
synchronized long append(byte[] data) throws IOException {
    long pos = file.getFilePointer();
    file.writeInt(data.length);
    file.write(data);
    file.getFD().sync();   // 每条都 fsync，慢但绝对不丢
    return pos;
}
```

为什么先这么"笨"？因为**这类系统的 bug 大多是丢消息、重复这种语义错误，不是慢**。我先保证"重启后消息还在"这个对错问题，性能后面再说。

同时为了让网络层别和业务搅在一起，我把"按命令字分发"抽成一个注册表：

```java
Map<Integer, Processor> registry = new HashMap<>();
Processor p = registry.get(command.code);   // 查表分发，不写一长串 if-else
```

发消息的处理器只做：校验 topic → 调存储 append → 把返回的 offset 放进响应。网络层只负责查表、编码回包。**业务和网络彻底分开**，后面加"拉消息"只需再注册一个处理器。

## 第 3 步：第二个问题——每条都 fsync，太慢了

朴素版本能跑，但一压测就慢得离谱。分析原因有两个：

1. **每条消息一次 `sync()`**。fsync 是昂贵的磁盘操作，一条一刷，吞吐被磁盘锁死。
2. `RandomAccessFile.write()` 每次都是系统调用，数据要在用户态和内核态之间拷贝。

我先解决第 2 个：换 **mmap（内存映射文件）**。`FileChannel.map()` 把文件映射进内存，之后写入就是改一块 `MappedByteBuffer`，**像写内存一样，省掉每次 write 的系统调用**：

```java
raf.setLength(size);  // mmap 必须定长，先预分配
MappedByteBuffer buf = channel.map(READ_WRITE, 0, size);
buf.putInt(len); buf.put(data);   // 写内存，不是系统调用
buf.force();                       // 这才真正落盘
```

这里踩了 mmap 的几个特性，值得记下来：

- **映射区域定长，不能动态增长**，所以必须先 `setLength` 预分配一个固定大小（我默认 1GB，参考 RocketMQ 的 segment）。写满了就得滚动到下一个文件——这是后话。
- **写进 mmap 只是改了页缓存，没落盘**，`force()` 才等价于 fsync。这就把"写入"和"刷盘"天然拆成了两件事，为下一步埋下伏笔。
- 读我用 `buf.asReadOnlyBuffer()` 再 `duplicate()` 出独立视图，和写的 position 互不干扰，并发读也安全。

## 第 4 步：第三个问题——能不能别每条都刷？

mmap 解决了写的开销，但"每条 force 一次"还在。既然写入只是改页缓存、force 才落盘，那**刷盘完全可以和写入解耦**，攒一批再刷。我模仿 RocketMQ 做了两种策略：

**同步刷盘（组提交）**：生产者写完页缓存后，提交一个"刷盘请求"然后阻塞等待；后台一个线程把同一时刻的多个请求**攒成一批，只 force 一次就唤醒整批**。

```java
// 后台线程：攒批
List<Request> batch = new ArrayList<>();
batch.add(queue.poll());      // 等第一个
queue.drainTo(batch);         // 把排队的都攒进来
mappedFile.force();           // 一次 fsync 覆盖整批
batch.forEach(r -> r.done.countDown());  // 唤醒整批
```

为什么这样快？因为 fsync 的开销大致固定，**一次刷 1 条和刷 100 条耗时差不多**，组提交把 100 条的刷盘成本摊成 1 次。而且 force 会刷掉当前所有脏页，批内请求的数据必然都被覆盖，所以唤醒时一定已持久化——**不丢**。

这里有个关键细节：**等待刷盘必须放在写锁外面**。如果持着写锁等 force，同一时刻就只有一个请求在飞，组提交根本攒不起批。所以我把 append 拆成"持锁写页缓存 → 锁外等刷盘"。

**异步刷盘（定时刷）**：写完立即返回（ACK 先于落盘），后台线程每隔比如 500ms 把所有文件 force 一次。吞吐最高，但**宕机会丢最后一段没刷的**——这是异步的固有代价，不是 bug。

两种策略做成同一个接口，注入即可切换：要"不丢"选同步，要"吞吐"选异步。

## 第 5 步：第四个问题——多 topic 流量不均，分文件刷盘没法权衡

做到这我以为挺好了，直到想到一个场景：topic A 每秒 10 万条，topic B 每秒 1 条。我现在是**每个 topic 一个文件**，刷盘要分别 force 各个文件。这就难办了：

- 刷盘频率按谁定？按 A 定，B 被频繁陪着刷；按 B 定，A 积压。
- 每个文件各刷各的，fsync 次数随 topic 数线性涨，组提交的摊销效果被稀释。

想来想去，**根源是"消息体按 topic 分文件"这个结构本身**。RocketMQ 的答案是：**所有 topic 的消息体混写进同一个顺序日志（CommitLog）**。这样：

- 顺序写一个文件，吞吐最高；
- 刷盘只 force 这一个文件，A 和 B 的消息**共用同一次 fsync**，流量不均不再是问题。

但混合带来一个新问题：消息体混在一起，**消费者怎么按 topic 顺序读**？答案是再加一层**索引（ConsumeQueue）**：每个 topic 一个极小的索引文件，每条只存"这条消息在 CommitLog 里的物理位置 + 长度"（我用了 12 字节）。

```
CommitLog（一个文件，所有 topic 混写）:
  [totalSize][topicLen][topic][bodyLen][body] ...

ConsumeQueue（每 topic 一个，12 字节/条）:
  [commitLogOffset(8)][size(4)] ...
```

写入流程变成：消息体追加进 CommitLog → 拿到物理位置 → 往该 topic 的索引追加一条 → 刷盘。读取流程：按 topic 的逻辑 offset 查索引 → 拿到物理位置 → 去 CommitLog 取消息体。

于是 **offset 的含义也变了**：从"文件里的物理字节位置"变成"topic 内的逻辑序号"（第几条消息），消费者逐条 +1 即可。这反而更自然。索引才 12 字节一条，刷盘开销远小于消息体，可以跟着一起刷，也可以异步刷、重启时从 CommitLog 重建。

到这一步，结构才长成"混合 CommitLog + 按 topic 索引"——也就是工业级 MQ 的样子。**但它不是我事先设计出来的，是"分文件刷盘没法权衡"这个问题逼出来的。**

## 复盘：这条路径教我的事

回头看，每一步的因果关系都很清楚：

| 撞上的问题 | 逼出的改动 |
|---|---|
| NIO 吞吐像单线程 | selector 只搬字节，业务进线程池 |
| 每条 fsync 太慢 + write 系统调用开销 | 换 mmap，写入与刷盘解耦 |
| 能不能攒批刷 | 同步组提交 / 异步定时刷 |
| 多 topic 流量不均，分文件难刷 | 混合 CommitLog + ConsumeQueue 索引 |

我最大的体会是：**不要一开始就追求"最好的设计"**。先写最朴素能跑的版本，保证语义对（不丢消息），再用压测和具体场景把问题一个个暴露出来，每解决一个就前进一步。技术选型是被问题逼出来的，不是背出来的——这样学到的东西，换个项目也带得走。

还有两个我明确留给下一步的坑，记在这里提醒自己：

- **重启恢复还没做**：现在写位置重启后从 0 起，会覆盖旧数据。混合日志下恢复反而清晰——扫一遍 CommitLog 就能重建各 topic 索引，这正是 RocketMQ 的做法。
- **写满滚动还没做**：单个映射文件写满会抛异常，下一步要滚动到新文件（文件名即起始 offset）。
