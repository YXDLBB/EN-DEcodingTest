import subprocess
import time
import os
import json
import platform

if platform.system() == "Windows":
    import winreg

# ================= 0. 运行模式选择 =================
print("="*60)
print("  🎬 视频编解码多维度基准测试套件")
print("="*60)
print("  请选择测试模式：")
print("  [1] 精简模式 (极速验证：仅测 1个默认预设 x 1个默认质量)")
print("  [2] 进阶模式 (标准评测：测试 3个常用预设 x 4个常用质量)")
print("  [3] 全量模式 (极限压榨：测试 全部预设 x 全部质量，耗时极长)")
print("="*60)

mode_choice = input("👉 请输入模式编号 [默认 1]: ").strip()
if mode_choice not in ["1", "2", "3"]:
    mode_choice = "1"
    print("   自动选择: [1] 精简模式\n")

# ================= 1. 配置区域 =================

INPUT_VIDEO = "test_source.y4m"
OUTPUT_DIR = "benchmark_videos" 

ENABLE_VMAF = True     # 如果想画 RD 曲线，建议强烈开启此项 (需忍受极长测试时间)
COOLDOWN_SECONDS = 0    # 防降频冷却

# 🌟 核心升级：增加 quality_levels (CRF/CQ/QP) 数组
# 注意：为了防止组合爆炸，这里只选了极具代表性的 3 个预设 和 4 个质量档位
ENCODER_BASE_CONFIGS = [
    # --- CPU 测试组 ---
    {
        "prefix": "CPU_H264", "vcodec": "libx264", "preset_arg": "-preset", "quality_arg": ["-crf"], "extra_args": [],
        "full_presets": ["ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow"],
        "m1_presets": ["medium"], "m2_presets": ["fast", "medium", "slow"],
        "m1_qualities": [23], "m2_qualities": [18, 23, 28, 32]
    },
    {
        "prefix": "CPU_HEVC", "vcodec": "libx265", "preset_arg": "-preset", "quality_arg": ["-crf"], "extra_args": [],
        "full_presets": ["ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow"],
        "m1_presets": ["medium"], "m2_presets": ["fast", "medium", "slow"],
        "m1_qualities": [25], "m2_qualities": [20, 25, 30, 35]
    },
    {
        "prefix": "CPU_AV1", "vcodec": "libsvtav1", "preset_arg": "-preset", "quality_arg": ["-crf"], "extra_args": [],
        "full_presets": [str(i) for i in range(13, -1, -1)], # 动态生成 "13" 到 "0" 的全部 AV1 预设
        "m1_presets": ["8"], "m2_presets": ["10", "8", "6"],
        "m1_qualities": [28], "m2_qualities": [22, 28, 34, 40]
    },
    {
        "prefix": "CPU_VVC", "vcodec": "libvvenc", "preset_arg": "-preset", "quality_arg": ["-qp"], "extra_args": [],
        "full_presets": ["faster", "fast", "medium", "slow", "slower"], 
        "m1_presets": ["fast"], "m2_presets": ["faster", "fast", "medium"],
        "m1_qualities": [27], "m2_qualities": [22, 27, 32, 37]
    },
    {
        "prefix": "CPU_VP9", "vcodec": "libvpx-vp9", "preset_arg": "-cpu-used", "quality_arg": ["-crf"], "extra_args": ["-b:v", "0"], 
        "full_presets": ["5", "4", "3", "2", "1", "0"], # 5最快，0极度慢
        "m1_presets": ["3"], "m2_presets": ["4", "2", "1"],
        "m1_qualities": [28], "m2_qualities": [22, 28, 34, 40]
    },
    
    # --- NVIDIA (NVENC) 测试组 ---
    {
        "prefix": "NV_H264", "vcodec": "h264_nvenc", "preset_arg": "-preset", "quality_arg": ["-cq"], "extra_args": ["-rc", "vbr"],
        "full_presets": ["p1", "p2", "p3", "p4", "p5", "p6", "p7"],
        "m1_presets": ["p4"], "m2_presets": ["p2", "p4", "p6"],
        "m1_qualities": [23], "m2_qualities": [18, 23, 28, 32]
    },
    {
        "prefix": "NV_HEVC", "vcodec": "hevc_nvenc", "preset_arg": "-preset", "quality_arg": ["-cq"], "extra_args": ["-rc", "vbr"],
        "full_presets": ["p1", "p2", "p3", "p4", "p5", "p6", "p7"],
        "m1_presets": ["p4"], "m2_presets": ["p2", "p4", "p6"],
        "m1_qualities": [25], "m2_qualities": [20, 25, 30, 35]
    },
    {
        "prefix": "NV_AV1", "vcodec": "av1_nvenc", "preset_arg": "-preset", "quality_arg": ["-cq"], "extra_args": ["-rc", "vbr"],
        "full_presets": ["p1", "p2", "p3", "p4", "p5", "p6", "p7"],
        "m1_presets": ["p4"], "m2_presets": ["p2", "p4", "p6"],
        "m1_qualities": [28], "m2_qualities": [22, 28, 34, 40]
    },

    # --- Intel (QSV) 测试组 ---
    {
        "prefix": "QSV_H264", "vcodec": "h264_qsv", "preset_arg": "-preset", "quality_arg": ["-global_quality"], "extra_args": [],
        "full_presets": ["veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow"],
        "m1_presets": ["medium"], "m2_presets": ["fast", "medium", "slow"],
        "m1_qualities": [23], "m2_qualities": [18, 23, 28, 32]
    },
    {
        "prefix": "QSV_HEVC", "vcodec": "hevc_qsv", "preset_arg": "-preset", "quality_arg": ["-global_quality"], "extra_args": [],
        "full_presets": ["veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow"],
        "m1_presets": ["medium"], "m2_presets": ["fast", "medium", "slow"],
        "m1_qualities": [25], "m2_qualities": [20, 25, 30, 35]
    },
    {
        "prefix": "QSV_AV1", "vcodec": "av1_qsv", "preset_arg": "-preset", "quality_arg": ["-global_quality"], "extra_args": [],
        "full_presets": ["veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow"],
        "m1_presets": ["medium"], "m2_presets": ["fast", "medium", "slow"],
        "m1_qualities": [28], "m2_qualities": [22, 28, 34, 40]
    },
    {
        "prefix": "QSV_VP9", "vcodec": "vp9_qsv", "preset_arg": "-preset", "quality_arg": ["-global_quality"], "extra_args": [],
        "full_presets": ["veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow"],
        "m1_presets": ["medium"], "m2_presets": ["fast", "medium", "slow"],
        "m1_qualities": [28], "m2_qualities": [22, 28, 34, 40]
    },

    # --- AMD AMF 测试组 ---
    {
        "prefix": "AMF_H264", "vcodec": "h264_amf", "preset_arg": "-quality", "extra_args": [],
        "full_presets": ["speed", "balanced", "quality"],
        "m1_presets": ["balanced"], "m2_presets": ["speed", "balanced", "quality"],
        "m1_qualities": [23], "m2_qualities": [18, 23, 28, 32],
        "quality_arg": ["amf_cqp"]
    },
    {
        "prefix": "AMF_HEVC", "vcodec": "hevc_amf", "preset_arg": "-quality", "extra_args": [],
        "full_presets": ["speed", "balanced", "quality"],
        "m1_presets": ["balanced"], "m2_presets": ["speed", "balanced", "quality"],
        "m1_qualities": [25], "m2_qualities": [20, 25, 30, 35],
        "quality_arg": ["amf_cqp"]
    },
    {
        "prefix": "AMF_AV1", "vcodec": "av1_amf","preset_arg" : "-quality","extra_args": [],
        "full_presets": ["speed", "balanced", "quality"],
        "m1_presets": ["balanced"], "m2_presets": ["speed", "balanced", "quality"],
        "m1_qualities": [25], "m2_qualities": [20, 25, 30, 35],
        "quality_arg": ["amf_cqp"]
    }
]

