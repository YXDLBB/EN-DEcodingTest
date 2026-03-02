import subprocess
import time
import os
import json
import platform

if platform.system() == "Windows":
    import winreg

# ================= 1. 配置区域 =================

INPUT_VIDEO = "test_source.mp4"

ENABLE_VMAF = False  # 设置为 True 开启画质评分，设置为 False 仅测试速度

# 🌟 全覆盖编码测试矩阵 (包含 H.264, HEVC, AV1, VP9)
ENCODE_MATRIX = [
    # --- CPU 纯软件测试组 ---
    {"name": "CPU_H264", "vcodec": "libx264",   "preset": "fast", "extra_args": ["-crf", "23"]},
    {"name": "CPU_HEVC", "vcodec": "libx265",   "preset": "medium", "extra_args": ["-crf", "25"]},
    {"name": "CPU_AV1",  "vcodec": "libsvtav1", "preset": "8", "extra_args": ["-crf", "30"]}, # SVT-AV1 preset通常是0-13，数字越大越快
    {"name": "CPU_VP9",  "vcodec": "libvpx-vp9", "extra_args": ["-crf", "30", "-b:v", "0", "-cpu-used", "2"]}, # VP9不使用标准preset，使用cpu-used
    
    # --- NVIDIA (NVENC) 测试组 ---
    {"name": "NV_H264", "vcodec": "h264_nvenc", "preset": "p4", "extra_args": ["-cq", "25"]},
    {"name": "NV_HEVC", "vcodec": "hevc_nvenc", "preset": "p4", "extra_args": ["-cq", "27"]},
    {"name": "NV_AV1",  "vcodec": "av1_nvenc",  "preset": "p4", "extra_args": ["-cq", "27"]}, # RTX 40系及以上支持
    
    # --- Intel (QSV) 测试组 ---
    {"name": "QSV_H264", "vcodec": "h264_qsv",  "preset": "medium", "extra_args": ["-global_quality", "25"]},
    {"name": "QSV_HEVC", "vcodec": "hevc_qsv",  "preset": "medium", "extra_args": ["-global_quality", "27"]},
    {"name": "QSV_AV1",  "vcodec": "av1_qsv",   "preset": "medium", "extra_args": ["-global_quality", "27"]}, # Intel Arc及较新核显支持
    {"name": "QSV_VP9",  "vcodec": "vp9_qsv",   "preset": "medium", "extra_args": ["-global_quality", "27"]}, # Intel 专属 VP9 硬编
    
    # --- AMD (AMF) 测试组 ---
    {"name": "AMF_H264", "vcodec": "h264_amf",  "preset": "balanced", "extra_args": ["-rc", "cqp", "-qp", "25"]},
    {"name": "AMF_HEVC", "vcodec": "hevc_amf",  "preset": "balanced", "extra_args": ["-rc", "cqp", "-qp", "27"]},
    {"name": "AMF_AV1",  "vcodec": "av1_amf",   "preset": "balanced", "extra_args": ["-rc", "cqp", "-qp", "27"]}, # AMD RX 7000系及以上支持
]

# 解码器配置矩阵
DECODE_HW_MATRIX = [
    {"name": "CPU_Native", "hwaccel": None},
    {"name": "NVIDIA_CUDA", "hwaccel": "cuda"},
    {"name": "Intel_QSV", "hwaccel": "qsv"},
    {"name": "AMD_D3D11VA", "hwaccel": "d3d11va"}, # Windows 平台最佳的通用显卡加速API，AMD/Intel均适用
]

# ================= 2. 系统信息收集 =================

