import subprocess
import time
import os
import json

# ================= 1. 配置区域 =================

INPUT_VIDEO = "test_source.mp4"

# 解码测试矩阵 (hwaccel: None 表示纯 CPU)
DECODE_MATRIX = [
    {"name": "CPU_Decode", "hwaccel": None},
    {"name": "NVDEC_CUDA", "hwaccel": "cuda"},    # NVIDIA 硬件解码
    {"name": "QSV_Decode", "hwaccel": "qsv"},     # Intel 硬件解码 (核显或 Arc)
    {"name": "AMF_Decode", "hwaccel": "dxva2"},   # AMD 硬件解码 (Windows常用 dxva2 或 d3d11va)
]

# 编码测试矩阵
ENCODE_MATRIX = [
    # --- CPU 测试组 ---
    {"name": "CPU_x264_Fast", "vcodec": "libx264", "preset": "fast", "extra_args": ["-crf", "23"]},
    {"name": "CPU_x265_Med",  "vcodec": "libx265", "preset": "medium", "extra_args": ["-crf", "25"]},
    
    # --- NVIDIA (NVENC) 测试组 ---
    {"name": "NV_H264_P4", "vcodec": "h264_nvenc", "preset": "p4", "extra_args": ["-cq", "25"]},
    {"name": "NV_HEVC_P4", "vcodec": "hevc_nvenc", "preset": "p4", "extra_args": ["-cq", "27"]},
    {"name": "NV_AV1_P4",  "vcodec": "av1_nvenc",  "preset": "p4", "extra_args": ["-cq", "27"]}, # RTX 40系支持
    
    # --- Intel (QSV) 测试组 ---
    {"name": "QSV_H264_Med", "vcodec": "h264_qsv", "preset": "medium", "extra_args": ["-global_quality", "25"]},
    {"name": "QSV_HEVC_Med", "vcodec": "hevc_qsv", "preset": "medium", "extra_args": ["-global_quality", "27"]},
    {"name": "QSV_AV1_Med",  "vcodec": "av1_qsv",  "preset": "medium", "extra_args": ["-global_quality", "27"]}, # Arc 显卡支持
    
    # --- AMD (AMF) 测试组 ---
    # AMD 的 preset 通常是 speed, balanced, quality
    {"name": "AMF_H264_Bal", "vcodec": "h264_amf", "preset": "balanced", "extra_args": ["-rc", "cqp", "-qp", "25"]},
    {"name": "AMF_HEVC_Bal", "vcodec": "hevc_amf", "preset": "balanced", "extra_args": ["-rc", "cqp", "-qp", "27"]},
    {"name": "AMF_AV1_Bal",  "vcodec": "av1_amf",  "preset": "balanced", "extra_args": ["-rc", "cqp", "-qp", "27"]}, # RX 7000系支持
]

# ================= 2. 核心函数 =================

def get_video_info(filepath):
    """使用 ffprobe 获取视频帧率和总帧数"""
    print(f"🔍 正在分析输入视频: {filepath}")
    cmd = [
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=r_frame_rate,nb_frames,duration",
        "-of", "json", filepath
    ]
    
    result = subprocess.run(cmd, capture_output=True, text=True)
    info = json.loads(result.stdout)
    stream = info['streams'][0]
    
    # 解析帧率 (如 "60000/1001" 或 "30/1")
    fps_str = stream.get('r_frame_rate', '25/1')
    num, den = map(int, fps_str.split('/'))
    fps = num / den if den != 0 else 25.0
    
    # 获取总帧数 (如果 header 里没有 nb_frames，则用 duration * fps 估算)
    if 'nb_frames' in stream:
        total_frames = int(stream['nb_frames'])
    elif 'duration' in stream:
        total_frames = int(float(stream['duration']) * fps)
    else:
        total_frames = 1000 # 最后的 fallback
        print("⚠️ 无法获取准确帧数，默认使用 1000 帧进行计算。")
        
    print(f"   ✅ 分析完毕: {fps:.2f} FPS | 总帧数预估: {total_frames}\n")
    return total_frames

def test_decoding(input_file, total_frames):
    """测试纯解码性能 (输出到 null 设备)"""
    print("🚀 === 开始解码性能测试 (Decoding) ===")
    results = []
    
    for test in DECODE_MATRIX:
        print(f"▶️ 测试解码器: {test['name']}")
        
        cmd = ["ffmpeg", "-v", "error", "-y"]
        if test['hwaccel']:
            cmd.extend(["-hwaccel", test['hwaccel']])
        
        # -f null - 表示不保存文件，仅将解码后数据丢弃，测试极致吞吐量
        cmd.extend(["-i", input_file, "-f", "null", "-"])
        
        start_time = time.time()
        process = subprocess.run(cmd, capture_output=True)
        end_time = time.time()
        
        if process.returncode != 0:
            print(f"   ❌ 失败 (可能不支持该硬件加速)")
            continue
            
        elapsed = end_time - start_time
        fps = total_frames / elapsed
        print(f"   ✅ {test['name']} 解码耗时: {elapsed:.2f}秒 | 吞吐量: {fps:.2f} FPS")
        
        results.append({
            "Test": test["name"],
            "Type": "Decode",
            "Time(s)": round(elapsed, 2),
            "FPS": round(fps, 2)
        })
    print()
    return results

