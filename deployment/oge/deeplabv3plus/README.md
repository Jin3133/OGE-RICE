# DeepLabV3+ OGE seed-model image

This directory packages the recorded RGB cultivated-land candidate model as an
independent inference container. It is intended to be uploaded to OGE as a
seed-model image and then referenced by a personal operator.

## Confirmed platform constraints

- OGE accepts a Docker image archive in `.tar` format, up to 20 GB.
- The seed-model form requires inference and fine-tuning configuration files.
- Configuration uploads accept JSON, XML, YAML, and YML.
- The public UI's "download configuration template" action currently reports
  that the feature is unavailable. Therefore platform-specific configuration
  files must not be guessed; obtain the schema from an existing valid model or
  the competition support group before upload.

## Build inputs

Export the training checkpoint without optimizer state:

```bash
.venv/bin/python tools/export_inference_checkpoint.py \
  --checkpoint outputs/deeplabv3plus_irrigation_rgb_v1/best.pt \
  --output deployment/oge/deeplabv3plus/model-inference.pt
```

Build and smoke-test the image from the repository root:

```bash
docker build --platform linux/amd64 \
  -f deployment/oge/deeplabv3plus/Dockerfile \
  -t oge-rice-deeplab:local .
docker run --rm \
  -v "$PWD/examples:/data" \
  oge-rice-deeplab:local \
  --input /data/input.tif \
  --output /data/output-mask.tif
```

Save the image for OGE upload:

```bash
docker save oge-rice-deeplab:local -o deployment/oge/deeplabv3plus/oge-rice-deeplab.tar
```

## Runtime contract implemented by the image

```text
python /opt/model/infer.py \
  --input <RGB GeoTIFF or image> \
  --output <binary GeoTIFF or PNG> \
  [--threshold 0.60] \
  [--tile-size 512] \
  [--overlap 128]
```

The output uses `0` for background and `1` for cultivated-land candidate
pixels in GeoTIFF, or `0` and `255` in PNG. GeoTIFF georeferencing is preserved.
The adjacent JSON records the model source, threshold, normalization rule, and
coverage statistics.

## Platform steps still pending

1. Obtain the authoritative OGE inference/fine-tuning configuration schema.
2. Confirm the OGE model runtime CPU architecture. The current build command
   targets the common Linux AMD64 runtime and must be changed if OGE specifies
   another architecture.
3. Validate the image's command contract against that schema.
4. Upload the `.tar` image and configuration files in Developer Console.
5. Create a personal operator that references the validated model image.
6. Run one OGE-hosted image through the operator and retain the online test
   response and result-layer evidence.

Until these steps pass, this package is migration-ready but must not be described
as deployed on OGE.
