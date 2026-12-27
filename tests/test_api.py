import os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ['KUDOS_DB'] = tempfile.mktemp(suffix='.db')
import server

class KudosAPITest(unittest.TestCase):
    def setUp(self):
        server.init_db()
        self.alice = self.login('alice@datacom.example', 'password123')
        self.bob = self.login('bob@datacom.example', 'password123')
        self.admin = self.login('admin@datacom.example', 'admin12345')

    def login(self, email, password):
        import json
        class Req:
            headers = {'Content-Length': str(len(json.dumps({'email': email, 'password': password})))}
            def read(self, n=None): return json.dumps({'email': email, 'password': password}).encode()
        h = server.Handler.__new__(server.Handler)
        h.rfile = Req()
        h.path = "/api/auth/login"
        h.headers = {"Content-Length": str(len(json.dumps({"email": email, "password": password})))}
        captured = {}
        h.send_response = lambda code: captured.update(code=code)
        h.send_header = lambda k, v: captured.update(**{k: v})
        h.end_headers = lambda: None
        h.wfile = type('W', (), {'write': lambda self, b: captured.update(body=b)})()
        h.do_POST()
        return json.loads(captured['body'])['user']['id']

    def test_schema_and_seed(self):
        with server.db() as con:
            self.assertEqual(con.execute('SELECT COUNT(*) FROM users').fetchone()[0], 3)
            cols = [r[1] for r in con.execute('PRAGMA table_info(kudos)')]
            for c in ['is_visible', 'moderated_by', 'moderated_at', 'reason_for_moderation']:
                self.assertIn(c, cols)

    def test_message_validation(self):
        self.assertEqual(3 <= len(server.clean_message('  Great work!  ')) <= 500, True)

if __name__ == '__main__':
    unittest.main()
