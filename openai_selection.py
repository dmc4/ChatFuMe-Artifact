"""Inspect one archived selection or explicitly request one fresh selection."""
import argparse
from getpass import getpass, GetPassWarning
import http.client
import json
import os
import sys
import warnings

from records import design, read_json, require
from study import digest, make_schedule, parse, payload, render

HOST = 'api.openai.com'
PATH = '/v1/chat/completions'
MODEL = 'gpt-4o-mini-2024-07-18'


def request_for(trial):
    cfg, snaps = design()
    job = next((item for item in make_schedule(cfg) if item['id'] == trial), None)
    require(job is not None, 'Choose a trial ID from the study schedule.')
    snap = snaps[job['protocol']]
    calls = read_json('responses.json.gz')
    summary = next(t for t in calls if t['trial'] == 'summary_' + job['protocol'])
    selection = next(t for t in calls if t['trial'] == trial and t['stage'] == 'selection')
    messages = render(snap, 'selection', summary=summary['reply'])
    request = payload(cfg, messages, job['temperature'], job['seed'])
    require(request['model'] == MODEL and digest(request) == selection['request_sha256'],
            'Selection request does not match the study.')
    return request, selection['reply'], snap


def credential():
    key = os.environ.get('OPENAI_API_KEY', '').strip()
    if not key and sys.stdin.isatty():
        with warnings.catch_warnings():
            warnings.simplefilter('error', GetPassWarning)
            key = getpass('OpenAI API key (hidden, not saved): ').strip()
    if not key or not key.isascii() or any(ch.isspace() for ch in key):
        raise ValueError('A credential is required for live mode.')
    return key


def completion(request):
    # Use the official HTTPS host directly. No base URL overrides, redirects or retries.
    require(request['model'] == MODEL, 'Unexpected model')
    key = credential()
    connection = http.client.HTTPSConnection(HOST, timeout=75)
    try:
        body = json.dumps(dict(request, store=False), ensure_ascii=False).encode('utf-8')
        connection.request('POST', PATH, body, {
            'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key})
        response = connection.getresponse()
        if response.status != 200:
            raise RuntimeError(f'OpenAI returned HTTP {response.status}. No retry was made.')
        parsed = json.loads(response.read(1_000_000))
        require(parsed['model'] == MODEL, 'Unexpected model version.')
        return parsed['choices'][0]['message']['content']
    finally:
        connection.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--trial', default='mqtt_t0.5_fixed_r01')
    parser.add_argument('--live', action='store_true',
                        help='Send one billable OpenAI state-selection request.')
    args = parser.parse_args()
    try:
        request, cached, snap = request_for(args.trial)
    except (KeyError, ValueError, StopIteration):
        parser.error('Unknown trial or invalid archive. Run reproduce.py first.')
    try:
        reply = completion(request) if args.live else cached
        names = parse('selection', reply, snap)
    except RuntimeError as exc:
        print(exc, file=sys.stderr)
        return 1
    except Exception:
        # Never echo request headers, response bodies, credentials or an SDK traceback.
        print('Selection failed. Check credentials, model access and response format.', file=sys.stderr)
        return 1
    print(json.dumps(dict(source='live' if args.live else 'cache',
                          model=MODEL, trial=args.trial, selected=names)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
