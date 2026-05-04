# volc-srt - 火山引擎语音转字幕 CLI 工具

> 基于火山引擎大模型语音识别 API，一键将音频文件转为带时间戳的 SRT/VTT 字幕文件

## 功能特性

- **支持多种音频格式**：wav, mp3, m4a, aac, ogg, flac, opus, wma
- **多种输出格式**：SRT、VTT、纯文本
- **自动时间戳对齐**：句子级别精确时间戳
- **说话人分离**：支持多人对话场景，自动标注不同说话人
- **npm 全局安装**：安装后任意目录可用 `volc-srt` 命令
- **大文件支持**：自动 base64 编码上传

## 安装

### 方式一：npm 全局安装（推荐）

```bash
# 从 npm 安装
npm install -g volc-srt

# 或从源码链接（开发模式）
git clone https://github.com/yang0/volc-srt.git
cd volc-srt
npm link
```

### 方式二：直接运行 Python 脚本

```bash
# 安装 Python 依赖
pip install -r requirements.txt

# 或
pip install requests
```

## 配置 API Key

> **注意**：首次使用需要获取火山引擎语音识别服务的 API Key。
> 访问 [火山引擎控制台](https://console.volcengine.com/) → 语音识别服务 → 创建应用获取。

### 方式一：环境变量（推荐）

```bash
# Windows PowerShell
$env:VOLC_API_KEY="你的API_KEY"

# Windows CMD
set VOLC_API_KEY=你的API_KEY

# Linux / Mac
export VOLC_API_KEY=你的API_KEY
```

### 方式二：命令行参数

```bash
volc-srt audio.mp3 -k 你的API_KEY
```

## 快速开始

```bash
# 设置环境变量（只需一次）
$env:VOLC_API_KEY="你的API_KEY"

# 基本用法 - 生成 SRT 字幕（默认）
volc-srt audio.mp3

# 输出 VTT 格式
volc-srt audio.mp3 -f vtt

# 输出纯文本
volc-srt audio.mp3 -f txt

# 指定输出路径
volc-srt audio.mp3 -o ./output/subtitle.srt
```

## 高级用法

### 多人对话场景 - 说话人分离

```bash
# 启用说话人分离（适合会议/播客/访谈）
volc-srt meeting.wav --speaker
```

输出示例：
```
[说话人1] 大家好，欢迎收听我们的播客节目。
[说话人2] 今天我们来聊聊最近的技术进展。
[说话人1] 好的，这个话题很有趣。
```

### 禁用标点（纯文本识别）

```bash
volc-srt audio.mp3 --no-punc
```

### 禁用 ITN（保留阿拉伯数字原文）

```bash
volc-srt audio.mp3 --no-itn
```

> ITN（逆文本规范化）：默认会将"一百二十三"转为"123"。使用 `--no-itn` 可保留原文。

### 显示详细信息

```bash
volc-srt audio.mp3 -v
```

### 限制每行字幕最大字符数

```bash
# 限制每行最多35个字符（适合中文场景，默认42）
volc-srt audio.mp3 --max-chars 35
```

> 当识别出的句子超过指定字符数时，会自动按标点边界智能拆分。支持按句号、逗号等标点优先拆分，必要时进行硬截断。

**行业标准参考**：
- **Netflix 标准**：英文 42 字符/行，中文 16-23 字/行
- **BBC 标准**：37 字符/行
- **YouTube 推荐**：42 字符/行
- **阅读速度**：成人内容建议不超过 20 字符/秒

**中文场景建议**：`--max-chars 20`（中文字符较宽，每行 15-20 字阅读体验最佳）

## 命令行参数

```
volc-srt [options] <audio>

参数:
  audio                     输入音频文件路径

选项:
  -o, --output <path>       输出字幕文件路径（默认: 与音频同名）
  -f, --format <format>     输出格式: srt(默认) | vtt | txt
  -k, --api-key <key>       火山引擎 API Key
  --speaker                 启用说话人分离（10人以内）
  --no-punc                 禁用自动添加标点
  --no-itn                  禁用数字规范化
  --max-chars <n>           每行字幕最大字符数（默认: 42，建议范围: 28-50）
  --timeout <seconds>       请求超时时间（默认: 300秒）
  -v, --verbose             显示详细信息
  -h, --help                显示帮助信息
```

## 输出示例

### SRT 格式
```srt
1
00:00:01,790 --> 00:00:03,950
欢迎收听豆包 AI 播客节目。

2
00:00:07,140 --> 00:00:08,820
哈喽，大家好，欢迎收听我们的播客。
```

### VTT 格式
```vtt
WEBVTT

1
00:00:01.790 --> 00:00:03.950
欢迎收听豆包 AI 播客节目。

2
00:00:07.140 --> 00:00:08.820
哈喽，大家好，欢迎收听我们的播客。
```

## 技术说明

- **API 端点**：`https://openspeech.bytedance.com/api/v3/auc/bigmodel/recognize/flash`
- **认证方式**：Header 中传递 `x-api-key`
- **资源 ID**：`volc.seedasr.auc`
- **识别模型**：`bigmodel`
- **时间戳精度**：毫秒级

## 常见问题

**Q: 支持哪些音频格式？**
A: 支持 wav, mp3, m4a, aac, ogg, flac, opus, wma 等常见格式。

**Q: 文件大小有限制吗？**
A: API 本身支持大文件，但建议使用 5 分钟以内的音频以获得最佳效果。大于 500MB 的文件会有警告提示。

**Q: 识别准确率如何？**
A: 基于火山引擎大模型，对中文语音识别效果优秀，支持带口音、噪声环境下的识别。

**Q: 说话人分离效果如何？**
A: 10 人以内效果较好。如果音频中音量、距离有明显变化，可能无法保证区分效果。

**Q: 如何获取 API Key？**
A: 访问 [火山引擎控制台](https://console.volcengine.com/) → 语音识别服务 → 创建应用获取。

## 依赖

- Node.js >= 14（用于 npm 全局安装）
- Python >= 3.7（运行核心脚本）
- requests（Python HTTP 库）

## License

MIT
