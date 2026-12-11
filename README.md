# 禾灌智析 · OGE Main

禾灌智析项目的遥感模型、灌溉需水业务服务、PostGIS数据库与Web应用工程。

## 当前平台与部署下载

双方代码以 `main` 为共同集成基线。当前版本为 **0.2.0-workspace**，包含悦来真实 OGE 掩膜、四分区统计、云端需水与关注分级、版本查询、结果导出和分区巡览。

最新交接及剩余工作见 [2026-12-11 交接记录](docs/04-development/team-release-2026-12-11.md)，实际开发与浏览器验收见 [工作台完成记录](docs/04-development/workspace-completion-2026-12-10.md)。

完整部署包名为 `禾灌智析-完整部署包-0.2.0-workspace.zip`，由维护者提供，包含源码、应用与数据库镜像、跨平台启动脚本。旧 GitHub Release 中的 review-current 不代表本次版本；以包内 `release-info.json` 为准。

完整解压后进入 `oge-rice-review`：Windows 双击 `start-review.cmd`；macOS/Linux 执行 `sh start-review.sh`。需先启动 Docker Desktop/Engine。访问 `http://127.0.0.1:8080`；端口占用时修改 `.env.review` 的 `OGE_REVIEW_PORT`。详细操作见 [部署说明](deployment/review/README.md)。

## 当前业务与下一步

OGE 完成遥感提取、像元统计、定额匹配、需水与分级；后台管理任务、版本、授权及结果，Web 提供地图、参数、反馈和导出。当前主链为固定悦来 2025 样区与种植季定额。真实四分区面积合计 112,228.5 亩，460 m³/亩对应 51,625,110 m³。

后续重点是目标电脑部署验收、官方服务证明、当前提取效果评价、分阶段定额和气象接入。DeepLab 等训练工作保留，尚不是当前 OGE 线上推理主链。下文模型开发资料保留作历史及后续扩展参考。

## 目录结构

```text
oge-main/
├── configs/                 # 实验配置
├── src/oge_main/            # 正式源码
│   ├── data/                # 数据集读取、划分与预处理
│   ├── domain/              # 版本化业务领域模型
│   ├── application/         # 面积统计与参考需水服务
│   ├── infrastructure/      # PostgreSQL/PostGIS 持久化
│   ├── api/                 # FastAPI 业务接口
│   └── utils/               # 指标、随机种子与配置工具
├── web/                     # Vue 3 + TypeScript Web 端
├── migrations/              # Alembic 数据库迁移
├── tools/                   # 数据检查、训练、评估、导出入口
├── tests/                   # 单元测试
├── deployment/              # OGE 与 Web 后台部署适配
└── references/              # 开源参考仓库，不纳入 Git
```

## 数据位置

原始数据不复制到本仓库。默认读取：

```text
../oge-rice/data/raw/oge_wuhan1_farm/extracted/
89d279976ef74625a1ea00d6cad512c1_farm
```

可通过环境变量覆盖：

```bash
export OGE_FARM_DATASET=/absolute/path/to/dataset
```

## 开源实现选择

- 主模型基于 Hugging Face Transformers 的 SegFormer 实现。
- 对照模型基于 Segmentation Models PyTorch 的 DeepLabV3+ 实现。
- MMSegmentation仅作为配置、部署和模型转换参考，不作为第一版硬依赖。

这样可以避免工程被 OpenMMLab 全套依赖绑定，同时保留后续接入其部署工具的可能。

## 快速开始

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
python tools/check_dataset.py
python tools/make_split.py
```

正式训练前生成质量约束后的数据划分和训练集归一化参数：

```bash
python tools/prepare_training_data.py
```

`FarmSegmentationDataset` 会同时返回 `valid_mask`。训练损失和评价指标必须忽略三个
波段同时为零的像元；`oge_main.losses.masked_bce_dice_loss` 已实现这一规则。

DeepLabV3+ 正式基线训练：

```bash
python tools/train_deeplabv3plus.py
```

快速验证训练链路时使用独立输出目录，避免覆盖正式实验：

```bash
python tools/train_deeplabv3plus.py \
  --epochs 1 --batch-size 2 --num-workers 0 \
  --encoder resnet18 --encoder-weights none \
  --max-train-batches 2 --max-valid-batches 1 \
  --output-directory outputs/smoke_deeplabv3plus
```

训练入口参考 SMP 官方二值分割示例的标准 PyTorch 循环，同时增加了 TIFF 数据读取、
无效像元屏蔽、IoU/F1/Precision/Recall、最佳权重、断点恢复与预测预览。

正式推理与结果留档：

```bash
python tools/infer_deeplabv3plus.py \
  --checkpoint outputs/deeplabv3plus_resnet50_trial5/best.pt \
  --split test --threshold 0.70 \
  --output-directory outputs/inference/deeplabv3plus_epoch3_test
```

推理目录会保存二值掩码、概率图、逐样本指标、代表性案例图，以及包含模型哈希、
Git版本、阈值来源和全局指标的 `inference_summary.json`。

## 模型成果自动处理

数据库迁移完成后，API接收模型处理任务并持久化为`queued` operation。耗时模型任务由独立Worker执行：

```bash
export OGE_DATABASE_URL='postgresql+psycopg://oge:oge_dev_password@127.0.0.1:55432/oge_rice'
export OGE_PIPELINE_ALLOWED_ROOTS='/absolute/path/to/oge-main:/absolute/path/to/project-data'

oge-api
python tools/run_model_pipeline_worker.py --poll-seconds 2
```

提交接口为`POST /api/v1/model-pipeline-operations`，必须携带`Idempotency-Key`；查询接口为`GET /api/v1/model-pipeline-operations/{operation_id}`。Worker成功后会自动登记遥感成果新版本、按管理单元生成面积统计新版本，并刷新版本化业务结果。模型候选成果始终保持待复核状态，不会因流程自动化而提升为核定面积。

## 比赛评审部署

使用 [评审部署指南](deployment/review/README.md) 启动独立的 Docker Compose 环境。该部署与训练、模型容器以及本地 Vite 开发环境分离。

工作台采用总览、任务向导、空间数据、配准和成果研判布局。任务读取版本化管理单元和灌溉定额库，成果页可查看已归档的江夏 OGE 结果以及本地分析成果。原有数据库可直接运行 Alembic 升级，迁移 `20261202_01` 在原江夏与定额迁移之后增加管理单元版本引用。

## 早期开发记录与旧版服务

仓库同步保留早期的 [OGE 平台脚本](oge_scripts/README.md)、[数据准备记录](docs/data-preparation.md)和[交接样本](handoff/minimal_spatial_sample/README.md)。业务工作台的启动和交接使用上面的评审部署说明及[闭环分工](docs/04-development/业务闭环验收与双人分工.md)。

早期 FastAPI 原型位于 `backend/app/`。如需复查旧版 API，可独立安装 `backend/requirements.txt` 后运行 `uvicorn backend.app.main:app --port 3000`。旧版 OGE 耕地服务所需变量仍保留在 `.env.example`。
