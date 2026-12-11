"""Execute the real service script with SDK output doubles; never contact OGE."""
import ast
import json
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'deployment/oge/irrigation_business/irrigation_business_v3.py'


def service_payload(parameters):
    tree = ast.parse(SOURCE.read_text())
    for item in tree.body:
        if isinstance(item, ast.Assign) and len(item.targets) == 1 and isinstance(item.targets[0], ast.Name):
            key = item.targets[0].id
            if key in parameters:
                item.value = ast.parse(repr(parameters[key]), mode='eval').body
    output = []

    class Collection:
        def __init__(self, feature):
            self.feature = feature

        def export(self, name):
            output.append({'type': 'FeatureCollection', 'features': [self.feature]})

    class Process:
        def __init__(self, name):
            self.name = name

        def execute(self, *args, **kwargs):
            if self.name == 'Geometry.MultiPolygon':
                return {'type': 'MultiPolygon', 'coordinates': kwargs['coordinates']}
            if self.name == 'Feature.loadFromGeometry':
                return {'type': 'Feature', 'geometry': args[0], 'properties': {'id': 'sdk-test-id', **args[1]}}
            if self.name == 'FeatureCollection.createFromFeature':
                return Collection(args[0])
            raise AssertionError('Unexpected OGE process '+self.name)

    class Service:
        @staticmethod
        def initialize():
            return Service()

        def getProcess(self, name):
            return Process(name)

    oge = ModuleType('oge')
    oge.initialize = lambda: None
    oge.Service = Service
    with patch.dict(sys.modules, {'oge': oge}):
        exec(compile(ast.fix_missing_locations(tree), str(SOURCE), 'exec'), {})  # noqa: S102 -- execute only the fixed repository service in tests
    assert len(output) == 1
    return output[0]


def service_result(parameters):
    from oge_main.infrastructure.oge_irrigation import parse_result
    return parse_result(service_payload(parameters), parameters)


def unit_request(unit_id='HGZ_YUELAI', count=748190, quota='general.p50'):
    return {'unit_id': unit_id, 'positive_pixels': count, 'observed_pixels': max(count, 1001478),
            'pixel_area_m2': 100.0, 'source_process_id': 'job-cloud-source',
            'quota_record_id': 'jiangsu-sushuijie-2025-2.tongnan_yangtze_plain.rice.'+quota}


def request_for_units(units, medium=0.2, high=0.35):
    return {'unitsJson': json.dumps(units), 'mediumShare': medium, 'highShare': high}
