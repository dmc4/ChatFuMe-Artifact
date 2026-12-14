"""Read the compact archive locally. Never import or run a generated program."""
from collections import Counter, defaultdict
import ast
import csv
import gzip
import hashlib
import json
import re
from pathlib import Path

import fsm
import metrics
from state_vocabulary import load_states_from_file
from study import FormatError, digest, make_schedule, parse, payload, render

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'data'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read_json(name):
    path = DATA / name
    opener = gzip.open if name.endswith('.gz') else open
    with opener(path, 'rt', encoding='utf-8') as source:
        return json.load(source)


def read_table(name):
    with (DATA / name).open(encoding='utf-8', newline='') as source:
        return list(csv.DictReader(source))


def save_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False) + '\n',
                    encoding='utf-8', newline='\n')


def save_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def design():
    spec = read_json('study.json')
    cfg, snapshots = spec['config'], spec['snapshots']
    for protocol in cfg['protocols']:
        snap = snapshots[protocol]
        names = load_states_from_file(DATA / 'labels' / (protocol + '.txt'),
                                      min_count=snap['selection_size'])
        require(names == snap['candidates'], 'Changed vocabulary: ' + protocol)
    return cfg, snapshots


class Replay:
    """Index by trial, stage and attempt. Identical requests can have different replies."""

    def __init__(self, cfg, snapshots, export=None):
        self.cfg, self.snapshots, self.export = cfg, snapshots, export
        self.index = defaultdict(list)
        self.selections = defaultdict(list)
        self.totals = Counter()
        for call in read_json('responses.json.gz'):
            self.index[call['trial'], call['stage']].append(call)

    def stage(self, job, stage, **fields):
        trial, protocol = job['id'], job['protocol']
        snap = self.snapshots[protocol]
        messages = render(snap, stage, **fields)
        request = payload(self.cfg, messages, job['temperature'], job['seed'])
        attempts = self.index.pop((trial, stage))
        require(1 <= len(attempts) <= 1 + self.cfg['max_format_retries'], trial)
        for number, call in enumerate(attempts, 1):
            require(call['attempt'] == number and digest(request) == call['request_sha256'],
                    'Reconstructed input differs for ' + trial + '/' + stage)
            self.totals[stage] += 1
            if stage == 'selection' and number == 1:
                self.selections[protocol].append((job['seed'], call['reply']))
            if self.export:
                save_json(self.export / trial / f'{stage}_{number}.json',
                          {'request': request, 'response_text': call['reply'],
                           'finish_reason': call['finish'], 'status': call['status']})
            try:
                value = parse(stage, call['reply'], snap)
            except FormatError:
                require(call['status'] == 'invalid', 'Unexpected parse failure in ' + trial)
                continue
            require(call['status'] == 'valid' and number == len(attempts),
                    'Unexpected acceptance in ' + trial)
            return value, number
        return None, len(attempts)

    def run(self):
        summaries = {}
        for protocol in self.cfg['protocols']:
            job = dict(id='summary_' + protocol, protocol=protocol,
                       temperature=self.cfg['summary_temperature'], seed=self.cfg['llm_seed'])
            summaries[protocol], _ = self.stage(job, 'summary')
        archived = {item['id']: item for item in read_json('models.json.gz')}
        groups = defaultdict(list)
        for job in make_schedule(self.cfg):
            name, protocol = job['id'], job['protocol']
            selected, a = self.stage(job, 'selection', summary=summaries[protocol])
            outline, b = self.stage(job, 'outline', states=selected)
            code, c = self.stage(job, 'model', outline=outline)
            graph = fsm.extract(code, selected) if code else None
            status = ('format_failed' if graph is None else
                      'ok' if graph['status'] == 'extracted' else 'graph_unresolved')
            record = dict(id=name, selected=selected, graph=graph, status=status,
                          script_digest=digest(code) if code else None)
            require(record == archived.pop(name), 'Model or labels changed for ' + name)
            if self.export:
                save_json(self.export / name / 'model.json', record)
                if code:
                    (self.export / name / 'generator.py.txt').write_bytes(code.encode('utf-8'))
            row = dict(job, selected=selected, graph=graph, status=status,
                       first_selection_valid=(a == 1), retries=a + b + c - 3, transport_errors=0)
            if code:
                row['model_sha256'] = digest(code)
            groups[job['group']].append(row)
        require(not self.index and not archived, 'Unconsumed study records')
        require(self.totals == dict(summary=3, selection=100, outline=100, model=101),
                'Study call counts changed')
        results, rates = [], []
        for group, rows in sorted(groups.items()):
            snap = self.snapshots[rows[0]['protocol']]
            summary, frequencies = metrics.summarize(rows[0], rows, self.cfg['repeats'],
                                                       snap['candidates'])
            results.append(summary)
            rates.extend(frequencies)
        return results, rates


def old_membership(raw, labels):
    # The recorded selection loop stripped a Markdown language line before parsing.
    blocks = re.findall(r'```(.*?)```', raw, flags=re.S)
    text = '\n'.join(blocks) if blocks else raw
    try:
        records = json.loads('\n'.join(text.splitlines()[1:]))
        return all(x['select'] in labels for x in records)
    except (TypeError, KeyError, ValueError):
        return False


