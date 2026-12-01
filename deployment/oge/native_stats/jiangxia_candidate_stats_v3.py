import oge


oge.initialize()
service = oge.Service()

""""" begin param definition
Args:
augustCoverageID (String): Sentinel-2 L2A August scene ID
octoberCoverageID (String): Sentinel-2 L2A October scene ID
end param definition """""
augustCoverageID = "T50RKU_20250816T025529"
octoberCoverageID = "T50RKU_20251005T025529"

aoi = service.getProcess("Geometry.MultiPolygon").execute(
    coordinates=[[[
        [230000.0, 3345000.0],
        [231000.0, 3345000.0],
        [231000.0, 3346000.0],
        [230000.0, 3346000.0],
        [230000.0, 3345000.0],
    ]]],
    crs="EPSG:32650",
    geodesic="false",
)
august = service.getCoverage(coverageID=augustCoverageID, productID="S2_MSIL2A")
october = service.getCoverage(coverageID=octoberCoverageID, productID="S2_MSIL2A")
august = service.getProcess("Coverage.clip").execute(august, aoi)
october = service.getProcess("Coverage.clip").execute(october, aoi)
august = service.getProcess("Coverage.toFloat").execute(august)
october = service.getProcess("Coverage.toFloat").execute(october)
aug_ndvi = service.getProcess("Coverage.normalizedDifference").execute(august, ["B08", "B04"])
oct_ndvi = service.getProcess("Coverage.normalizedDifference").execute(october, ["B08", "B04"])
delta = service.getProcess("Coverage.subtract").execute(aug_ndvi, oct_ndvi)
zero = service.getProcess("Coverage.multiplyNum").execute(aug_ndvi, 0.0)
vegetation_threshold = service.getProcess("Coverage.subtractNum").execute(zero, -0.25)
decline_threshold = service.getProcess("Coverage.subtractNum").execute(zero, -0.10)
vegetation = service.getProcess("Coverage.gt").execute(aug_ndvi, vegetation_threshold)
decline = service.getProcess("Coverage.gt").execute(delta, decline_threshold)
mask = service.getProcess("Coverage.multiply").execute(vegetation, decline)

# A positive pixel has value 1 and contributes 100 m² on this 10 m UTM grid.
positive = service.getProcess("Coverage.reduceRegion").execute(
    mask, "sum", 0, aoi, 10.0, 100000, "EPSG:32650"
)
area_layer = service.getProcess("Coverage.multiplyNum").execute(mask, 100.0)
area_m2 = service.getProcess("Coverage.reduceRegion").execute(
    area_layer, "sum", 0, aoi, 10.0, 100000, "EPSG:32650"
)
# Batch output: select GEOJSON in the OGE result dialog (CSV failed at the
# platform export step). The values are calculated, not literal attributes.
result = service.getProcess("Feature.loadFromGeometry").execute(aoi, {"unit_id": "JX1K_R07C05_SW"})
result = service.getProcess("Feature.set").execute(
    result, ["positive_pixels", positive, "candidate_area_m2", area_m2]
)
result.export("JX1K_V3_native_candidate_stats_geojson")
