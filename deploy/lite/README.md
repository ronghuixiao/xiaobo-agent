# 小柏 Xiaobai 精简部署

适用于已重装的 Ubuntu 24.04，使用 Python 3.12、systemd 和 SQLite。包内无数据库、私人配置、模型权重、Git 历史和服务器密钥。首次启动时创建空库，正常重启保留数据。默认只供可信单人通过本机或 SSH 隧道使用。不要将应用或 Ollama 直接暴露在公网。

## 选择推理方式

| 模式 | 本机需要什么 | 使用边界 |
|---|---|---|
| API | Python 服务和 SQLite | 使用自己信任的 HTTPS 兼容服务和全新密钥。对话、选中记忆和工具结果可能发送给服务商，抽取信息也会调用模型，可能计费。 |
| Ollama | 另需本机的 Ollama 与已安装的本地模型 | 只访问 127.0.0.1:11434，模板中的模型名可替换。4 GB 主机需要测内存和延迟，先保持单并发。服务启动不代表模型已就绪。 |

两种模式都使用关键词检索，避免常驻额外的向量模型。包含聊天、会话切换、反馈、四个只读工具和“今日任务”清单录入。未启用微信、飞书、主动推送、仪表盘、自动完成和批量改期。单人各对话共享长期资料和任务，反馈只影响当前会话。浏览器仅保存会话编号。

## 重装后首次部署

在腾讯云控制台核实新系统、登录账号和主机指纹。限制 SSH 来源，启用新登录密钥，撤销旧机器人连接、API 和部署凭据。不要把旧机文件或旧数据盘挂回应用。公钥可放服务器，私钥只留本机。遇到主机身份变化先通过控制台核实，不要关闭校验。

可在仓库根目录用 `python deploy/lite/build.py ../xiaobo-lite.tar.gz` 构建。将压缩包传到新主机登录用户的家目录，先核对 SHA256。以下命令用于全新环境，有同名服务或数据目录时先检查，避免覆盖。

```bash
sha256sum ~/xiaobo-lite.tar.gz
sudo apt-get update
sudo apt-get install -y python3-venv
sudo mkdir /opt/xiaobo-lite
sudo tar -xzf ~/xiaobo-lite.tar.gz --strip-components=1 --no-same-owner -C /opt/xiaobo-lite
cd /opt/xiaobo-lite
sudo python3 -m venv .venv
sudo .venv/bin/python -m pip install -r deploy/lite/requirements.txt
sudo .venv/bin/python -m pip check
```

从以下两条命令中选一条，生成仅 root 可读写的配置文件。切换模式时先备份现有配置，替换后重启服务。

```bash
sudo install -m 600 deploy/lite/api.env.example /etc/xiaobo-lite.env
```

```bash
sudo install -m 600 deploy/lite/ollama.env.example /etc/xiaobo-lite.env
```

用 `sudoedit /etc/xiaobo-lite.env` 在服务器上填写配置。API 模式填供应商给出的完整 HTTPS 基地址、模型 ID 和新密钥。不要把密钥写进命令历史或提交到 Git。Ollama 模式需先按 [Linux 官方安装说明](https://docs.ollama.com/linux) 准备本机推理服务和相应模型。两个模式都不需要从旧盘复制配置。

```bash
sudo install -m 644 deploy/lite/xiaobo-lite.service /etc/systemd/system/xiaobo-lite.service
sudo systemctl daemon-reload
sudo systemctl enable --now xiaobo-lite
sudo systemctl status xiaobo-lite --no-pager
curl --fail http://127.0.0.1:8088/health
```

在个人电脑运行 `ssh -N -L 127.0.0.1:8088:127.0.0.1:8088 xiaobo-clean`，将示例别名替换为已核验的本机 SSH 别名。隧道保持开启，浏览器访问 http://127.0.0.1:8088/chat 。关闭隧道不会停止云端程序。

## 验收

1. 首次打开会话应为空。健康检查只验证服务已启动。输入“你好”确认真实推理可用。
2. 输入“今日任务：读书；整理笔记”，再问“请用工具查我今天的待办”，点反馈菜单的工具记录。应检查是否实际调用 query_tasks，不能仅凭回复文字判断。
3. 针对两条不同的模型回复各点一次“少翻旧账”，查看偏好。新开对话应没有该反馈。原会话撤回一次后应回到观察中。
4. 重启后再验证历史和反馈。数据保存在 /var/lib/xiaobo-lite/memory.db。备份应使用一致的 SQLite 副本并另地保存，避免把数据库放进代码包。

## Harness 与反馈

模型决策、只读工具执行、结果回注和再次决策共用同一条循环。工具最多执行三次，单轮模型生成限时 90 秒，异步工具等待上限 5 秒。重复参数、非法请求和失败都会停止。限制适用于模型调用工具的流程，其他业务代码、模型抽取与后台任务另行管理。通过 /轨迹 查看上一轮模型次数、工具、耗时和结束原因，不展示参数与结果。

对上一条回复发送 /反馈 太长、/反馈 少翻旧账 或 /反馈 少追问。每种反馈在两条不同回复上触发后生效。/进化 查看，/撤回反馈 回退最近一条。同一条回复的重复操作不会累计。“少翻旧账”控制自动查找旧对话，明确要求回忆时保留检索。近期上下文、个人事实、学习记录和显式工具查询仍可能参与回答。

读取同一会话最近 10 条消息的结构化结果。同一类格式错误、重复调用或次数耗尽出现两次后，临时加入固定纠偏规则并将温度调整到 0.2。下一次工具成功并给出答复后清除，或随窗口过期。不会从对话生成可执行代码、修改权限或更新模型权重。保留了外挂评测集与离线回归，真实效果仍需对照实验。

## 已认证的代理模式

在应用环境指定空格分隔的账号白名单，例如 XIAOBAI_ACCOUNTS="xiaobo demo"。账号名以小写字母开始，只用小写字母、数字、下划线和短横线，最多 32 字符。原账号 xiaobo 使用原库，其他账号使用同目录 accounts/账号名/memory.db。只允许受信任的本机进程接触后端。Nginx 必须对所有聊天、流式和历史路径先执行 HTTPS 登录验证，覆盖客户端传入的标头，使用 `proxy_set_header X-Xiaobai-User $remote_user;`，清除 Authorization 后转发给回环地址。账号需要同时在认证层和应用白名单配置。停用时先撤销登录，保留数据库，账号名不能重新分配给其他人。关闭白名单会切换回单人模式，禁止在多用户代理后清空白名单。服务使用单进程。

## 验证

部署目录运行 `.venv/bin/python -m deploy.lite.evaluate`。需 Ollama 和对应模型。临时数据库和合成问题独立于生产数据。AGENT 检查明确指令的回复与轨迹，MODEL 检查单标签分类。最后一列为毫秒，包含请求开销。首次加载可能较慢。
