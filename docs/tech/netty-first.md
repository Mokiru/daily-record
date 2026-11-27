# 初识 Netty：Reactor 线程模型

## 核心组件

Netty 的并发模型可以浓缩成三个角色：

| 角色 | 职责 |
|---|---|
| `EventLoop` | 单线程，绑定一组 Channel，处理其全部 I/O 事件 |
| `ChannelPipeline` | 责任链，`ChannelHandler` 依次处理入站/出站事件 |
| `ChannelHandler` | 业务逻辑所在地，**默认运行在所属 EventLoop 线程上** |

## 一个最小的 Echo 服务端

```java{hl_lines=8-9}
EventLoopGroup boss = new NioEventLoopGroup(1);   // 负责 accept
EventLoopGroup worker = new NioEventLoopGroup();  // 负责读写
ServerBootstrap b = new ServerBootstrap()
    .group(boss, worker)
    .channel(NioServerSocketChannel.class)
    .childHandler(new ChannelInitializer<SocketChannel>() {
        protected void initChannel(SocketChannel ch) {
            ch.pipeline().addLast(new StringDecoder());
            ch.pipeline().addLast(new StringEncoder());
            ch.pipeline().addLast(new SimpleChannelInboundHandler<String>() {
                @Override
                protected void channelRead0(ChannelHandlerContext ctx, String msg) {
                    ctx.writeAndFlush("echo: " + msg);
                }
            });
        }
    });
b.bind(8080).sync();
```

!!! warning "不要在 EventLoop 里做阻塞操作"
    一个 EventLoop 服务多个 Channel，任何阻塞（数据库调用、`Thread.sleep`）都会拖垮整组连接。
    耗时任务应提交给业务线程池：`pipeline.addLast(businessPool, handler)`。

## 为什么快

1. **主从 Reactor**：boss 只 accept，worker 只读写，职责分离
2. **串行无锁化**：同一 Channel 的事件永远在同一线程处理，避免锁竞争
3. **零拷贝**：`CompositeByteBuf`、`FileRegion`、池化内存

> 下一篇拆 `ByteBuf` 的引用计数与内存池。
