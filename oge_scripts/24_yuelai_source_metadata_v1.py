"""Read the selected Yuelai scene metadata with the documented model 344 API."""

import oge

oge.initialize()
service = oge.Service()
metadata = service.getProcess("Coverage.metadata").execute(
    coverageID="T51SUR_20250814T023131", productID="S2_MSIL2A"
)
metadata.log("YUELAI_SOURCE_METADATA")