def label_audit(replay):
    data = read_json('reference_labels.json')
    refs = {'mqtt': list(data['mqtt_type'].values()),
            'modbus': list(data['modbus_function'].values()),
            'daap': list(data['owntone_fields'])}
    natural, controls = {}, []
    for protocol, reference in refs.items():
        snap = replay.snapshots[protocol]
        frozen = list(snap['candidates'])
        require(set(reference) == set(frozen), protocol + ' reference mismatch')
        original = list(frozen)
        for change in snap['corrections']:
            slot = change['line'] - 1
            require(original[slot] == change['replacement'], 'Repair location differs')
            original[slot] = change['original']

        def classify(raw):
            try:
                parse('selection', raw, snap)
                strict = True
            except FormatError:
                strict = False
            return {'original': old_membership(raw, original),
                    'same_rule_frozen_list': old_membership(raw, frozen),
                    'variance_parser': strict}

        counts, seeds, accepts = Counter(), Counter(), Counter()
        for seed, raw in replay.selections[protocol]:
            names = parse('selection', raw, snap)
            counts.update(names)
            seeds['fixed' if seed is not None else 'seed_omitted'] += len(names)
            accepts.update(classify(raw))
        natural[protocol] = dict(responses=len(replay.selections[protocol]),
                                 occurrences=sum(counts.values()), distinct=len(counts),
                                 label_counts=dict(counts), by_seed=dict(seeds),
                                 unsupported_occurrences=sum(n for x, n in counts.items()
                                                             if x not in reference),
                                 replayed_accepts=dict(accepts))
        foreign = [x for other, labels in refs.items() if other != protocol for x in labels]
        for family, pool in [('valid', reference), ('foreign', foreign),
                             ('trailing_quote', [x + '"' for x in reference])]:
            for label in pool:
                chosen = [label] + [x for x in reference if x != label][:snap['selection_size']-1]
                require(sum(x not in reference for x in chosen) == int(family != 'valid'),
                        'Invalid label control')
                body = [{'select': x, 'reason': 'Label audit control.'} for x in chosen]
                reply = '```json\n' + json.dumps(body) + '\n```'
                controls.append(dict(protocol=protocol, family=family, candidate=label,
                                     accept=classify(reply)))
    counts = {}
    for check in controls[0]['accept']:
        counts[check] = {}
        for family in ['valid', 'foreign', 'trailing_quote']:
            items = [r for r in controls if r['family'] == family]
            errors = [r['protocol'] + '/' + r['candidate'] for r in items
                      if r['accept'][check] != (family == 'valid')]
            counts[check][family] = dict(accepted=sum(r['accept'][check] for r in items),
                                          total=len(items), unexpected=errors)
    return dict(natural=natural, counts=counts), controls


def campaign_models(export=None, example=None):
    """Audit archived text blocks. A missing score or declaration remains missing."""
    events = read_json('campaigns.json.gz')
    counts = read_table('campaign_index.csv')
    phases = read_table('feedback.csv')
    require(set(events) == {r['record'] for r in counts}, 'Campaign inventory differs')
    feedback = []
    for row in counts:
        name = row['record']
        blocks = events[name]
        actual = Counter(k for k, _ in blocks)
        require(actual == Counter({k: int(v) for k, v in row.items() if k != 'record'}),
                'Event counts differ for ' + name)
        if export:
            save_json(export / name / 'events.json', blocks)
        selected = None
        version = 0
        prior, previous, action = None, None, None
        for marker, text in blocks:
            if marker == 'select_state':
                selected = ast.literal_eval(text)
                require(isinstance(selected, list) and all(isinstance(x, str) for x in selected),
                        'Invalid recorded selection')
            elif marker == 'action':
                action = text.strip()
            elif marker == 'score' and name == 'rq2_B01':
                require(version and phases[version-1]['score'] == text.strip(), 'Score mismatch')
            elif marker == 'generator':
                require(selected is not None, 'No preceding selection in ' + name)
                version += 1
                graph = fsm.extract(text, selected)
                if export:
                    (export / name / f'generator_{version:03}.py.txt').write_bytes(text.encode())
                    save_json(export / name / f'model_{version:03}.json',
                              {'last_selected': selected, 'graph': graph})
                if name == 'rq2_B01':
                    phase = phases[version-1]
                    require(int(phase['version']) == version and
                            hashlib.sha256(text.encode()).hexdigest() == phase['sha256'],
                            'Generator hash mismatch')
                    if example is not None and version <= 3:
                        example.append(dict(version=version, selected=selected,
                                            score=int(phase['score']), graph=graph))
                    edges = ({tuple(x) for x in graph['edges']}
                             if graph['status'] == 'extracted' else None)
                    comparable = previous is not None and edges is not None
                    feedback.append(dict(version=version, preceding_action=action,
                                         selected=' '.join(selected), n_labels=len(selected),
                                         labels_added=' '.join(sorted(set(selected)-prior)) if prior else '',
                                         labels_removed=' '.join(sorted(prior-set(selected))) if prior else '',
                                         extraction=graph['status'],
                                         n_edges=len(edges) if edges is not None else None,
                                         edges_added=len(edges-previous) if comparable else None,
                                         edges_removed=len(previous-edges) if comparable else None,
                                         score=phase['score'], attempts=phase['send_attempts']))
                    prior, previous, action = set(selected), edges, None
    require(len(feedback) == len(phases) == 54, 'Incomplete trace')
    return feedback