# 动态生成 3D 测试矩阵 (Codec x Preset x Quality)
ENCODE_MATRIX = []
for cfg in ENCODER_BASE_CONFIGS:
    # 1. 根据模式，选择要测试的预设 (Preset) 数组
    if mode_choice == "1":
        target_presets = cfg["m1_presets"]
    elif mode_choice == "2":
        target_presets = cfg["m2_presets"]
    else:
        target_presets = cfg["full_presets"]  # 全量模式：使用所有的预设

    # 2. 根据模式，选择要测试的质量 (CRF/QP) 数组
    if mode_choice == "1":
        target_qualities = cfg["m1_qualities"]
    elif mode_choice == "2":
        target_qualities = cfg["m2_qualities"]
    else:
        target_qualities = list(range(52))    # 🌟 全量模式：暴力生成 0 到 51 的所有数值

    # 3. 组装最终矩阵
    for preset in target_presets:
        for q in target_qualities:
            # 兼容 AMD AMF 必须分别指定 I/P/B 帧 QP 的特殊情况
            if cfg["quality_arg"] == ["amf_cqp"]:
                q_args = ["-rc", "cqp", "-qp_i", str(q), "-qp_p", str(q), "-qp_b", str(q)]
            else:
                q_args = cfg["quality_arg"] + [str(q)]
                
            ENCODE_MATRIX.append({
                "name": f"{cfg['prefix']}_{preset}_q{q}",
                "vcodec": cfg["vcodec"],
                "preset_arg": cfg["preset_arg"],
                "preset": preset,
                "q_args": q_args,
                "q_val": q,
                "extra_args": cfg["extra_args"]
            })

