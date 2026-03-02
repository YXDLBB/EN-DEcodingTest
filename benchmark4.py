import subprocess
import time
import os
import json
import platform

if platform.system() == "Windows":
    import winreg

# ================= 1. 配置区域 =================

INPUT_VIDEO = "test_source.mp4"
OUTPUT_DIR = "benchmark_videos"
ENABLE_VMAF = False  # VMAF 非常耗时，跑全预设时建议先设为 False 看速度

# 🌟 新增：防降频冷却时间 (秒)
# 建议台式机设为 5-10 秒，轻薄本或散热较差的设备设为 15-30 秒
COOLDOWN_SECONDS = 3 

# 全编码器与全预设基础配置
ENCODER_BASE_CONFIGS = [
    # --- CPU 纯软件测试组 ---
    {"prefix": "CPU_H264", "vcodec": "libx264", "presets": ["ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow"], "extra_args": ["-crf", "23"]},
    {"prefix": "CPU_HEVC", "vcodec": "libx265", "presets": ["ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow"], "extra_args": ["-crf", "25"]},
    {"prefix": "CPU_AV1",  "vcodec": "libsvtav1", "presets": ["12", "10", "8", "6", "4", "2"], "extra_args": ["-crf", "30"]},
    {"prefix": "CPU_VP9",  "vcodec": "libvpx-vp9", "presets": ["5", "4", "3", "2", "1", "0"], "preset_arg": "-cpu-used", "extra_args": ["-crf", "30", "-b:v", "0"]},
    
    # --- NVIDIA (NVENC) 测试组 ---
    {"prefix": "NV_H264", "vcodec": "h264_nvenc", "presets": ["p1", "p2", "p3", "p4", "p5", "p6", "p7"], "extra_args": ["-cq", "25"]},
    {"prefix": "NV_HEVC", "vcodec": "hevc_nvenc", "presets": ["p1", "p2", "p3", "p4", "p5", "p6", "p7"], "extra_args": ["-cq", "27"]},
    {"prefix": "NV_AV1",  "vcodec": "av1_nvenc",  "presets": ["p1", "p2", "p3", "p4", "p5", "p6", "p7"], "extra_args": ["-cq", "27"]},
    
    # --- Intel (QSV) 测试组 ---
    {"prefix": "QSV_H264", "vcodec": "h264_qsv",  "presets": ["veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow"], "extra_args": ["-global_quality", "25"]},
    {"prefix": "QSV_HEVC", "vcodec": "hevc_qsv",  "presets": ["veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow"], "extra_args": ["-global_quality", "27"]},
    {"prefix": "QSV_AV1",  "vcodec": "av1_qsv",   "presets": ["veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow"], "extra_args": ["-global_quality", "27"]},
    {"prefix": "QSV_VP9",  "vcodec": "vp9_qsv",   "presets": ["veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow"], "extra_args": ["-global_quality", "27"]},
    
    # --- AMD (AMF) 测试组 ---
    {"prefix": "AMF_H264", "vcodec": "h264_amf",  "presets": ["speed", "balanced", "quality"], "extra_args": ["-rc", "cqp", "-qp", "25"]},
    {"prefix": "AMF_HEVC", "vcodec": "hevc_amf",  "presets": ["speed", "balanced", "quality"], "extra_args": ["-rc", "cqp", "-qp", "27"]},
    {"prefix": "AMF_AV1",  "vcodec": "av1_amf",   "presets": ["speed", "balanced", "quality"], "extra_args": ["-rc", "cqp", "-qp", "27"]},
]

# 动态生成 ENCODE_MATRIX 列表
ENCODE_MATRIX = []
for cfg in ENCODER_BASE_CONFIGS:
    for preset in cfg["presets"]:
        # 默认预设参数名叫 "-preset"，VP9 等特殊格式使用自定义参数名
        preset_arg = cfg.get("preset_arg", "-preset")
        ENCODE_MATRIX.append({
            "name": f"{cfg['prefix']}_{preset}",
            "vcodec": cfg["vcodec"],
            "preset_arg": preset_arg,
            "preset": preset,
            "extra_args": cfg["extra_args"]
        })

# 解码器配置矩阵
DECODE_HW_MATRIX = [
    {"name": "CPU_Native", "hwaccel": None},
    {"name": "NVIDIA_CUDA", "hwaccel": "cuda"},
    {"name": "Intel_QSV", "hwaccel": "qsv"},
    {"name": "AMD_D3D11VA", "hwaccel": "d3d11va"},
]