def test_encoding_and_vmaf(input_file, total_frames):
    """测试编码性能并计算 VMAF 质量得分"""
    print("🚀 === 开始编码性能与 VMAF 画质测试 ===")
    results = []
    
    for test in ENCODE_MATRIX:
        output_file = f"out_{test['name']}.mp4"
        vmaf_log_file = f"vmaf_{test['name']}.json"
        print(f"▶️ 测试编码器: {test['name']} ({test['vcodec']})")
        
        # --- 1. 编码测试 ---
        # 基础命令
        cmd_enc = [
            "ffmpeg", "-v", "error", "-y", "-i", input_file,
            "-c:v", test["vcodec"], "-an"
        ]
        
        # 添加预设参数
        if "preset" in test:
            cmd_enc.extend(["-preset", test["preset"]])
            
        # 灵活添加各厂商专属的码率/画质控制参数 (CRF/CQ/Global_Quality/QP)
        if "extra_args" in test:
            cmd_enc.extend(test["extra_args"])
            
        cmd_enc.append(output_file)
        
        start_time = time.time()
        process_enc = subprocess.run(cmd_enc)
        end_time = time.time()
        
        if process_enc.returncode != 0:
            print(f"   ❌ 编码失败 (你的硬件可能不支持 {test['vcodec']} 编码器)")
            continue
            
        elapsed = end_time - start_time
        fps = total_frames / elapsed
        file_size_mb = os.path.getsize(output_file) / (1024 * 1024)
        print(f"   ✅ 编码耗时: {elapsed:.2f}秒 | 速度: {fps:.2f} FPS | 体积: {file_size_mb:.2f} MB")
        
        # --- 2. VMAF 打分测试 ---
        print(f"   ⏳ 正在计算 VMAF 得分 (这可能需要一些时间)...")
        cmd_vmaf = [
            "ffmpeg", "-v", "error", "-i", output_file, "-i", input_file,
            "-filter_complex", f"[0:v][1:v]libvmaf=log_path={vmaf_log_file}:log_fmt=json",
            "-f", "null", "-"
        ]
        
        subprocess.run(cmd_vmaf)
        
        # 解析 VMAF 日志文件
        vmaf_score = 0.0
        if os.path.exists(vmaf_log_file):
            with open(vmaf_log_file, 'r') as f:
                vmaf_data = json.load(f)
                vmaf_score = vmaf_data.get('pooled_metrics', {}).get('vmaf', {}).get('mean', 0.0)
            os.remove(vmaf_log_file) # 读取完毕后清理临时日志
        else:
            print("   ⚠️ 找不到 VMAF 结果，确保 ffmpeg 编译了 libvmaf。")
            
        print(f"   🎯 VMAF 平均得分: {vmaf_score:.2f} (满分100)\n")
        
        results.append({
            "Test": test["name"],
            "Type": "Encode",
            "Time(s)": round(elapsed, 2),
            "FPS": round(fps, 2),
            "Size(MB)": round(file_size_mb, 2),
            "VMAF": round(vmaf_score, 2)
        })
    return results

# ================= 3. 主程序 =================

def main():
    if not os.path.exists(INPUT_VIDEO):
        print(f"❌ 错误: 找不到测试视频 {INPUT_VIDEO}，请先准备一个测试文件。")
        return

    total_frames = get_video_info(INPUT_VIDEO)
    
    decode_results = test_decoding(INPUT_VIDEO, total_frames)
    encode_results = test_encoding_and_vmaf(INPUT_VIDEO, total_frames)
    
    # 打印最终报告
    print("📊" + "="*20 + " 最终解码性能报告 " + "="*20 + "📊")
    print(f"{'测试名称':<15} | {'耗时(秒)':<10} | {'解码帧率(FPS)':<15}")
    print("-" * 50)
    for r in decode_results:
        print(f"{r['Test']:<15} | {r['Time(s)']:<10} | {r['FPS']:<15}")
        
    print("\n📊" + "="*15 + " 最终编码与画质报告 " + "="*15 + "📊")
    print(f"{'测试名称':<15} | {'耗时(秒)':<10} | {'编码(FPS)':<10} | {'体积(MB)':<10} | {'VMAF得分':<10}")
    print("-" * 70)
    for r in encode_results:
        print(f"{r['Test']:<15} | {r['Time(s)']:<10} | {r['FPS']:<10} | {r['Size(MB)']:<10} | {r['VMAF']:<10}")

    # 合并并保存为 JSON
    all_results = decode_results + encode_results
    with open("benchmark_pro_results.json", "w", encoding="utf-8") as f:
        json.dump(all_results, f, indent=4)
    print("\n💾 完整测试数据已保存至 benchmark_pro_results.json")

if __name__ == "__main__":
    main()
    input("\n测试完成！按 Enter 键退出...")