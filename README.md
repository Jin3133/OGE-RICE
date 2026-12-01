# OGE Main

禾灌智析项目的遥感模型、灌溉需水业务服务、PostGIS数据库与Web应用工程。

## 当前目标

1. 使用 OGE 官方武汉一号耕地分割数据建立可复现基线。
2. 训练 SegFormer-B0 主模型和 DeepLabV3+ 对照模型。
3. 将模型导出为 ONNX，并验证 PyTorch 与 ONNX 推理一致性。
4. 保留 OGE 平台模型调用和第三方推理服务两种部署适配方式。
5. 后续加入水稻精标数据，将耕地模型迁移到水稻分割。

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


## Web 本地联调与 Docker 启动

本地建议使用 Python 3.12、Node.js 24 和支持 Linux 容器的 Docker Desktop。
先运行 `docker compose -f compose.postgis.yml up -d`。在 PowerShell 中创建虚拟环境并启动 API：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[dev]'
$env:OGE_DATABASE_URL = 'postgresql+psycopg://oge:oge_dev_password@127.0.0.1:55432/oge_rice'
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m uvicorn oge_main.api.app:app --port 8000
```

另开终端，在 `web` 目录执行 `npm ci`、`$env:OGE_WEB_API_TARGET='http://127.0.0.1:8000'` 和 `npm run dev`。
网页在 http://localhost:5173，Swagger 在 http://localhost:8000/api/v1/docs。

Docker 联调可以从仓库根目录运行 `docker compose up --build`。
首页为 http://localhost，Swagger 为 http://localhost/api/v1/docs。
API 启动会迁移数据库，管理单元接口通过健康检查后再启动 Web 和 Worker。
数据库和成果使用持久卷。此 Compose 供本地联调，使用演示数据库凭据。
### 本轮 Web 交接

- 按定稿统一总览、任务、空间数据、影像配准和成果页面的导航与样式。任务创建分为确认范围、配置参数、核对提交。历史任务和草稿分别查看。
- 支持选择已登记管理单元、矩形框选或绘制多边形。迁移 `20261201_01` 为后台草稿增加管理单元版本关联，已有草稿兼容。
- 任务历史读取本地模型队列。提交本地模型需导入符合 `POST /api/v1/model-pipeline-operations` 的输入配置，并匹配管理单元版本与分析时段。详情显示后台真实状态。草稿登记、模型执行与业务结果各自独立。
- 成果页面支持地图点选、计算依据和已有成果版本对比；反馈表单提供修改预览。反馈写入、重算与真实 OGE 调用仍待联调。
- 已检查前端构建、核心导航、草稿恢复和地图操作。完整提交验证需要一套可在 Worker 内读取的真实影像、配准结果、模型权重和观测掩膜；成果联调还需一份包含管理单元、候选面积及已核验定额的样例。