# ================= 2. 系统信息收集 =================

def get_system_info():
    print("🔍 正在收集系统与硬件信息...")
    info = {"OS": f"{platform.system()} {platform.release()} ({platform.machine()})", "CPU": "Unknown CPU", "GPU": [], "FFmpeg_Version": "Unknown"}

    try:
        if platform.system() == "Windows":
            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
            cpu_name, _ = winreg.QueryValueEx(key, "ProcessorNameString")
            info["CPU"] = cpu_name.strip()
        elif platform.system() == "Linux":
            info["CPU"] = subprocess.check_output("cat /proc/cpuinfo | grep 'model name' | head -1 | awk -F: '{print $2}'", shell=True, text=True).strip()
        elif platform.system() == "Darwin":
            info["CPU"] = subprocess.check_output("sysctl -n machdep.cpu.brand_string", shell=True, text=True).strip()
    except Exception:
        info["CPU"] = platform.processor() or "Unknown CPU"

    try:
        if platform.system() == "Windows":
            cmd = 'powershell -NoProfile -Command "Get-CimInstance -ClassName Win32_VideoController | Select-Object -ExpandProperty Name"'
            output = subprocess.check_output(cmd, shell=True, text=True, stderr=subprocess.DEVNULL).strip().split('\n')
            info["GPU"] = [g.strip() for g in output if g.strip()]
        elif platform.system() == "Linux":
            output = subprocess.check_output('lspci | grep -i vga', shell=True, text=True).strip().split('\n')
            info["GPU"] = [g.split(': ')[-1].strip() for g in output if g.strip()]
        elif platform.system() == "Darwin":
            output = subprocess.check_output('system_profiler SPDisplaysDataType | grep "Chipset Model"', shell=True, text=True).strip().split('\n')
            info["GPU"] = [g.split(': ')[-1].strip() for g in output if g.strip()]
    except Exception:
        info["GPU"] = ["Failed to detect GPU"]

    try:
        output = subprocess.check_output(["ffmpeg", "-version"], stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='ignore')
        info["FFmpeg_Version"] = output.split('\n')[0].strip()
    except Exception:
        pass

    print("   ✅ 信息收集完毕!\n")
    return info

# ================= 3. 核心测试逻辑 =================