def get_system_info():
    print("🔍 正在收集系统与硬件信息...")
    info = {
        "OS": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "CPU": platform.processor() or "Unknown CPU",
        "GPU": [],
        "FFmpeg_Version": "Unknown"
    }

    try:
        if platform.system() == "Windows":
            # 直接读取注册表，获取最干净的 CPU 型号 (e.g., AMD Ryzen 9 7950X)
            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
            cpu_name, _ = winreg.QueryValueEx(key, "ProcessorNameString")
            info["CPU"] = cpu_name.strip()
        elif platform.system() == "Linux":
            cmd = "cat /proc/cpuinfo | grep 'model name' | head -1 | awk -F: '{print $2}'"
            info["CPU"] = subprocess.check_output(cmd, shell=True, text=True).strip()
        elif platform.system() == "Darwin":
            cmd = "sysctl -n machdep.cpu.brand_string"
            info["CPU"] = subprocess.check_output(cmd, shell=True, text=True).strip()
        else:
            info["CPU"] = platform.processor() or "Unknown CPU"
    except Exception:
        info["CPU"] = platform.processor() or "Unknown CPU"

    # --- 2. 获取 GPU 名称 (完美兼容 Win11) ---
    try:
        if platform.system() == "Windows":
            # Win11 移除了 wmic，改用 PowerShell 的 CIM 实例获取
            cmd = 'powershell -NoProfile -Command "Get-CimInstance -ClassName Win32_VideoController | Select-Object -ExpandProperty Name"'
            output = subprocess.check_output(cmd, shell=True, text=True, stderr=subprocess.DEVNULL).strip().split('\n')
            info["GPU"] = [g.strip() for g in output if g.strip()]
        elif platform.system() == "Linux":
            cmd = 'lspci | grep -i vga'
            output = subprocess.check_output(cmd, shell=True, text=True).strip().split('\n')
            info["GPU"] = [g.split(': ')[-1].strip() for g in output if g.strip()]
        elif platform.system() == "Darwin":
            cmd = 'system_profiler SPDisplaysDataType | grep "Chipset Model"'
            output = subprocess.check_output(cmd, shell=True, text=True).strip().split('\n')
            info["GPU"] = [g.split(': ')[-1].strip() for g in output if g.strip()]
    except Exception as e:
        info["GPU"] = ["Failed to detect GPU"]

    # --- 3. 获取 FFmpeg 版本 ---
    try:
        # 强制使用 utf-8 解码，并将 stderr 合并到 stdout，防止部分版本的 ffmpeg 将信息输出到错误流
        output = subprocess.check_output(
            ["ffmpeg", "-version"], 
            stderr=subprocess.STDOUT, 
            text=True, 
            encoding='utf-8', 
            errors='ignore'
        )
        info["FFmpeg_Version"] = output.split('\n')[0].strip()
    except Exception as e:
        info["FFmpeg_Version"] = "Failed to detect FFmpeg (Not found in PATH)"

    print("   ✅ 信息收集完毕!\n")
    return info

# ================= 3. 核心测试逻辑 =================