DECODE_HW_MATRIX = [
    # --- 纯软解 ---
    {"name": "CPU_Native", "hwaccel": None},

    # --- Windows 通用图形 API (AMD / Intel / NVIDIA 均可尝试) ---
    {"name": "D3D11VA", "hwaccel": "d3d11va"}, # 目前最稳、兼容性最好的 Windows 硬解 API
    {"name": "D3D12VA", "hwaccel": "d3d12va"}, # 微软力推的新一代底层 API，CPU 调度开销更低
    {"name": "DXVA2",   "hwaccel": "dxva2"},   # 经典的 Windows 硬解老旧 API，作为对照组
    {"name": "Vulkan",  "hwaccel": "vulkan"},  # 跨平台现代 API，近期 FFmpeg 重点优化的解码路径

    # --- 各厂商专属原生 API ---
    {"name": "NVIDIA_CUDA", "hwaccel": "cuda"}, # NVIDIA 显卡专属 CUDA 通道
    {"name": "Intel_QSV",   "hwaccel": "qsv"},  # Intel 显卡专属 Quick Sync 通道

    # --- 其他操作系统专属 (方便这份脚本在其他电脑上跨平台运行) ---
    {"name": "Linux_VAAPI", "hwaccel": "vaapi"},           # Linux 系统的标准开源硬解 (AMD/Intel)
    {"name": "Mac_VToolbox", "hwaccel": "videotoolbox"},   # 苹果 Mac / M 系列芯片原生硬解
]

# ================= 2. 系统信息收集 =================
def get_system_info():
    # ... (此处与之前完全一致，为节省篇幅略过，请直接粘贴上一版的 get_system_info 代码) ...
    print("🔍 正在收集系统与硬件信息...")
    info = {"OS": f"{platform.system()} {platform.release()} ({platform.machine()})", "CPU": "Unknown CPU", "GPU": [], "FFmpeg_Version": "Unknown"}
    try:
        if platform.system() == "Windows":
            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
            cpu_name, _ = winreg.QueryValueEx(key, "ProcessorNameString")
            info["CPU"] = cpu_name.strip()
    except: info["CPU"] = "Unknown CPU"
    try:
        if platform.system() == "Windows":
            cmd = 'powershell -NoProfile -Command "Get-CimInstance -ClassName Win32_VideoController | Select-Object -ExpandProperty Name"'
            output = subprocess.check_output(cmd, shell=True, text=True, stderr=subprocess.DEVNULL).strip().split('\n')
            info["GPU"] = [g.strip() for g in output if g.strip()]
    except: info["GPU"] = ["Failed to detect GPU"]
    try:
        output = subprocess.check_output(["ffmpeg", "-version"], stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='ignore')
        info["FFmpeg_Version"] = output.split('\n')[0].strip()
    except: pass
    print("   ✅ 信息收集完毕!\n")
    return info

# ================= 3. 核心测试逻辑 =================
def get_video_info(filepath):
    # ... (与之前完全一致，获取帧数) ...
    cmd = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate,nb_frames,duration", "-of", "json", filepath]
    info = json.loads(subprocess.run(cmd, capture_output=True, text=True).stdout)
    stream = info['streams'][0]
    num, den = map(int, stream.get('r_frame_rate', '25/1').split('/'))
    fps = num / den if den != 0 else 25.0
    if 'nb_frames' in stream: total_frames = int(stream['nb_frames'])
    elif 'duration' in stream: total_frames = int(float(stream['duration']) * fps)
    else: total_frames = 1000
    print(f"   ▶️ 原视频预估总帧数: {total_frames}\n")
    return total_frames