def get_video_info(filepath):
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
    print(f"🚀 === 阶段 1: 开始多协议【全预设】编码测试 (共 {len(ENCODE_MATRIX)} 项) ===")
    results = []
    generated_files = []
    
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    for test in ENCODE_MATRIX:
        output_file = os.path.join(OUTPUT_DIR,f"out_{test['name']}.mkv")
        vmaf_log_file = f"vmaf_{test['name']}.json"
        
        cmd_enc = ["ffmpeg", "-y", "-i", input_file, "-c:v", test["vcodec"], "-an"]
        
        # 🌟 动态写入正确的预设参数 (例如 -preset fast 或 -cpu-used 2)
        cmd_enc.extend([test["preset_arg"], str(test["preset"])])
        if "extra_args" in test: 
            cmd_enc.extend(test["extra_args"])
            
        cmd_enc.append(output_file)
        
        start_time = time.time()
        process_enc = subprocess.run(cmd_enc, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        end_time = time.time()
        
        if process_enc.returncode != 0:
            print(f"   ➖ 跳过编码: {test['name']:<20} (硬件或FFmpeg版本不支持)")
            continue
            
        elapsed = end_time - start_time
        fps = total_frames / elapsed
        file_size_mb = os.path.getsize(output_file) / (1024 * 1024)
        
        vmaf_score = "N/A"
        if ENABLE_VMAF:
            cmd_vmaf = ["ffmpeg", "-i", output_file, "-i", input_file, "-filter_complex", f"[0:v][1:v]libvmaf=log_path={vmaf_log_file}:log_fmt=json", "-f", "null", "-"]
            subprocess.run(cmd_vmaf, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if os.path.exists(vmaf_log_file):
                with open(vmaf_log_file, 'r') as f:
                    vmaf_score = round(json.load(f).get('pooled_metrics', {}).get('vmaf', {}).get('mean', 0.0), 2)
                os.remove(vmaf_log_file)
            
        vmaf_str = vmaf_score if vmaf_score != "N/A" else "N/A"
        print(f"   ✅ 成功编码: {test['name']:<20} | 耗时: {elapsed:7.2f}s | 速度: {fps:7.2f} FPS | 体积: {file_size_mb:6.2f} MB | VMAF: {vmaf_str}")
        
        results.append({
            "Test": test["name"],
            "Codec": test["vcodec"],
            "Preset": str(test["preset"]),
            "Time(s)": round(elapsed, 2),
            "Encode_FPS": round(fps, 2),
            "Size(MB)": round(file_size_mb, 2),
            "VMAF": vmaf_score
        })
        generated_files.append({"source_test_name": test["name"], "codec": test["vcodec"], "filepath": output_file})
        
        # 🌟 编码后的散热冷却逻辑
        if COOLDOWN_SECONDS > 0:
            print(f"   ❄️  冷却散热中... 等待 {COOLDOWN_SECONDS} 秒以防止硬件降频")
            time.sleep(COOLDOWN_SECONDS)
        
    print()
    return results, generated_files

def test_decoding(generated_files, total_frames):
    print("🚀 === 阶段 2: 开始硬件解码吞吐量测试 ===")
    results = []
    if not generated_files:
        print("❌ 没有生成的编码文件，跳过解码测试。")
        return results

    for video in generated_files:
        print(f"▶️ 测试源文件: {video['filepath']}")
        for dec in DECODE_HW_MATRIX:
            cmd = ["ffmpeg", "-y"]
            if dec['hwaccel']: cmd.extend(["-hwaccel", dec['hwaccel']])
            cmd.extend(["-i", video['filepath'], "-f", "null", "-"])
            
            start_time = time.time()
            process = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            end_time = time.time()
            
            if process.returncode != 0:
                print(f"   ➖ 无法使用 [{dec['name']}] 解码")
                continue
                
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

            # 🌟 解码后的散热冷却逻辑
            if COOLDOWN_SECONDS > 0:
                print(f"   ❄️  冷却散热中... 等待 {COOLDOWN_SECONDS} 秒以防止硬件降频")
                time.sleep(COOLDOWN_SECONDS)

        print() 
    return results

# ================= 4. 主程序 =================

def main():
    if not os.path.exists(INPUT_VIDEO):
        print(f"❌ 错误: 找不到测试视频 {INPUT_VIDEO}，请先准备原片。")
        return

    sys_info = get_system_info()
    total_frames = get_video_info(INPUT_VIDEO)
    
    encode_results, generated_files = test_encoding_and_vmaf(INPUT_VIDEO, total_frames)
    decode_results = test_decoding(generated_files, total_frames)
    
    print("\n" + "="*90)
    print("📊 综合硬件编解码性能基准测试报告 📊".center(85))
    print("="*90)
    
    print("\n[系统与硬件环境]")
    print(f"  ▪ 操作系统: {sys_info['OS']}")
    print(f"  ▪ CPU: {sys_info['CPU']}")
    print(f"  ▪ GPU: {', '.join(sys_info['GPU']) if sys_info['GPU'] else 'None'}")
    print(f"  ▪ 核心组件: {sys_info['FFmpeg_Version'][:70]}...")

    print("\n[第一部分] 编码基准 (Encoding Benchmark - 按预设)")
    print(f"{'测试项':<22} | {'编码器':<12} | {'耗时(s)':<8} | {'速度(FPS)':<10} | {'体积(MB)':<8} | {'VMAF'}")
    print("-" * 90)
    for r in encode_results:
        vmaf_display = r['VMAF'] if r['VMAF'] != "N/A" else "N/A"
        print(f"{r['Test']:<22} | {r['Codec']:<12} | {r['Time(s)']:<8} | {r['Encode_FPS']:<10} | {r['Size(MB)']:<8} | {vmaf_display}")

    print("\n[第二部分] 解码吞吐量基准 (Decoding Throughput)")
    print(f"{'待解压视频 (编码源)':<25} | {'解码硬件':<12} | {'耗时(s)':<8} | {'吞吐量(FPS)'}")
    print("-" * 80)
    for r in decode_results:
        print(f"{r['Video_Source']:<25} | {r['Decoder']:<12} | {r['Time(s)']:<8} | {r['Decode_FPS']:<8} FPS")

    final_report = {
        "System_Info": sys_info,
        "Encode_Benchmark": encode_results,
        "Decode_Benchmark": decode_results
    }
    with open("benchmark_final_results.json", "w", encoding="utf-8") as f:
        json.dump(final_report, f, indent=4)
    print("\n💾 完整测试数据(含硬件信息)已保存至 benchmark_final_results.json")

if __name__ == "__main__":
    main()
    input("\n测试完成，按回车键退出...")