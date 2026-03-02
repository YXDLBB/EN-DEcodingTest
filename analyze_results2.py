import json
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
import os

# ================= 1. 初始化与配置 =================

# 尝试设置中文字体，防止图表标题乱码
try:
    plt.rcParams['font.sans-serif'] = ['Microsoft YaHei', 'SimHei', 'Arial Unicode MS']
    plt.rcParams['axes.unicode_minus'] = False
except Exception:
    pass

JSON_FILE = "benchmark_final_results.json"

def load_data():
    if not os.path.exists(JSON_FILE):
        print(f"❌ 找不到数据文件 {JSON_FILE}")
        return None
        
    with open(JSON_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
        
    df_enc = pd.DataFrame(data.get("Encode_Benchmark", []))
    if df_enc.empty:
        print("❌ 数据文件中没有编码测试数据。")
        return None
        
    # --- 数据清洗与格式转换 ---
    # 1. 强制转换 VMAF 为浮点数（如果有 "N/A" 则变为 NaN 空值）
    df_enc['VMAF'] = pd.to_numeric(df_enc['VMAF'], errors='coerce')
    
    # 2. 预设等级映射器：将乱七八糟的文本预设映射为统一的 1-9 数字基准
    def get_preset_level(p):
        p = str(p).lower()
        mapping = {
            # CPU x264/x265
            'ultrafast': 1, 'superfast': 2, 'veryfast': 3, 'faster': 4, 
            'fast': 5, 'medium': 6, 'slow': 7, 'slower': 8, 'veryslow': 9,
            # NVIDIA NVENC
            'p1': 1, 'p2': 2, 'p3': 3, 'p4': 4, 'p5': 5, 'p6': 6, 'p7': 7,
            # SVT-AV1 (通常数字越小越慢)
            '12': 1, '10': 2, '8': 3, '6': 4, '4': 5, '2': 6, '0': 7,
            # AMD AMF
            'speed': 2, 'balanced': 5, 'quality': 8,
            # VP9
            '5': 2, '4': 3, '3': 4, '2': 5, '1': 6, '0': 7
        }
        return mapping.get(p, 5) # 如果没找到，默认算中等难度(5)
        
    df_enc['Preset_Level'] = df_enc['Preset'].apply(get_preset_level)
    
    # 3. 兼容没有 CRF 字段的老版本 JSON (从你的旧数据考虑)
    if 'Quality_Target' not in df_enc.columns:
        print("⚠️ 未发现 'Quality_Target' (CRF) 字段，将使用默认值 25 占位。如果想看真实 CRF 数据，请运行支持多 CRF 的测试脚本。")
        df_enc['Quality_Target'] = 25
        
    return df_enc

# ================= 2. 图表绘制逻辑 =================

def plot_pairwise_grid(df):
    print("📈 正在生成 5 个维度的两两折线图 (共 10 张子图)...")
    
    # 手工定义 10 组两两组合的 (X轴, Y轴)
    # 保证自变量(如预设、体积)在X轴，因变量(如速度、画质)在Y轴，更符合阅读直觉
    pairs = [
        ('Preset_Level', 'Quality_Target'), # [1] 预设 vs CRF
        ('Preset_Level', 'Size(MB)'),       # [2] 预设 vs 体积
        ('Preset_Level', 'Encode_FPS'),     # [3] 预设 vs 速度
        ('Preset_Level', 'VMAF'),           # [4] 预设 vs 画质
        ('Quality_Target', 'Size(MB)'),     # [5] CRF vs 体积
        ('Quality_Target', 'Encode_FPS'),   # [6] CRF vs 速度
        ('Quality_Target', 'VMAF'),         # [7] CRF vs 画质
        ('Size(MB)', 'Encode_FPS'),         # [8] 体积 vs 速度
        ('Size(MB)', 'VMAF'),               # [9] 体积 vs 画质 (专业级 RD 曲线)
        ('Encode_FPS', 'VMAF')              # [10]速度 vs 画质
    ]
    
    # 图表坐标轴显示的中文标签
    labels = {
        'Preset_Level': '预设等级 (1=最快, 9=最慢质量最好)',
        'Quality_Target': 'CRF/QP (质量参数, 越小越清晰)',
        'VMAF': 'VMAF 评分 (画质满分100)',
        'Size(MB)': '文件体积 (MB)',
        'Encode_FPS': '编码处理速度 (FPS)'
    }
    
    # 创建 5行2列 的巨型画板
    fig, axes = plt.subplots(5, 2, figsize=(20, 30))
    axes = axes.flatten()
    
    for i, (x_col, y_col) in enumerate(pairs):
        ax = axes[i]
        
        # 错误阻断：检查是否数据全为空 (例如没有开启 VMAF)
        if df[x_col].isna().all() or df[y_col].isna().all():
            ax.text(0.5, 0.5, f"缺少 {y_col} 数据\n(请在测试脚本中开启 VMAF 评分开关)", 
                    ha='center', va='center', fontsize=16, color='#E74C3C', fontweight='bold')
            ax.set_title(f"[{i+1}] {labels[y_col]} vs {labels[x_col]}", fontsize=16)
            ax.set_facecolor("#F9F9F9")
            continue
            
        # 使用 seaborn 的折线图，它会自动对 X 轴排序并处理同位聚合
        sns.lineplot(
            data=df, x=x_col, y=y_col, hue='Codec', 
            marker='o', markersize=8, linewidth=2.5, ax=ax, palette='tab10'
        )
        
        ax.set_title(f"[{i+1}] {labels[y_col]} vs {labels[x_col]}", fontsize=16, fontweight='bold', pad=15)
        ax.set_xlabel(labels[x_col], fontsize=14)
        ax.set_ylabel(labels[y_col], fontsize=14)
        ax.grid(True, linestyle='--', alpha=0.6)
        
        # 图例管理：只在第一张图（左上角）显示完整图例，其余隐藏以防遮挡图表线条
        if i == 0:
            ax.legend(title='使用的编码器 Codec', fontsize=12, title_fontsize=14, loc='best')
        else:
            if ax.get_legend():
                ax.get_legend().remove()
                
    # 自动调整子图间距
    plt.tight_layout()
    output_filename = "pairwise_analysis_10_charts.png"
    plt.savefig(output_filename, dpi=150, bbox_inches='tight')
    print(f"✅ 生成完毕！请查看当前目录下的 '{output_filename}' 图表。")

if __name__ == "__main__":
    df = load_data()
    if df is not None:
        plot_pairwise_grid(df)