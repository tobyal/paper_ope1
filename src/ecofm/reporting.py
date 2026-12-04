from pathlib import Path
import json
import pandas as pd
from .config import ROOT

def md_table(df,columns=None,limit=50):
    if columns: df=df[[c for c in columns if c in df]].copy()
    if df.empty: return 'No eligible rows.\n'
    df=df.head(limit).fillna('NA')
    def cell(x):
        if isinstance(x,float): return f'{x:.6g}'
        return str(x).replace('|','/').replace('\n',' ')
    return '| '+' | '.join(df.columns)+' |\n| '+' | '.join(['---']*len(df.columns))+' |\n'+'\n'.join('| '+' | '.join(cell(v) for v in row)+' |' for row in df.itertuples(index=False,name=None))+'\n'

def generate_report(runner):
    r=runner; m=r.manifest; folder=r.folder
    blocked=r.mode=='real' and m.get('stages',{}).get('prepare',{}).get('status')=='BLOCKED'
    if blocked:
        # Status matrices are explicit execution inventories, not fabricated measurements.
        for filename,ids in [('model_metrics.csv',[f'A{i}' for i in range(9)]),('ablation_metrics.csv',[f'B{i}' for i in range(9)]+['E06_history_length']),('science_results.csv',[f'C{i}' for i in range(1,8)]),('counterfactual_results.csv',[f'CF{i}' for i in range(6)]),('robustness.csv',['recovery_85_90_95','drought_slope_definition'])]:
            r.table(filename,pd.DataFrame([{'experiment':i,'status':'BLOCKED','reason':'No complete verified real PF/NF + climate + EVI sample','n_real_samples':0} for i in ids]),'tables')
        r.table('quality_report.csv',pd.DataFrame([{'source':'complete_main_study_samples','count':0,'status':'BLOCKED','reason':m['stages']['prepare']['reason']}]))
        for missing in ['samples.parquet','drought_events.parquet','eco_events.parquet','split_manifest.parquet','predictions.parquet','scenario_manifest.parquet']:
            m['artifact_status'][missing]={'status':'BLOCKED','reason':'No verified real source tables; no fake placeholder Parquet written'}
    stages=pd.DataFrame([{'stage':k,**v} for k,v in m['stages'].items()])
    gates={
        'G0':'PASS' if m['stages'].get('preflight',{}).get('status')=='PASS' else 'FAILED',
        'G1':'BLOCKED' if r.mode=='real' else m['stages'].get('prepare',{}).get('status','NOT_RUN'),
        'G2':'BLOCKED' if r.mode=='real' else m['stages'].get('split',{}).get('status','NOT_RUN'),
        'G3':'BLOCKED' if r.mode=='real' else ('SYNTHETIC_SMOKE' if any(x.get('model')=='A3_Moirai' and x.get('status')=='SYNTHETIC_SMOKE' for x in m.get('model_statuses',[])) else 'FAILED'),
        'G4':'BLOCKED' if r.mode=='real' else m['stages'].get('retrieve',{}).get('status','NOT_RUN'),
        'G5':'BLOCKED' if r.mode=='real' else m['stages'].get('scenario',{}).get('status','NOT_RUN'),
        'G6':'BLOCKED' if r.mode=='real' else 'NA'}
    m['gates']=gates
    report=f'''# EcoFM-RAG-CF 第一轮实验报告

## 1. 执行摘要

运行 `{r.run_id}`；`data_mode={r.mode}`。本轮没有获得森林生态科学结论。
所有合成值仅检验工程实现，不能证明 PF/NF 差异、生态记忆、模型先进性或交互规律。
真实完整研究样本仍为 0；公开 MODIS 局部数据仅作为独立 QA 检验。
工作目录：`{ROOT}`。用户更正目录后，旧 paper_lux 研究项目未改动。

{md_table(pd.DataFrame([{'Gate':k,'status':v} for k,v in gates.items()]))}

{md_table(stages,['stage','status','elapsed_seconds','reason'])}

## 2. 复现信息

配置、代码及输入哈希、seed、命令、资源和逐阶段耗时见 `manifest.json`、`config_resolved.yaml`。
Python/依赖/设备见 `data/environment.json` 和 `data/requirements-actual.txt`，安装过程与失败重试见项目 `reports/`。
官方 Moirai 权重：Salesforce/moirai-1.1-R-small；非商业 CC BY-NC 4.0；Uni2TS 2.0.0 代码 Apache-2.0。
CPU torch 2.4.1 下载索引 TLS EOF 后，单独环境使用现有 torch 2.8.0 进行声明的兼容性验证，超出 Uni2TS 声明的 torch<2.5 范围；实际加载和推理证据独立保存。
参考文献实际查阅范围、源码版本/哈希、论文映射与未实现部分见 `docs/literature_mapping.md`。
本项目未实施原版 TS-RAG ARM、DoFlow 因果流；EVI 条件模拟不同于 E1 月度 MPDD 模型；EVI 不等于 NPP/GPP 或真实生理恢复。

## 3. 数据与生态事件

实际数据数量：`{json.dumps(m.get('data_counts',{}),ensure_ascii=False)}`。
合成生成公式、虚拟坐标与 PF/NF 零作用设置保存在 manifest；参考期 1981–2000、研究期 2001–2020。
真实产品获取证据见 `data/source_manifest.csv`、项目 `data/manifests/public_downloads.json` 和 `reports/data_acquisition_blockers.md`。
QA、逐年/林型/块有效率见 `data/quality_report.csv`；基准、恢复删失和无损失状态逐事件保留。
样本剔除原因：`{json.dumps(m.get('window_exclusions',{}),ensure_ascii=False)}`。
事件统计：`{json.dumps({str(k):v for k,v in m.get('event_counts',{}).items()},ensure_ascii=False,default=str)}`。

## 4. 划分和泄漏审计

T 协议训练目标至2012、验证2013–2015、测试2016–2020；所有目标窗口完整落入划分。
同网格 PF/NF 保持同组；检索仅训练事件且 donor.response_end < query.origin。
预算选择与窗口清单在模型拟合前固定；目标 QA 只参与资格与评价，不进入预测输入。
实际划分：`{json.dumps(m.get('split_counts',{}))}`；S 协议：`{json.dumps(m.get('spatial_protocol',{}),default=str)}`。
未来 EVI/NDVI/QA/响应标签修改测试、donor 排除和实际失败证据见 `reports/leakage_audit.md`、pytest 日志。
空间测试不足时没有用随机像元划分冒充区域外推；ST 未运行。

## 5. 基础模型与 EcoRAG 结果

完整结果见 `tables/model_metrics.csv`、`ablation_metrics.csv`、`history_length_metrics.csv`（如执行）、`validation_selection.csv`。
主比较使用相同目标掩膜，覆盖率分母保留；MAE 包含 pooled、窗口和样本宏平均；极端阈值仅训练水文事件确定。
Moirai 的真实概率输出单独保留，EcoRAG 仅输出点预测，不复制 FM 区间。
检索状态：`{json.dumps({k:v for k,v in m.get('retrieval',{}).items() if k not in ['train_ids','distance_scalers']},default=str)}`。
所有合成模型数值均为 SYNTHETIC_SMOKE，不能与真实论文性能比较。

'''
    p=folder/'tables/model_metrics.csv'
    if p.exists():
        df=pd.read_csv(p)
        if 'stratum' in df: df=df.loc[(df.stratum=='all')&(df.split=='test')]
        report+=md_table(df,['model','status','mae','rmse','macro_anomaly_mae','coverage','n_windows','supported_window_fraction'])
    report+='''
## 6. 科学观测结果

`tables/science_results.csv` 保存 C1–C7 的实际状态、配对差、块 bootstrap 区间、恢复删失和可行回归。
同一 hydro_event_id 的 PF/NF 水文暴露不重复计数；配对比较仅为条件关联。
主科学终点固定为12槽累计相对 EVI 损失，同时保留绝对损失检查分母耦合。
未恢复者不填成窗口终点；已恢复者区间统计仅描述该子集。未对区间删失数据错误使用普通 Kaplan-Meier。
真实 RQ1–RQ3：BLOCKED，证据不足。合成回归和配对统计不具有森林生态解释。

## 7. 动态情景模拟

`scenarios/scenario_manifest.parquet` 保留 CF0/1/2/4 支持和拒绝原因；实际轨迹与 delta 保存于 scenario_trajectories。
CF0 重复要求相同批次、固定随机种子下数值完全相等。情景使用固定 anchor 基准。
CF1 联合替换气象与水分；CF2 替换完整历史块。跨网格百分位转移无可靠重算时拒绝。
共同支持不足的 CF4 不计算交互；真实四组描述性分析不会冒称同一 anchor 反事实。
这些结果是模型条件轨迹差异，不是识别出的因果效应。样本抽样区间与模型情景不确定性不混用；未估计的情景区间保持缺失。

## 8. 鲁棒性与局限

恢复85/90/95%阈值和两种干旱斜率定义在可运行数据上分别重算；定义变化未重训模型的表格明确标为描述敏感性。
历史23/46/69槽在共同69槽历史清单比较，若执行失败保留实际状态和日志。
Synthetic grids=12、Bi-GRU最多3 epoch、XGBoost最多40树属于有界工程 smoke 预算，不等于真实 pilot 研究预算。
真实数据缺失、MODIS集合版本未核实、再分析水分代理、遥感合成日期精度、未观测混杂、森林图年份合法性都限制解释。
Moirai 预训练包含 climate/nature 数据域；不能保证其原训练库无目标区域相关时序，具体重叠未知。
代码单元测试不能替代认证导出、完整真实数据契约和独立外推验证。

## 9. 下一步研究决策

| 判断 | 当前证据 | 决策 |
|---|---|---|
| 数据支撑事件级生态响应 | 完整真实样本0 | 优先提供CVP及气象/遥感覆盖；暂不扩大样本 |
| FM有额外价值 | 只有合成适配/推理检验 | 不作价值判断；首先跑真实micro-pilot公平对照 |
| EcoRAG有创新支持 | 只有合成覆盖与消融 | 不进入ARM；先核验真实历史库支持 |
| RQ1恢复解耦 | 无真实事件队列 | 无法判断；核验真实QA/删失后再研究 |
| RQ2历史信息 | 合成共同窗口测试 | 无法推断生理生态记忆 |
| RQ3交互 | 四组合支持可能不足且无真实数据 | 保留拒绝结果，不放宽阈值制造效应 |
| 动态情景可靠性 | 工程恒等/拒绝测试 | 限于方法探索；不声称DoFlow因果识别 |

## 10. 实际复现指令

```bash
cd /mnt/sda/ubuntu/lkx/papers/paper_ope1
export CUDA_VISIBLE_DEVICES=2 OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 MKL_NUM_THREADS=4
.venv/bin/python -m pytest -q
.venv/bin/python -m ecofm.cli run --config configs/smoke.yaml --resume
.venv/bin/python -m ecofm.cli run --config configs/real_pilot.yaml --resume
```

真实输入放在 data/processed/real/{samples,hydro_daily,eco_series}.parquet，必须带真实source_id、data_mode和验证过的地理/时间/单位元数据。
先使用 scripts/export_gee.py 和 scripts/prepare_real.py 检查数据，不把公开未分类 MODIS 片段伪装为完整样本。
待人工操作的准确来源、产品和文件路径见 reports/data_acquisition_blockers.md。原始文件不覆盖。
每次配置/代码/输入/权重revision变化产生不同缓存键；可按CLI阶段恢复；失败 traceback 保留在 artifacts/.../logs。
'''
    (folder/'reports/round1_report.md').write_text(report,encoding='utf-8')
    (ROOT/f'reports/round1_report_{r.mode}.md').write_text(report,encoding='utf-8')
    r.save_manifest()
