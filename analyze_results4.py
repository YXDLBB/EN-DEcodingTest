import json
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
import os

# ================= 1. 初始化与中文字体 =================
try:
    plt.rcParams['font.sans-serif'] = ['Microsoft YaHei', 'SimHei', 'Arial Unicode MS']
    plt.rcParams['axes.unicode_minus'] = False
except:
    pass

JSON_FILE = "benchmark_final_results.json"

def load_data():
    if not os.path.exists(JSON_FILE):
        print(f"❌ 找不到数据文件 {JSON_FILE}")
        return None
    with open(JSON_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    
    df = pd.DataFrame(data.get("Encode_Benchmark", []))
    if df.empty: return None

    # 数据转换：处理 N/A 和类型转换
    df['VMAF'] = pd.to_numeric(df['VMAF'], errors='coerce')
    df['Quality_Target'] = pd.to_numeric(df['Quality_Target'], errors='coerce')
    
    # 🌟 预设映射：将字符串预设映射为 1-9 的数字，确保折线图按速度从快到慢排序
    def map_preset(p, codec):
        p = str(p).lower()
        # 通用 CPU 映射
        cpu_map = {'ultrafast':1, 'superfast':2, 'veryfast':3, 'faster':4, 'fast':5, 'medium':6, 'slow':7, 'slower':8, 'veryslow':9}
        # NVENC 映射
        nv_map = {f'p{i}': i for i in range(1, 8)}
        # AMF 映射
        amf_map = {'speed': 2, 'balanced': 5, 'quality': 8}
        
        if p in cpu_map: return cpu_map[p]
        if p in nv_map: return nv_map[p]
        if p in amf_map: return amf_map[p]
        # 处理 SVT-AV1 数字预设 (数字越小越慢)
        if p.isdigit(): return 15 - int(p) 
        return 5
        
    df['Preset_Level'] = df.apply(lambda x: map_preset(x['Preset'], x['Codec']), axis=1)
    return df

# ================= 2. 绘图逻辑 =================

def plot_6_charts(df):
    # 定义 2x3 的输入输出对应关系
    # (X轴输入, Y轴输出, 标题)
    plot_matrix = [
        ('Preset_Level', 'Size(MB)', '预设等级 vs 体积'),
        ('Preset_Level', 'Encode_FPS', '预设等级 vs 编码速度'),
        ('Preset_Level', 'VMAF', '预设等级 vs 画质(VMAF)'),
        ('Quality_Target', 'Size(MB)', 'CRF/QP vs 体积'),
        ('Quality_Target', 'Encode_FPS', 'CRF/QP vs 编码速度'),
        ('Quality_Target', 'VMAF', 'CRF/QP vs 画质(VMAF)')
    ]
    
    # 使用 seaborn 样式
    sns.set_theme(style="whitegrid")
    
    # 创建 2行3列 画板
    fig, axes = plt.subplots(2, 3, figsize=(20, 12))
    axes = axes.flatten()

    for i, (x_col, y_col, title) in enumerate(plot_matrix):
        ax = axes[i]
        
        # 检查数据是否全为 N/A (如未测 VMAF)
        if df[y_col].isna().all():
            ax.text(0.5, 0.5, f"无 {y_col} 数据", ha='center', va='center', color='red')
            ax.set_title(title)
            continue

        # 绘制折线图
        sns.lineplot(
            data=df, x=x_col, y=y_col, hue='Codec', 
            marker='o', markersize=8, linewidth=2, ax=ax, palette='tab10'
        )
        
        ax.set_title(title, fontsize=15, fontweight='bold', pad=10)
        ax.grid(True, linestyle='--', alpha=0.6)
        
        # 优化 X 轴标签
        if x_col == 'Preset_Level':
            ax.set_xlabel("预设等级 (1=最快, 9=最慢)")
        else:
            ax.set_xlabel("CRF/QP 数值 (越小画质越高)")

        # 只在第一张图保留图例，防止遮挡
        if i != 0:
            if ax.get_legend(): ax.get_legend().remove()
        else:
            ax.legend(title='编码器', loc='upper right', fontsize=10)

    plt.tight_layout()
    plt.savefig("benchmark_analysis_6_charts.png", dpi=150)
    print("✅ 分析图表已保存至: benchmark_analysis_6_charts.png")

if __name__ == "__main__":
    df = load_data()
    if df is not None:
        plot_6_charts(df)