def get_video_info(filepath):
    cmd = [
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=r_frame_rate,nb_frames,duration",
        "-of", "json", filepath
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    info = json.loads(result.stdout)
    stream = info['streams'][0]
    
    fps_str = stream.get('r_frame_rate', '25/1')
    num, den = map(int, fps_str.split('/'))
    fps = num / den if den != 0 else 25.0
    
    if 'nb_frames' in stream:
        total_frames = int(stream['nb_frames'])
    elif 'duration' in stream:
        total_frames = int(float(stream['duration']) * fps)
    else:
        total_frames = 1000
    print(f"   ▶️ 原视频预估总帧数: {total_frames}\n")
    return total_frames

def test_encoding_and_vmaf(input_file, total_frames):
    print("🚀 === 阶段 1: 开始多协议编码测试 ===")
    results = []
    generated_files = []
    
    for test in ENCODE_MATRIX:
        output_file = f"out_{test['name']}.mkv" # 使用 mkv 封装兼容性更好，尤其是对 AV1/VP9
        vmaf_log_file = f"vmaf_{test['name']}.json"
        
        # 组装命令
        cmd_enc = ["ffmpeg", "-y", "-i", input_file, "-c:v", test["vcodec"], "-an"]
        if "preset" in test: cmd_enc.extend(["-preset", test["preset"]])
        if "extra_args" in test: cmd_enc.extend(test["extra_args"])
        cmd_enc.append(output_file)
        
        start_time = time.time()
        
        # 🌟 关键修复：将 stdout 和 stderr 彻底丢弃，消灭所有报错弹字和 x265 刷屏
        process_enc = subprocess.run(cmd_enc, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        
        end_time = time.time()
        
        # 依据返回值判断成功与否，安静且准确
        if process_enc.returncode != 0:
            print(f"   ➖ 跳过编码: {test['name']:<15} (硬件或FFmpeg版本不支持 {test['vcodec']})")
            continue
            
        elapsed = end_time - start_time
        fps = total_frames / elapsed
        file_size_mb = os.path.getsize(output_file) / (1024 * 1024)
        
        vmaf_score = "N/A"
        if ENABLE_VMAF:
            cmd_vmaf = [
                "ffmpeg", "-i", output_file, "-i", input_file,
                "-filter_complex", f"[0:v][1:v]libvmaf=log_path={vmaf_log_file}:log_fmt=json", "-f", "null", "-"
            ]
            # 同样隐藏 VMAF 的繁杂输出
            subprocess.run(cmd_vmaf, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            
            if os.path.exists(vmaf_log_file):
                with open(vmaf_log_file, 'r') as f:
                    vmaf_score = round(json.load(f).get('pooled_metrics', {}).get('vmaf', {}).get('mean', 0.0), 2)
                os.remove(vmaf_log_file)
            
        vmaf_str = vmaf_score if vmaf_score != "N/A" else "N/A"
        print(f"   ✅ 成功编码: {test['name']:<15} | 耗时: {elapsed:6.2f}s | 速度: {fps:6.2f} FPS | 体积: {file_size_mb:5.2f} MB | VMAF: {vmaf_str}")
        
        results.append({
            "Test": test["name"],
            "Codec": test["vcodec"],
            "Time(s)": round(elapsed, 2),
            "Encode_FPS": round(fps, 2),
            "Size(MB)": round(file_size_mb, 2),
            "VMAF": vmaf_score
        })
        
        generated_files.append({"source_test_name": test["name"], "codec": test["vcodec"], "filepath": output_file})
        
    print()
    return results, generated_files

def test_decoding(generated_files, total_frames):
    print("🚀 === 阶段 2: 开始硬件解码吞吐量测试 ===")
    results = []
    
    if not generated_files:
        print("❌ 没有生成的编码文件，跳过解码测试。")
        return results

    for video in generated_files:
        print(f"▶️ 测试源文件: {video['filepath']} (协议: {video['codec']})")
        for dec in DECODE_HW_MATRIX:
            cmd = ["ffmpeg", "-y"]
            if dec['hwaccel']:
                cmd.extend(["-hwaccel", dec['hwaccel']])
            cmd.extend(["-i", video['filepath'], "-f", "null", "-"])
            
            start_time = time.time()
            
            # 🌟 关键修复：隐藏解码时的报错和日志输出
            process = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            
            end_time = time.time()
            
            if process.returncode != 0:
                print(f"   ➖ 无法使用 [{dec['name']}] 解码 (不支持)")
                continue
                
            elapsed = end_time - start_time
            fps = total_frames / elapsed
            print(f"   ✅ [{dec['name']:<12}] 解码耗时: {elapsed:6.2f}s | 吞吐量: {fps:6.2f} FPS")
            
            results.append({
                "Video_Source": video['source_test_name'],
                "Video_Codec": video['codec'],
                "Decoder": dec['name'],
                "Time(s)": round(elapsed, 2),
                "Decode_FPS": round(fps, 2)
            })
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
    
    print("\n" + "="*80)
    print("📊 综合硬件编解码性能基准测试报告 📊".center(75))
    print("="*80)
    
    print("\n[系统与硬件环境]")
    print(f"  ▪ 操作系统: {sys_info['OS']}")
    print(f"  ▪ CPU: {sys_info['CPU']}")
    print(f"  ▪ GPU: {', '.join(sys_info['GPU']) if sys_info['GPU'] else 'None'}")

    print("\n[第一部分] 编码基准 (Encoding Benchmark)")
    print(f"{'测试组':<15} | {'编码器':<12} | {'耗时(s)':<8} | {'速度(FPS)':<10} | {'体积(MB)':<8} | {'VMAF'}")
    print("-" * 80)
    for r in encode_results:
        vmaf_display = r['VMAF'] if r['VMAF'] != "N/A" else "N/A"
        print(f"{r['Test']:<15} | {r['Codec']:<12} | {r['Time(s)']:<8} | {r['Encode_FPS']:<10} | {r['Size(MB)']:<8} | {vmaf_display}")

    print("\n[第二部分] 解码吞吐量基准 (Decoding Throughput)")
    print(f"{'待解压视频 (编码源)':<22} | {'解码硬件':<12} | {'耗时(s)':<8} | {'吞吐量(FPS)'}")
    print("-" * 75)
    for r in decode_results:
        print(f"{r['Video_Source']:<22} | {r['Decoder']:<12} | {r['Time(s)']:<8} | {r['Decode_FPS']} FPS")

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
    input("\n测试完成！按 Enter 键退出...")