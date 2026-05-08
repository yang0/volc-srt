#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
火山引擎语音转字幕CLI工具
基于大模型录音文件极速版识别API
支持输出SRT和VTT格式字幕

使用方法:
    python volc_srt.py audio.mp3 -k YOUR_API_KEY

环境变量:
    VOLC_API_KEY    火山引擎API Key
"""

import argparse
import base64
import json
import os
import sys
import time
import uuid
from pathlib import Path

import requests


# 默认配置
DEFAULT_API_URL = "https://openspeech.bytedance.com/api/v3/auc/bigmodel/recognize/flash"
DEFAULT_RESOURCE_ID = "volc.seedasr.auc"

# 支持的音频格式
SUPPORTED_AUDIO_FORMATS = {'.wav', '.mp3', '.m4a', '.aac', '.ogg', '.flac', '.opus', '.wma'}


def format_time_ms(ms: int, fmt: str = "srt") -> str:
    """将毫秒时间戳转换为字幕时间格式"""
    hours = ms // 3600000
    minutes = (ms % 3600000) // 60000
    seconds = (ms % 60000) // 1000
    milliseconds = ms % 1000
    
    if fmt == "srt":
        return f"{hours:02d}:{minutes:02d}:{seconds:02d},{milliseconds:03d}"
    else:  # vtt
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{milliseconds:03d}"


def audio_file_to_base64(file_path: str) -> str:
    """将音频文件读取并转为base64编码字符串"""
    path = Path(file_path)
    
    if not path.exists():
        raise FileNotFoundError(f"音频文件不存在: {file_path}")
    
    if path.suffix.lower() not in SUPPORTED_AUDIO_FORMATS:
        raise ValueError(
            f"不支持的音频格式: {path.suffix}\n"
            f"支持的格式: {', '.join(sorted(SUPPORTED_AUDIO_FORMATS))}"
        )
    
    with open(path, 'rb') as f:
        audio_bytes = f.read()
    
    file_size_mb = len(audio_bytes) / (1024 * 1024)
    if file_size_mb > 500:
        print(f"[WARN] 音频文件较大 ({file_size_mb:.1f}MB)，可能需要更长时间处理", file=sys.stderr)
    
    return base64.b64encode(audio_bytes).decode('utf-8')


def build_request_headers(api_key: str, resource_id: str = DEFAULT_RESOURCE_ID) -> dict:
    """构建API请求头"""
    return {
        "Content-Type": "application/json",
        "x-api-key": api_key,
        "X-Api-Resource-Id": resource_id,
        "X-Api-Request-Id": str(uuid.uuid4()),
        "X-Api-Sequence": "-1",
    }


def build_request_body(
    audio_base64: str,
    model_name: str = "bigmodel",
    enable_punc: bool = True,
    enable_itn: bool = True,
    show_utterances: bool = True,
    enable_speaker_info: bool = False,
    **extra_params
) -> dict:
    """构建API请求体"""
    body = {
        "user": {
            "uid": "volc_srt_cli"
        },
        "audio": {
            "data": audio_base64
        },
        "request": {
            "model_name": model_name,
            "enable_punc": enable_punc,
            "enable_itn": enable_itn,
            "show_utterances": show_utterances,
        }
    }
    
    if enable_speaker_info:
        body["request"]["enable_speaker_info"] = True
    
    body["request"].update(extra_params)
    return body


def call_speech_api(
    api_url: str,
    headers: dict,
    body: dict,
    timeout: int = 300
) -> dict:
    """调用火山引擎语音识别API（极速版，直接返回结果）"""
    print(f"[INFO] 正在发送请求到火山引擎API...")
    print(f"       URL: {api_url}")
    print(f"       Request ID: {headers.get('X-Api-Request-Id')}")
    
    start_time = time.time()
    
    try:
        response = requests.post(
            api_url,
            headers=headers,
            json=body,
            timeout=timeout
        )
    except requests.exceptions.Timeout:
        raise RuntimeError(f"请求超时（{timeout}秒），音频文件可能过大或网络不稳定")
    except requests.exceptions.RequestException as e:
        raise RuntimeError(f"请求失败: {e}")
    
    elapsed = time.time() - start_time
    print(f"[TIME] 请求耗时: {elapsed:.2f}秒")
    
    # 检查响应头中的状态码
    status_code = response.headers.get("X-Api-Status-Code", "")
    status_message = response.headers.get("X-Api-Message", "")
    log_id = response.headers.get("X-Tt-Logid", "")
    
    print(f"[STAT] 响应状态: {status_code} - {status_message}")
    if log_id:
        print(f"[LOG]  Log ID: {log_id}")
    
    if status_code != "20000000":
        raise RuntimeError(
            f"API调用失败: {status_code} - {status_message}\n"
            f"响应内容: {response.text[:500]}"
        )
    
    try:
        result = response.json()
    except json.JSONDecodeError:
        raise RuntimeError(f"无法解析API响应: {response.text[:500]}")
    
    return result


def parse_utterances(response_data: dict) -> tuple:
    """从API响应中解析句子级别识别结果
    
    Returns:
        (utterances列表, 是否包含说话人信息)
    """
    result = response_data.get("result", {})
    utterances = result.get("utterances", [])
    has_speaker_info = False
    
    if not utterances:
        text = result.get("text", "")
        if text:
            audio_info = response_data.get("audio_info", {})
            duration = audio_info.get("duration", 0)
            return [{
                "text": text,
                "start_time": 0,
                "end_time": duration
            }], False
        return [], False
    
    # 检查是否包含说话人信息（在 additions.speaker 字段中）
    for u in utterances:
        additions = u.get("additions", {})
        if "speaker" in additions:
            has_speaker_info = True
            # 将 speaker 信息标准化到顶层，方便字幕生成使用
            u["speaker_id"] = f"说话人{additions['speaker']}"
    
    return utterances, has_speaker_info


def split_long_utterance(utterance: dict, max_chars: int = 20) -> list:
    """将长句子按标点边界智能拆分为更短的片段

    Args:
        utterance: 单个utterance字典，包含text, start_time, end_time等
        max_chars: 每段最大字符数（默认42，符合SRT最佳实践）

    Returns:
        拆分后的utterance列表，保持原有结构
    """
    text = utterance.get("text", "").strip()
    if len(text) <= max_chars:
        return [utterance]

    start_time = utterance.get("start_time", 0)
    end_time = utterance.get("end_time", 0)
    duration = end_time - start_time
    if duration <= 0:
        duration = 1  # 避免除零

    speaker_id = utterance.get("speaker_id", "")
    total_chars = len(text)

    import re

    # 按优先级定义拆分模式：句号/问号/感叹号 > 逗号/顿号 > 空格 > 硬截断
    def find_best_split(text: str, start: int, max_len: int) -> int:
        """从start开始，找不超过max_len的最佳拆分位置"""
        if start + max_len >= len(text):
            return len(text)
        
        search_end = min(start + max_len, len(text))
        segment = text[start:search_end]
        
        # 优先在标点处拆分（从后往前找最近的标点）
        for pattern in [r'[。！？；]', r'[，、]', r'\s+']:
            matches = list(re.finditer(pattern, segment))
            if matches:
                # 返回最后一个匹配的结束位置（相对于segment的偏移）
                return start + matches[-1].end()
        
        # 没有合适的标点，硬截断在max_len处
        return start + max_len

    # 生成片段
    result = []
    pos = 0

    while pos < total_chars:
        split_pos = find_best_split(text, pos, max_chars)
        if split_pos <= pos:
            split_pos = min(pos + max_chars, total_chars)
        
        segment_text = text[pos:split_pos].strip()
        if not segment_text:
            pos = split_pos
            continue

        seg_start = start_time + int((pos / total_chars) * duration)
        seg_end = start_time + int((split_pos / total_chars) * duration) if split_pos < total_chars else end_time

        seg = {
            "text": segment_text,
            "start_time": seg_start,
            "end_time": seg_end,
        }
        if speaker_id:
            seg["speaker_id"] = speaker_id
        result.append(seg)
        pos = split_pos

    return result if result else [utterance]


def split_all_long_utterances(utterances: list, max_chars: int = 20) -> list:
    """对所有utterances进行智能断句

    Args:
        utterances: utterance列表
        max_chars: 每段最大字符数

    Returns:
        拆分后的utterance列表
    """
    result = []
    for u in utterances:
        result.extend(split_long_utterance(u, max_chars))
    return result


def generate_srt(utterances: list, has_speaker_info: bool = False, max_chars: int = None) -> str:
    """生成SRT格式字幕
    
    Args:
        utterances: 句子列表
        has_speaker_info: 是否包含说话人信息
        max_chars: 每行最大字符数（默认20，适合中文场景）。超过此长度会自动断句
    """
    if max_chars is None:
        max_chars = 20  # 中文场景最佳实践：每行不超过 20 个字符
    
    # 先对长句进行智能拆分
    utterances = split_all_long_utterances(utterances, max_chars)
    
    lines = []
    for i, utterance in enumerate(utterances, 1):
        text = utterance.get("text", "").strip()
        if not text:
            continue
        
        start_time = utterance.get("start_time", 0)
        end_time = utterance.get("end_time", 0)
        
        lines.append(str(i))
        lines.append(f"{format_time_ms(start_time, 'srt')} --> {format_time_ms(end_time, 'srt')}")
        
        # 添加说话人标记
        if has_speaker_info:
            speaker_id = utterance.get("speaker_id", "")
            if speaker_id:
                text = f"[{speaker_id}] {text}"
        
        lines.append(text)
        lines.append("")
    
    return "\n".join(lines)


def generate_vtt(utterances: list, title: str = "", has_speaker_info: bool = False, max_chars: int = None) -> str:
    """生成VTT（WebVTT）格式字幕
    
    Args:
        utterances: 句子列表
        title: 字幕标题
        has_speaker_info: 是否包含说话人信息
        max_chars: 每行最大字符数（默认20，适合中文场景）。超过此长度会自动断句
    """
    if max_chars is None:
        max_chars = 20  # 中文场景最佳实践：每行不超过 20 个字符
    
    # 先对长句进行智能拆分
    utterances = split_all_long_utterances(utterances, max_chars)
    
    lines = ["WEBVTT"]
    
    if title:
        lines.append(f"\nNOTE {title}")
    
    lines.append("")
    
    for i, utterance in enumerate(utterances, 1):
        text = utterance.get("text", "").strip()
        if not text:
            continue
        
        start_time = utterance.get("start_time", 0)
        end_time = utterance.get("end_time", 0)
        
        lines.append(str(i))
        lines.append(f"{format_time_ms(start_time, 'vtt')} --> {format_time_ms(end_time, 'vtt')}")
        
        # 添加说话人标记
        if has_speaker_info:
            speaker_id = utterance.get("speaker_id", "")
            if speaker_id:
                text = f"[{speaker_id}] {text}"
        
        lines.append(text)
        lines.append("")
    
    return "\n".join(lines)


def generate_text(utterances: list) -> str:
    """生成纯文本格式"""
    texts = []
    for utterance in utterances:
        text = utterance.get("text", "").strip()
        if text:
            texts.append(text)
    
    return "\n".join(texts)


def save_subtitle(content: str, output_path: str) -> None:
    """保存字幕文件"""
    output_file = Path(output_path)
    output_file.parent.mkdir(parents=True, exist_ok=True)
    
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write(content)
    
    print(f"[OK]   字幕已保存: {output_file.absolute()}")
    print(f"       文件大小: {output_file.stat().st_size} 字节")


def process_audio(
    audio_path: str,
    api_key: str,
    output_path: str = None,
    format_type: str = "srt",
    api_url: str = DEFAULT_API_URL,
    resource_id: str = DEFAULT_RESOURCE_ID,
    max_chars: int = None,
    **api_params
) -> str:
    """处理音频文件并生成字幕"""
    audio_file = Path(audio_path)
    if not audio_file.exists():
        raise FileNotFoundError(f"音频文件不存在: {audio_path}")
    
    if not output_path:
        output_path = audio_file.with_suffix(f".{format_type}")
    
    print(f"[AUDIO]处理音频文件: {audio_file.name}")
    print(f"       格式: {audio_file.suffix}")
    print(f"       大小: {audio_file.stat().st_size / 1024:.1f} KB")
    
    print("[WORK] 正在编码音频文件...")
    audio_base64 = audio_file_to_base64(audio_path)
    
    headers = build_request_headers(api_key, resource_id)
    body = build_request_body(audio_base64, **api_params)
    
    response = call_speech_api(api_url, headers, body)
    
    utterances, has_speaker_info = parse_utterances(response)
    
    if not utterances:
        raise RuntimeError("API未返回有效的识别结果")
    
    print(f"[OK]   识别完成，共 {len(utterances)} 句")
    if has_speaker_info:
        print("       已启用说话人分离")
    
    audio_info = response.get("audio_info", {})
    duration_ms = audio_info.get("duration", 0)
    if duration_ms:
        print(f"       音频时长: {duration_ms / 1000:.1f} 秒")
    
    if format_type == "srt":
        subtitle_content = generate_srt(utterances, has_speaker_info, max_chars=max_chars)
    elif format_type == "vtt":
        subtitle_content = generate_vtt(utterances, title=audio_file.stem, has_speaker_info=has_speaker_info, max_chars=max_chars)
    elif format_type == "txt":
        subtitle_content = generate_text(utterances)
    else:
        raise ValueError(f"不支持的输出格式: {format_type}")
    
    save_subtitle(subtitle_content, output_path)
    
    return subtitle_content


def main():
    parser = argparse.ArgumentParser(
        description="火山引擎语音转字幕工具 - 将音频文件转为SRT/VTT字幕",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  # 基本用法（输出SRT字幕）
  volc-srt audio.mp3

  # 指定输出格式为VTT
  volc-srt audio.mp3 -f vtt

  # 指定输出路径
  volc-srt audio.mp3 -o subtitle.srt

  # 启用说话人分离（多人对话场景）
  volc-srt audio.wav --speaker

  # 禁用标点（纯文本识别）
  volc-srt audio.mp3 --no-punc

  # 禁用ITN（保留数字原文）
  volc-srt audio.mp3 --no-itn

  # 限制每行字幕最大字符数（默认20，适合中文场景）
  volc-srt audio.mp3 --max-chars 35

环境变量:
  VOLC_API_KEY    火山引擎语音识别API Key（优先级低于命令行参数）
                  设置方法: set VOLC_API_KEY=your_api_key
        """
    )
    
    parser.add_argument(
        "audio",
        help="输入音频文件路径"
    )
    
    parser.add_argument(
        "-o", "--output",
        help="输出字幕文件路径（默认: 与音频同名）"
    )
    
    parser.add_argument(
        "-f", "--format",
        choices=["srt", "vtt", "txt"],
        default="srt",
        help="输出格式: srt(默认), vtt, txt"
    )
    
    parser.add_argument(
        "-k", "--api-key",
        help="火山引擎语音识别API Key"
    )
    
    parser.add_argument(
        "--api-url",
        default=DEFAULT_API_URL,
        help=f"API接口地址（默认: {DEFAULT_API_URL}）"
    )
    
    parser.add_argument(
        "--resource-id",
        default=DEFAULT_RESOURCE_ID,
        help=f"资源ID（默认: {DEFAULT_RESOURCE_ID}）"
    )
    
    parser.add_argument(
        "--model",
        default="bigmodel",
        help="识别模型名称（默认: bigmodel）"
    )
    
    parser.add_argument(
        "--no-punc",
        action="store_true",
        help="禁用自动添加标点"
    )
    
    parser.add_argument(
        "--no-itn",
        action="store_true",
        help="禁用ITN（逆文本规范化），保留阿拉伯数字等原文"
    )
    
    parser.add_argument(
        "--speaker",
        action="store_true",
        default=True,
        help="启用说话人分离（默认开启，10人以内效果较好）"
    )
    parser.add_argument(
        "--no-speaker",
        action="store_false",
        dest="speaker",
        help="禁用说话人分离"
    )
    
    parser.add_argument(
        "--timeout",
        type=int,
        default=300,
        help="API请求超时时间（秒，默认: 300）"
    )
    
    parser.add_argument(
        "--max-chars",
        type=int,
        default=20,
        help="每行字幕最大字符数（默认: 20，适合中文场景，建议范围: 15-35）"
    )
    
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="显示详细信息"
    )
    
    args = parser.parse_args()
    
    # 获取API Key（命令行 > 环境变量）
    api_key = args.api_key or os.environ.get("VOLC_API_KEY")
    
    if not api_key:
        print("[ERR]  错误: 未提供API Key", file=sys.stderr)
        print("       请使用 -k 参数指定，或设置 VOLC_API_KEY 环境变量", file=sys.stderr)
        sys.exit(1)
    
    try:
        api_params = {
            "model_name": args.model,
            "enable_punc": not args.no_punc,
            "enable_itn": not args.no_itn,
            "enable_speaker_info": args.speaker,
        }
        
        subtitle = process_audio(
            audio_path=args.audio,
            api_key=api_key,
            output_path=args.output,
            format_type=args.format,
            api_url=args.api_url,
            resource_id=args.resource_id,
            max_chars=args.max_chars,
            **api_params
        )
        
        if args.verbose:
            print("\n--- 字幕内容预览 ---")
            preview_lines = subtitle.split('\n')[:20]
            print('\n'.join(preview_lines))
            if len(subtitle.split('\n')) > 20:
                print("...")
        
        print("\n[DONE] 完成!")
        
    except FileNotFoundError as e:
        print(f"[ERR]  文件错误: {e}", file=sys.stderr)
        sys.exit(1)
    except ValueError as e:
        print(f"[ERR]  参数错误: {e}", file=sys.stderr)
        sys.exit(1)
    except RuntimeError as e:
        print(f"[ERR]  API错误: {e}", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print("\n[WARN] 操作已取消", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"[ERR]  未知错误: {e}", file=sys.stderr)
        if args.verbose:
            import traceback
            traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
