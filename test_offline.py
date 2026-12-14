"""Small, offline regression tests. All network interactions are mocked."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from analysis import exact_u
import openai_selection as client
from records import Replay, campaign_models, design, label_audit
from state_vocabulary import load_states_from_file


class Tests(unittest.TestCase):
    def test_statistics(self):
        self.assertEqual(exact_u([1, 1], [1, 1]), (2.0, 1.0))
        self.assertEqual(exact_u([1, 2], [3, 4]), (0.0, 1/3))
        self.assertEqual(exact_u([2, 5], [2, 2]), (3.0, 1.0))

    def test_inputs(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'labels.txt'
            for bad in ('AUTH"\n', 'a\na\n', '  \n# nothing\n'):
                path.write_text(bad, encoding='utf-8')
                with self.assertRaises(ValueError):
                    load_states_from_file(path)

    def test_cached_study(self):
        replay = Replay(*design())
        result, _ = replay.run()
        self.assertEqual([sum(r[k] for r in result) for k in
                          ['finished', 'generated_models', 'extracted', 'unresolved', 'failed_format']],
                         [100, 99, 33, 66, 1])
        audit, controls = label_audit(replay)
        self.assertEqual(len(controls), 160)
        self.assertEqual(sum(t['occurrences'] for t in audit['natural'].values()), 440)
        counts = audit['counts']
        self.assertEqual(counts['original']['trailing_quote']['accepted'], 1)
        self.assertEqual(counts['same_rule_frozen_list']['trailing_quote']['accepted'], 0)
        self.assertEqual(counts['same_rule_frozen_list']['foreign']['accepted'], 0)
        self.assertEqual(counts['same_rule_frozen_list']['valid']['accepted'], 40)

    def test_trace(self):
        rows = campaign_models()
        self.assertEqual([r['n_edges'] for r in rows[:3]], [8, 12, 10])
        self.assertEqual([r['n_labels'] for r in rows[:3]], [5, 6, 7])
        self.assertEqual(sum(r['score'] != '' for r in rows), 53)

    @patch('openai_selection.http.client.HTTPSConnection')
    def test_default_offline(self, connection):
        with patch('sys.argv', ['openai_selection.py']), redirect_stdout(StringIO()):
            self.assertEqual(client.main(), 0)
        connection.assert_not_called()

    @patch('openai_selection.credential', return_value='test-only')
    @patch('openai_selection.http.client.HTTPSConnection')
    def test_request(self, transport, credential):
        req, text, _ = client.request_for('mqtt_t0.5_unseeded_r01')
        self.assertNotIn('seed', req)
        conn = transport.return_value
        response = conn.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps(dict(model=client.MODEL,
            choices=[dict(message=dict(content=text))])).encode()
        self.assertEqual(client.completion(req), text)
        transport.assert_called_once_with('api.openai.com', timeout=75)
        method, path, body, headers = conn.request.call_args.args
        self.assertEqual((method, path), ('POST', '/v1/chat/completions'))
        self.assertEqual(json.loads(body), dict(req, store=False))
        self.assertEqual(headers['Authorization'].split(), ['Bearer', credential.return_value])
        self.assertNotIn(b'test-only', body)
        conn.close.assert_called_once()

    @patch('openai_selection.credential', return_value='test-only')
    @patch('openai_selection.http.client.HTTPSConnection')
    def test_no_redirect_or_retry(self, transport, _):
        conn = transport.return_value
        conn.getresponse.return_value.status = 302
        with self.assertRaisesRegex(RuntimeError, '302'):
            client.completion(client.request_for('mqtt_t0.5_fixed_r01')[0])
        self.assertEqual(conn.request.call_count, 1)
        conn.close.assert_called_once()


if __name__ == '__main__':
    unittest.main()
