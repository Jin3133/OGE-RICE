# DeepLabV3+ OGE third-party container operator

This directory packages the recorded RGB cultivated-land candidate model as an
OGE third-party container operator. The contract follows the official
`oge_sample` container examples included with the competition materials.

## OGE execution contract

OGE assembles and runs a command in this form:

```text
<model script> <delimiter><input id> <input path> ... <delimiter><output id> <output path>
```

Register these values in OGE:

| Field | Value |
| --- | --- |
| Operator ID | `Coverage.irrigationCroplandCandidateV1` |
| Model script | `python /opt/model/infer.py` |
| Parameter delimiter | `--` |
| Source type | CPU |
| Input ID | `input` |
| Input type | `Coverage` |
| Output ID | `output` |
| Output type | `Coverage` |
| Output format | `TIF` |
| Threshold ID | `threshold` (`Double`, optional, default `0.60`) |
| Tile-size ID | `tile_size` (`Int`, optional, default `512`) |
| Overlap ID | `overlap` (`Int`, optional, default `128`) |
| Batch-size ID | `batch_size` (`Int`, optional, default `2`) |

Parameter IDs are entered without leading `--`. The platform adds the selected
delimiter. The output path is created by OGE and must not be supplied by the
calling development-center script.

The image intentionally has no `ENTRYPOINT` or `CMD`. The script writes exactly
one registered output file. Diagnostic metadata is printed to stdout; a JSON
file is only produced when the optional local-only `--metadata-output` argument
is explicitly provided.

## Build

Export the training checkpoint without optimizer state:

```bash
.venv/bin/python tools/export_inference_checkpoint.py \
  --checkpoint outputs/deeplabv3plus_irrigation_rgb_v1/best.pt \
  --output deployment/oge/deeplabv3plus/model-inference.pt
```

Build the target architecture used by the official examples:

```bash
docker build --platform linux/amd64 \
  -f deployment/oge/deeplabv3plus/Dockerfile \
  -t oge-rice-deeplab:1.0.0 .
```

Run by explicitly supplying the same model script that will be registered in
OGE:

```bash
docker run --rm --platform linux/amd64 \
  -v "$PWD/testdata:/data" \
  oge-rice-deeplab:1.0.0 \
  python /opt/model/infer.py \
  --input /data/input.tif \
  --output /data/output-mask.tif \
  --threshold 0.60
```

Export the upload package with `docker save`, not `docker export`:

```bash
docker save oge-rice-deeplab:1.0.0 \
  -o deployment/oge/deeplabv3plus/oge-rice-deeplab-amd64-1.0.0.tar
```

## Development-center call after registration

```python
import oge

oge.initialize()
service = oge.Service.initialize()

# Replace this data lookup with the selected OGE-hosted RGB Coverage.
rgb = service.getCoverage(coverageID="<coverage-id>", productID="<product-id>")

candidate = service.getProcess(
    "Coverage.irrigationCroplandCandidateV1"
).execute(rgb, 0.60, 512, 128, 2)

candidate.styles({"min": 0, "max": 1, "palette": ["#000000", "#21C978"]}).getMap(
    "Cultivated-land candidate"
)
candidate.export("irrigation-cropland-candidate-v1")
```

The exact parameter order must match the order saved in the OGE registration
form. Keep the operator private until one toolbox run and one development-center
call both succeed with the current image version.
