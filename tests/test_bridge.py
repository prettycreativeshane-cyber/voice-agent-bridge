import json
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor

from voice_agent_bridge import Bridge, parse_message, MAX_LINE_BYTES


def intent(request_id='demo-0001', action='lookup_demo_hours', arguments=None):
    return {'type': 'intent', 'request_id': request_id, 'action': action,
            'arguments': {'department': 'studio'} if arguments is None else arguments}


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.bridge = Bridge()

    def test_read_action_is_immediate_and_replayed(self):
        result = self.bridge.process(intent())
        self.assertEqual(result['status'], 'completed')
        self.assertFalse(result['replayed'])
        self.assertEqual(result['result']['hours'], 'Mon-Fri 09:00-17:00')
        replay = self.bridge.process(intent())
        self.assertTrue(replay['replayed'])
        self.assertEqual(replay['result'], result['result'])

    def test_strict_intent_policy(self):
        invalid = [
            intent(action='dial_phone'), intent(arguments={'department': 'not-a-real-department'}),
            intent(arguments={'department': 'studio', 'url': 'https://example.invalid'}),
            intent(arguments={'department': True}), intent(request_id='bad space'),
            dict(intent(), confirmed=True), {'request_id': 'demo-0001'}, [], None,
            intent(action='save_demo_note', arguments={'topic': 'test', 'text': 'x' * 161}),
            intent(action='save_demo_note', arguments={'topic': 'test', 'text': 'x\n'}),
            intent(action='save_demo_note', arguments={'topic': 'test', 'text': False}),
        ]
        for value in invalid:
            with self.subTest(value_type=type(value).__name__):
                self.assertEqual(self.bridge.process(value)['status'], 'rejected')
        self.assertEqual(self.bridge.note_count, 0)

    def test_same_id_different_args_conflict(self):
        self.bridge.process(intent())
        result = self.bridge.process(intent(arguments={'department': 'support'}))
        self.assertEqual(result['code'], 'request_id_conflict')

    def test_explicit_confirmation_and_replay(self):
        request = intent(action='save_demo_note', arguments={'topic': 'test', 'text': 'Fictional note'})
        pending = self.bridge.process(request)
        self.assertEqual(pending['status'], 'confirmation_required')
        self.assertEqual(self.bridge.note_count, 0)
        self.assertEqual(pending['preview']['arguments'], request['arguments'])
        repeated = self.bridge.process(request)
        self.assertEqual(repeated['review_id'], pending['review_id'])
        self.assertTrue(repeated['replayed'])
        for correction in [{'review_id': 'wrong'}, {'request_id': 'demo-9999'}, {'decision': True}, {'decision': 'auto'}, {'extra': 'x'}]:
            confirm = {'type': 'confirmation', 'request_id': request['request_id'], 'review_id': pending['review_id'], 'decision': 'approve'}
            confirm.update(correction)
            self.assertEqual(self.bridge.process(confirm)['status'], 'rejected')
        self.assertEqual(self.bridge.note_count, 0)
        confirm = {'type': 'confirmation', 'request_id': request['request_id'], 'review_id': pending['review_id'], 'decision': 'approve'}
        accepted = self.bridge.process(confirm)
        self.assertEqual(accepted['status'], 'completed')
        self.assertEqual(self.bridge.note_count, 1)
        self.assertTrue(self.bridge.process(confirm)['replayed'])
        self.assertEqual(self.bridge.note_count, 1)
        self.assertTrue(self.bridge.process(request)['replayed'])
        self.assertEqual(self.bridge.process(dict(confirm, decision='deny'))['code'], 'decision_conflict')

    def test_deny_is_terminal(self):
        pending = self.bridge.process(intent(action='save_demo_note', arguments={'topic': 'x', 'text': 'Synthetic'}))
        confirm = {'type': 'confirmation', 'request_id': 'demo-0001', 'review_id': pending['review_id'], 'decision': 'deny'}
        self.assertEqual(self.bridge.process(confirm)['status'], 'denied')
        self.assertTrue(self.bridge.process(confirm)['replayed'])
        self.assertEqual(self.bridge.process(dict(confirm, decision='approve'))['code'], 'decision_conflict')
        self.assertEqual(self.bridge.note_count, 0)

    def test_concurrent_duplicate_confirmation(self):
        pending = self.bridge.process(intent(action='save_demo_note', arguments={'topic': 'x', 'text': 'Synthetic'}))
        confirm = {'type': 'confirmation', 'request_id': 'demo-0001', 'review_id': pending['review_id'], 'decision': 'approve'}
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(self.bridge.process, [confirm] * 8))
        self.assertEqual(self.bridge.note_count, 1)
        self.assertEqual(sum(not r['replayed'] for r in results), 1)

    def test_bounded_store_preserves_existing_replay(self):
        bridge = Bridge(max_requests=1)
        bridge.process(intent())
        self.assertEqual(bridge.process(intent('demo-0002'))['code'], 'store_full')
        self.assertTrue(bridge.process(intent())['replayed'])

    def test_caller_mutating_return_cannot_alter_stored_result(self):
        result = self.bridge.process(intent())
        result['result']['hours'] = 'changed'
        self.assertNotEqual(self.bridge.process(intent())['result']['hours'], 'changed')

    def test_parser_rejects_duplicate_keys_and_constants(self):
        for data in (b'{"type":"intent","type":"confirmation"}', b'{"x": NaN}', b'{"x": Infinity}', b'\xff', b' ' * (MAX_LINE_BYTES + 1), b'[' * 2000):
            with self.subTest(data_len=len(data)):
                self.assertRaises(ValueError, parse_message, data)
        self.assertEqual(parse_message(b'{"type":"intent"}'), {'type': 'intent'})

    def test_submit_is_not_confirmation_path(self):
        request = intent(action='save_demo_note', arguments={'topic': 'x', 'text': 'Synthetic'})
        pending = self.bridge.submit(request)
        confirmation = {'type': 'confirmation', 'request_id': request['request_id'],
                        'review_id': pending['review_id'], 'decision': 'approve'}
        self.assertEqual(self.bridge.submit(confirmation)['code'], 'invalid_intent')
        self.assertEqual(self.bridge.confirm(request)['code'], 'invalid_confirmation')
        self.assertEqual(self.bridge.note_count, 0)

    def test_cli_review_round_trip_and_oversize_recovery(self):
        p = subprocess.Popen([sys.executable, '-m', 'voice_agent_bridge'], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        def exchange(message):
            p.stdin.write(json.dumps(message) + '\n')
            p.stdin.flush()
            return json.loads(p.stdout.readline())
        try:
            request = intent(action='save_demo_note', arguments={'topic': 'x', 'text': 'Fictional'})
            p.stdin.write('x' * (MAX_LINE_BYTES + 100) + '\n'); p.stdin.flush()
            self.assertEqual(json.loads(p.stdout.readline())['code'], 'message_too_large')
            review = exchange(request)
            self.assertEqual(review['status'], 'confirmation_required')
            decision = {'type': 'confirmation', 'request_id': request['request_id'],
                        'review_id': review['review_id'], 'decision': 'approve'}
            self.assertEqual(exchange(decision)['result']['note_count'], 1)
            self.assertTrue(exchange(decision)['replayed'])
            p.stdin.close()
            self.assertEqual(p.wait(timeout=5), 0)
            self.assertEqual(p.stderr.read(), '')
        finally:
            if p.poll() is None:
                p.kill(); p.wait()
            for stream in (p.stdin, p.stdout, p.stderr):
                stream.close()

    def test_cli_demo_and_json_lines(self):
        demo = subprocess.run([sys.executable, '-m', 'voice_agent_bridge', '--demo'], capture_output=True, text=True, check=True)
        records = [json.loads(line) for line in demo.stdout.splitlines()]
        self.assertEqual([r['status'] for r in records], ['completed', 'confirmation_required', 'completed', 'completed'])
        self.assertTrue(records[-1]['replayed'])
        cli = subprocess.run([sys.executable, '-m', 'voice_agent_bridge'], input=json.dumps(intent()) + '\n{broken\n' + json.dumps(intent()) + '\n', capture_output=True, text=True, check=True)
        records = [json.loads(line) for line in cli.stdout.splitlines()]
        self.assertEqual([r['status'] for r in records], ['completed', 'rejected', 'completed'])
        self.assertTrue(records[-1]['replayed'])


if __name__ == '__main__':
    unittest.main()
