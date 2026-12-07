"""Validate the supplied lab JSON schema and fixtures; not a runtime verification."""
from pathlib import Path
import json
from jsonschema import Draft202012Validator
root=Path(__file__).resolve().parents[1]/'examples'
load=lambda f:json.loads((root/f).read_text())
schema=load('step-definition.schema.json')
Draft202012Validator.check_schema(schema)
Draft202012Validator.check_schema(load('step-result.schema.json'))
for f in sorted(root.glob('*.step.json')):
    d=load(f.name); Draft202012Validator(schema).validate(d)
    c=d['contract']; fixture=load(f.name.replace('.step.','.fixture.'))
    for k in ['inputs','parameters']:
        for name, port in c[k].items():
            Draft202012Validator.check_schema(port['schema'])
            if name in fixture[k]: Draft202012Validator(port['schema']).validate(fixture[k][name])
            elif port['required']: raise ValueError(f'{f.name}: missing {k}.{name}')
            if 'default' in port: Draft202012Validator(port['schema']).validate(port['default'])
        assert not (set(fixture[k])-set(c[k]))
    for port in c['outputs'].values(): Draft202012Validator.check_schema(port['schema'])
    for variant in c['results'].values(): assert set(variant['required_outputs'])<=set(c['outputs'])
    for direction in ('inputs','outputs'): assert set(d['bindings'][direction])<=set(c[direction])
    assert 0<d['policy']['heartbeat_interval_s']<d['policy']['heartbeat_timeout_s']<=d['policy']['attempt_timeout_s']<=d['policy']['execution_timeout_s']
    print('PASS', f.name)
