import json
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
import os

# ================= 1. 初始化与配置 =================

# 尝试设置中文字体，防止图表乱码
try:
    plt.rcParams['font.sans-serif'] = ['Microsoft YaHei', 'SimHei', 'Arial Unicode MS']
    plt.rcParams['axes.unicode_minus'] = False
except Exception:
    pass

JSON_FILE = "benchmark_final_results.json"

def load_data():
    if not os.path.exists(JSON_FILE):
        print(f"❌ 找不到数据文件 {JSON_FILE}")
        return None, None, None
        
    with open(JSON_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
        
    df_enc = pd.DataFrame(data.get("Encode_Benchmark", []))
    df_dec = pd.DataFrame(data.get("Decode_Benchmark", []))
    sys_info = data.get("System_Info", {})
    return df_enc, df_dec, sys_info

# ================= 2. 图表绘制函数 =================

def plot_encode_efficiency(df_enc):
    """图表 1: 编码能效散点图 (速度 vs 体积)"""
    plt.figure(figsize=(12, 8))
    
    # 使用散点图，X轴是速度，Y轴是体积，不同颜色代表不同编码器
    sns.scatterplot(
        data=df_enc, x="Encode_FPS", y="Size(MB)", 
        hue="Codec", style="Codec", s=150, alpha=0.8, palette="tab10"
    )
    
    plt.title("📈 编码综合能效分布图 (越靠右下角越优秀)", fontsize=16, pad=20)
    plt.xlabel("编码速度 (FPS) ->", fontsize=12)
    plt.ylabel("输出文件体积 (MB)", fontsize=12)
    plt.grid(True, linestyle='--', alpha=0.6)
    
    # 添加最优点标注
    plt.axhline(y=df_enc['Size(MB)'].median(), color='gray', linestyle='--', alpha=0.5, label='体积中位数')
    
    plt.legend(bbox_to_anchor=(1.05, 1), loc='upper left')
    plt.tight_layout()
    plt.savefig("chart_1_encode_efficiency.png", dpi=150)
    print("  ✅ 已生成: chart_1_encode_efficiency.png")

def plot_cpu_preset_scaling(df_enc):
    """图表 2: CPU x264/x265 预设性能阶梯图"""
    # 过滤出 x264 和 x265
    df_cpu = df_enc[df_enc['Codec'].isin(['libx264', 'libx265'])].copy()
    
    # 强制排序预设，防止乱序
    preset_order = ['ultrafast', 'superfast', 'veryfast', 'faster', 'fast', 'medium', 'slow', 'slower', 'veryslow']
    df_cpu['Preset'] = pd.Categorical(df_cpu['Preset'], categories=preset_order, ordered=True)
    df_cpu = df_cpu.sort_values('Preset')

    fig, ax1 = plt.subplots(figsize=(12, 6))

    # 绘制 FPS 折线
    sns.lineplot(data=df_cpu, x='Preset', y='Encode_FPS', hue='Codec', marker='o', linewidth=2, ax=ax1)
    ax1.set_ylabel('编码速度 (FPS)', fontsize=12)
    ax1.set_title("📉 CPU 软编预设天梯图 (速度缩放)", fontsize=16)
    ax1.grid(True, axis='y', linestyle='--', alpha=0.6)

    plt.tight_layout()
    plt.savefig("chart_2_cpu_preset_scaling.png", dpi=150)
    print("  ✅ 已生成: chart_2_cpu_preset_scaling.png")

def plot_decode_throughput(df_dec):
    """图表 3: 解码吞吐量对比柱状图 (CPU vs 硬件)"""
    plt.figure(figsize=(14, 7))
    
    # 按 Codec 和 Decoder 计算平均 FPS
    df_agg = df_dec.groupby(['Video_Codec', 'Decoder'])['Decode_FPS'].mean().reset_index()
    
    sns.barplot(
        data=df_agg, x='Video_Codec', y='Decode_FPS', 
        hue='Decoder', palette=['#4C72B0', '#55A868']
    )
    
    plt.title("🚀 解码吞吐量对比: CPU 纯软解 vs GPU 硬件加速 API", fontsize=16, pad=20)
    plt.xlabel("视频编码格式", fontsize=12)
    plt.ylabel("平均解码能力 (FPS)", fontsize=12)
    plt.xticks(rotation=45)
    plt.grid(True, axis='y', linestyle='--', alpha=0.6)
    
    plt.legend(title='解码器')
    plt.tight_layout()
    plt.savefig("chart_3_decode_throughput.png", dpi=150)
    print("  ✅ 已生成: chart_3_decode_throughput.png")

# ================= 3. 主程序与文字总结 =================

def main():
    print("正在加载测试数据...")
    df_enc, df_dec, sys_info = load_data()
    if df_enc is None: return

    print("\n" + "="*50)
    print(f"📊 设备检测: {sys_info.get('CPU', 'Unknown')}")
    print("="*50)

    # --- 打印文字洞察 ---
    print("\n💡 【核心数据洞察】:")
    
    # 1. 寻找最快与最小
    fastest_enc = df_enc.loc[df_enc['Encode_FPS'].idxmax()]
    smallest_enc = df_enc.loc[df_enc['Size(MB)'].idxmin()]
    
    print(f"  ▪ 编码最快: {fastest_enc['Codec']} (预设: {fastest_enc['Preset']}) -> {fastest_enc['Encode_FPS']} FPS")
    print(f"  ▪ 极限压制: {smallest_enc['Codec']} (预设: {smallest_enc['Preset']}) -> 体积仅 {smallest_enc['Size(MB)']} MB")

    # 2. 硬件与软件编码对比 (AMF vs x264)
    # 找出 AMF_H264 的平均速度和体积
    amf_h264 = df_enc[df_enc['Codec'] == 'h264_amf']
    cpu_h264_fast = df_enc[(df_enc['Codec'] == 'libx264') & (df_enc['Preset'] == 'fast')]
    if not amf_h264.empty and not cpu_h264_fast.empty:
        print(f"  ▪ H.264 对比: AMF 硬件编码平均速度 {amf_h264['Encode_FPS'].mean():.0f} FPS，体积 {amf_h264['Size(MB)'].mean():.1f} MB")
        print(f"               CPU x264 (fast) 速度 {cpu_h264_fast['Encode_FPS'].values[0]:.0f} FPS，体积 {cpu_h264_fast['Size(MB)'].values[0]:.1f} MB")
        
    # 3. 解码奇怪现象分析 (CPU软解 反超 D3D11VA 硬解)
    if not df_dec.empty:
        cpu_dec = df_dec[df_dec['Decoder'] == 'CPU_Native']['Decode_FPS'].mean()
        gpu_dec = df_dec[df_dec['Decoder'] == 'AMD_D3D11VA']['Decode_FPS'].mean()
        print(f"\n  ▪ 解码平均吞吐: CPU 纯软解 {cpu_dec:.0f} FPS  |  GPU API(D3D11) 硬解 {gpu_dec:.0f} FPS")
        if cpu_dec > gpu_dec:
            print("    ⚠️ 注意: 在当前低负载或低分辨率测试中，CPU 纯软解帧率远高于硬件 API。")
            print("    解释: 现代 CPU (如 7640HS) 单核性能极强，而显卡 D3D11VA 硬解有显存与内存拷贝的 IO 开销瓶颈，跑极限帧率反而落后。在实际 4K 播放时硬解优势才会显现。")

    print("\n正在生成可视化图表...")
    plot_encode_efficiency(df_enc)
    plot_cpu_preset_scaling(df_enc)
    plot_decode_throughput(df_dec)
    
    print("\n🎉 分析完成！所有图表已保存在当前目录下。")

if __name__ == "__main__":
    main()
    input("\n测试完成，按回车键退出...")