def test_encoding_and_vmaf(input_file, total_frames):
    print(f"🚀 === 阶段 1: 交叉矩阵编码测试 (预设 x CRF，共 {len(ENCODE_MATRIX)} 项) ===")
    results = []
    generated_files = []
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    
    for test in ENCODE_MATRIX:
        output_file = os.path.join(OUTPUT_DIR, f"out_{test['name']}.mkv")
        vmaf_log_file = os.path.join(OUTPUT_DIR, f"vmaf_{test['name']}.json")
        
        cmd_enc = ["ffmpeg", "-y", "-i", input_file, "-c:v", test["vcodec"], "-an"]
        
        # 写入 Preset 和 CRF 等质量参数
        cmd_enc.extend([test["preset_arg"], str(test["preset"])])
        cmd_enc.extend(test["q_args"]) # 动态写入如 -crf 23
        
        if "extra_args" in test: 
            cmd_enc.extend(test["extra_args"])
        cmd_enc.append(output_file)
        
        start_time = time.time()
        process_enc = subprocess.run(cmd_enc, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        end_time = time.time()
        
        if process_enc.returncode != 0:
            print(f"   ➖ 跳过编码: {test['name']:<25} (硬件或FFmpeg版本不支持)")
            continue
            
        elapsed = end_time - start_time
        fps = total_frames / elapsed
        file_size_mb = os.path.getsize(output_file) / (1024 * 1024)
        
        vmaf_score = "N/A"
        if ENABLE_VMAF:
            vmaf_log_fixed = vmaf_log_file.replace("\\", "/")
            if ":" in vmaf_log_fixed:
                vmaf_log_fixed = vmaf_log_fixed.replace(":", "\\:")
            cmd_vmaf = ["ffmpeg", "-i", output_file, "-i", input_file, "-filter_complex", f"[0:v][1:v]libvmaf=log_path={vmaf_log_fixed}:log_fmt=json", "-f", "null", "-"]
            subprocess.run(cmd_vmaf, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if os.path.exists(vmaf_log_file):
                with open(vmaf_log_file, 'r') as f:
                    vmaf_score = round(json.load(f).get('pooled_metrics', {}).get('vmaf', {}).get('mean', 0.0), 2)
                os.remove(vmaf_log_file)
            
        vmaf_str = vmaf_score if vmaf_score != "N/A" else "N/A"
        print(f"   ✅ 完成: {test['name']:<25} | 耗时: {elapsed:6.1f}s | 速度: {fps:6.1f} FPS | 体积: {file_size_mb:5.1f} MB | VMAF: {vmaf_str}")
        
        results.append({
            "Test": test["name"],
            "Codec": test["vcodec"],
            "Preset": str(test["preset"]),
            "Quality_Target": test["q_val"], # 新增独立记录质量参数的字段
            "Time(s)": round(elapsed, 2),
            "Encode_FPS": round(fps, 2),
            "Size(MB)": round(file_size_mb, 2),
            "VMAF": vmaf_score
        })
        generated_files.append({"source_test_name": test["name"], "codec": test["vcodec"], "filepath": output_file})
        
        if COOLDOWN_SECONDS > 0:
            time.sleep(COOLDOWN_SECONDS)
        
    print()
    return results, generated_files

def test_decoding(generated_files, total_frames):
    # ... (与之前完全一致，对生成的所有带 q 参数的视频进行解码测试) ...
    print("🚀 === 阶段 2: 硬件解码吞吐量测试 ===")
    results = []
    if not generated_files: return results
    for video in generated_files:
        print(f"▶️ 测试解码: {video['filepath']}")
        for dec in DECODE_HW_MATRIX:
            cmd = ["ffmpeg", "-y"]
            if dec['hwaccel']: cmd.extend(["-hwaccel", dec['hwaccel']])
            cmd.extend(["-i", video['filepath'], "-f", "null", "-"])
            start_time = time.time()
            process = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            end_time = time.time()
            if process.returncode != 0: continue
            elapsed = end_time - start_time
            fps = total_frames / elapsed
            print(f"   ✅ [{dec['name']:<12}] 解码耗时: {elapsed:6.2f}s | 吞吐量: {fps:7.2f} FPS")
            results.append({
                "Video_Source": video['source_test_name'],
                "Video_Codec": video['codec'],
                "Decoder": dec['name'],
                "Time(s)": round(elapsed, 2),
                "Decode_FPS": round(fps, 2)
            })
            if COOLDOWN_SECONDS > 0: time.sleep(COOLDOWN_SECONDS)
        print() 
    return results

def main():
    if not os.path.exists(INPUT_VIDEO):
        print(f"❌ 找不到测试视频 {INPUT_VIDEO}。")
        return
    sys_info = get_system_info()
    total_frames = get_video_info(INPUT_VIDEO)
    encode_results, generated_files = test_encoding_and_vmaf(INPUT_VIDEO, total_frames)
    decode_results = test_decoding(generated_files, total_frames)
    
    # 将包含 Quality_Target 新字段的报告保存
    final_report = {"System_Info": sys_info, "Encode_Benchmark": encode_results, "Decode_Benchmark": decode_results}
    with open("benchmark_final_results.json", "w", encoding="utf-8") as f:
        json.dump(final_report, f, indent=4)
    print("\n💾 完整多维度测试数据已保存至 benchmark_final_results.json")
    print(f"📁 所有生成的交叉测试视频存放在 '{OUTPUT_DIR}' 中。")

if __name__ == "__main__":
    main()
    input("\n测试完成，按回车键退出...")