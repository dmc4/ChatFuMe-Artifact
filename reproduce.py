"""Verify the release and rebuild the analysis locally using the cached records."""
import argparse
import csv
import hashlib
import json
import math

from analysis import analyze
from records import (ROOT, Replay, campaign_models, design, label_audit, require,
                     save_csv, save_json)


def verify_files():
    manifest = (ROOT / 'MANIFEST.sha256').read_text(encoding='utf-8')
    names = set()
    for line in manifest.splitlines():
        expected, name = line.split('  ', 1)
        path = ROOT / name
        require(path.resolve().is_relative_to(ROOT) and not path.is_symlink(), 'Unexpected path')
        require(name not in names, 'Repeated manifest path')
        names.add(name)
        data = path.read_bytes()
        if path.suffix != '.gz':
            data = data.replace(b'\r\n', b'\n')
        require(hashlib.sha256(data).hexdigest() == expected, 'Checksum mismatch: ' + name)
    print(f'Integrity OK for {len(names)} files.')


def calculate(out, intervals=False, export=False):
    study = Replay(*design(), export=out/'study' if export else None)
    groups, rates = study.run()
    audit, controls = label_audit(study)
    example = []
    feedback = campaign_models(out/'campaigns' if export else None, example=example)
    save_json(out / 'feedback_example.json', example)
    results = analyze(intervals)
    results['variance'] = groups
    results['feedback'] = feedback
    for key, rows in results.items():
        save_csv(out / (key + '.csv'), rows)
    save_json(out / 'label_audit.json', audit)
    save_csv(out / 'label_frequency.csv', rates)
    save_json(out / 'label_controls.json', controls)
    print('Study verified: 304 responses, 100 trials, 99 scripts, 33 resolved graphs.')
    print('Controlled label checks: 40 valid and 120 invalid. See label_audit.json.')
    print('Campaigns: 40 archives. Detailed trace: 54 generator versions.')
    for row in results['rq2'] + results['rq3']:
        print(f"{row['metric']:>20}: {row['mean_chat']:11.3f} vs {row['mean_other']:11.3f}"
              f"   Holm p={row['p_holm']:.6g}")
    paired = results['rq4'][0]
    print(f"RQ4 mean difference: {paired['mean_difference']:.1f}, sign p={paired['p_sign']:.6g}")


def equivalent(value, reference):
    if value == reference:
        return True
    try:
        return math.isclose(float(value), float(reference), rel_tol=1e-10, abs_tol=1e-10)
    except ValueError:
        return False


def check_results(out, intervals):
    def rows(file):
        with file.open(encoding='utf-8', newline='') as stream:
            return list(csv.DictReader(stream))

    for name in ('rq2', 'rq3', 'rq4', 'sensitivity', 'variance', 'feedback'):
        reference = rows(ROOT / 'results' / (name + '.csv'))
        observed = rows(out / (name + '.csv'))
        require(len(reference) == len(observed), 'Table length changed: ' + name)
        for i, (ref, obs) in enumerate(zip(reference, observed), 1):
            require(ref.keys() == obs.keys(), 'Column names changed: ' + name)
            for key in ref:
                if not intervals and key in ('ci_low', 'ci_high'):
                    continue
                require(equivalent(obs[key], ref[key]), f'Mismatch in {name}, row {i}, {key}')
    for name in ('label_audit.json', 'feedback_example.json'):
        ref = json.loads((ROOT / 'results' / name).read_text(encoding='utf-8'))
        require(json.loads((out / name).read_text(encoding='utf-8')) == ref,
                name + ' differs')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--intervals', action='store_true',
                        help='Also recompute the 100,000-resample bootstrap intervals with NumPy.')
    parser.add_argument('--export', action='store_true',
                        help='Expand the compressed text, prompts and graphs under build/.')
    args = parser.parse_args()
    verify_files()
    out = ROOT / 'build'
    if args.intervals:
        try:
            import numpy
        except ImportError:
            parser.error('Install requirements.txt for --intervals, or omit this option.')
    calculate(out, args.intervals, args.export)
    check_results(out, args.intervals)
    if not args.intervals:
        print('Bootstrap intervals skipped. Use --intervals to recompute them.')
    print('Recomputed results match the reference tables. See build/.')


if __name__ == '__main__':
    main()
