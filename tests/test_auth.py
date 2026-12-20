import os
import re
import tempfile
import time
import unittest
from pathlib import Path

import jwt
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from scripts import plate_formats
from scripts.auth import Auth
from scripts.db import Base, Database

ORIGIN = 'http://localhost:8000'
SECRET = 'test-secret-that-is-long-enough-for-hs256-0123456789'
UK = {'templates': ['AA99 AAA'], 'allow_any': False}


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        # TEST_DATABASE_URL: run against a real (empty, throwaway) MySQL database instead of SQLite
        self.database = Database(os.getenv('TEST_DATABASE_URL') or f'sqlite:///{Path(self.folder.name) / "test.db"}')
        Base.metadata.drop_all(self.database.engine)
        self.database.create_tables()
        self.mails = []
        self.auth = Auth(self.database, SECRET, {ORIGIN}, access_minutes=30,
                         send_mail=lambda to, subject, text, html: self.mails.append((to, subject, text)))
        app = FastAPI()
        self.auth.install(app)

        @app.get('/private', dependencies=[Depends(self.auth.current_user)])
        def private():
            return {'ok': True}

        self.client = self.new_client(app)
        self.app = app

    def tearDown(self):
        plate_formats.set_active(plate_formats.DEFAULT)
        Base.metadata.drop_all(self.database.engine)
        self.database.engine.dispose()
        self.folder.cleanup()

    def new_client(self, app=None):
        return TestClient(app or self.app, base_url='http://localhost:8000', headers={'origin': ORIGIN})

    def setup_admin(self, plates=UK):
        return self.client.post('/api/setup', json={'username': 'Admin', 'email': 'Admin@Example.com', 'password': 'correct horse',
                                                      'plates': plates})

    def test_onboarding_creates_admin_once_and_saves_formats(self):
        self.assertTrue(self.client.get('/api/auth/status').json()['setup_needed'])
        pk = {'templates': ['AAA-9999'], 'allow_any': False}
        reply = self.setup_admin(pk)
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.json()['user']['role'], 'admin')
        self.assertEqual(reply.json()['user']['username'], 'admin')
        self.assertEqual(plate_formats.active(), pk)
        status = self.client.get('/api/auth/status').json()
        self.assertFalse(status['setup_needed'])
        self.assertEqual(status['user']['username'], 'admin')
        self.assertEqual(self.setup_admin().status_code, 409)

        # A restart loads the saved formats
        plate_formats.set_active(plate_formats.DEFAULT)
        self.auth.load_plate_settings()
        self.assertEqual(plate_formats.active(), pk)

    def test_setup_validates(self):
        bad = self.client.post('/api/setup', json={'username': 'ab', 'email': 'a@b.co', 'password': 'correct horse', 'plates': UK})
        self.assertEqual(bad.status_code, 422)
        short = self.client.post('/api/setup', json={'username': 'admin', 'email': 'a@b.co', 'password': 'short', 'plates': UK})
        self.assertEqual(short.status_code, 422)
        plates = self.client.post('/api/setup', json={'username': 'admin', 'email': 'a@b.co', 'password': 'correct horse',
                                                      'plates': {'templates': ['XYZ'], 'allow_any': False}})
        self.assertEqual(plates.status_code, 422)

    def test_protected_routes_need_a_valid_token(self):
        self.assertEqual(self.client.get('/private').status_code, 401)
        self.setup_admin()
        self.assertEqual(self.client.get('/private').status_code, 200)
        forged = jwt.encode({'sub': '1', 'ver': 0, 'typ': 'access', 'exp': int(time.time()) + 60}, 'x' * 40)
        stranger = self.new_client()
        stranger.cookies.set('access_token', forged)
        self.assertEqual(stranger.get('/private').status_code, 401)
        expired = jwt.encode({'sub': '1', 'ver': 0, 'typ': 'access', 'exp': int(time.time()) - 5}, SECRET)
        stranger.cookies.set('access_token', expired)
        self.assertEqual(stranger.get('/private').status_code, 401)

    def test_login_logout_and_refresh_rotation(self):
        self.setup_admin()
        browser = self.new_client()
        self.assertEqual(browser.post('/api/auth/login', json={'username': 'admin', 'password': 'nope nope'}).status_code, 401)
        self.assertEqual(browser.post('/api/auth/login', json={'username': 'ADMIN', 'password': 'correct horse'}).status_code, 200)
        self.assertEqual(browser.get('/private').status_code, 200)

        old = browser.cookies.get('refresh_token')
        self.assertEqual(browser.post('/api/auth/refresh').status_code, 200)
        self.assertNotEqual(browser.cookies.get('refresh_token'), old)

        # The replaced token is used again, e.g. stolen: every session of the user ends
        thief = self.new_client()
        thief.cookies.set('refresh_token', old, path='/api/auth')
        self.assertEqual(thief.post('/api/auth/refresh').status_code, 401)
        self.assertEqual(browser.post('/api/auth/refresh').status_code, 401)

        self.assertEqual(browser.post('/api/auth/login', json={'username': 'admin', 'password': 'correct horse'}).status_code, 200)
        self.assertEqual(browser.post('/api/auth/logout').status_code, 200)
        self.assertEqual(browser.get('/private').status_code, 401)
        self.assertEqual(browser.post('/api/auth/refresh').status_code, 401)

    def test_sign_in_with_email_and_change_it(self):
        self.setup_admin()
        browser = self.new_client()
        self.assertEqual(browser.post('/api/auth/login', json={'login': 'ADMIN@example.com', 'password': 'correct horse'}).status_code, 200)
        self.assertEqual(browser.get('/api/auth/me').json()['user']['email'], 'admin@example.com')
        self.assertEqual(browser.post('/api/auth/login', json={'login': 'admin', 'password': 'correct horse'}).status_code, 200)
        bad = browser.post('/api/auth/email', json={'email': 'not-an-email', 'password': 'correct horse'})
        self.assertEqual(bad.status_code, 422)
        wrong = browser.post('/api/auth/email', json={'email': 'new@example.com', 'password': 'wrong one!'})
        self.assertEqual(wrong.status_code, 403)
        self.assertEqual(browser.post('/api/auth/email', json={'email': 'new@example.com', 'password': 'correct horse'}).status_code, 200)
        self.assertEqual(self.new_client().post('/api/auth/login', json={'login': 'new@example.com', 'password': 'correct horse'}).status_code, 200)
        bad_setup = self.client.post('/api/users', json={'username': 'op9', 'email': 'nope', 'password': 'operator pass'})
        self.assertEqual(bad_setup.status_code, 422)

    def wait_for_mail(self, count):
        for _ in range(100):
            if len(self.mails) >= count:
                return self.mails[count - 1]
            time.sleep(0.02)
        self.fail('no email sent')

    def test_password_reset_with_code(self):
        self.setup_admin()
        other = self.new_client()
        other.post('/api/auth/login', json={'login': 'admin', 'password': 'correct horse'})
        stranger = self.new_client()
        unknown = stranger.post('/api/auth/forgot', json={'email': 'nobody@example.com'})
        known = stranger.post('/api/auth/forgot', json={'email': 'ADMIN@example.com'})
        self.assertEqual((unknown.status_code, known.status_code), (200, 200))
        self.assertEqual(unknown.json()['detail'], known.json()['detail'])  # no hint which emails exist
        to, subject, text = self.wait_for_mail(1)
        self.assertEqual(to, 'admin@example.com')
        code = re.search(r'code is: (\d{6})', text).group(1)
        self.assertIn(code, subject)

        wrong = '000000' if code != '000000' else '111111'
        reply = stranger.post('/api/auth/reset/verify', json={'email': 'admin@example.com', 'code': wrong})
        self.assertEqual(reply.status_code, 400)
        self.assertIn('4 tries left', reply.json()['detail'])
        verified = stranger.post('/api/auth/reset/verify', json={'email': 'admin@example.com', 'code': code})
        self.assertEqual(verified.status_code, 200)
        reset_token = verified.json()['reset_token']
        self.assertEqual(stranger.post('/api/auth/reset', json={'reset_token': reset_token, 'password': 'short'}).status_code, 422)
        done = stranger.post('/api/auth/reset', json={'reset_token': reset_token, 'password': 'brand new pass'})
        self.assertEqual(done.status_code, 200)
        self.assertEqual(stranger.get('/private').status_code, 200)  # signed in by the reset
        self.assertEqual(other.get('/private').status_code, 401)  # other sessions end
        self.assertEqual(stranger.post('/api/auth/reset', json={'reset_token': reset_token, 'password': 'another new one'}).status_code, 400)
        self.assertEqual(self.new_client().post('/api/auth/login', json={'login': 'admin', 'password': 'correct horse'}).status_code, 401)
        self.assertEqual(self.new_client().post('/api/auth/login', json={'login': 'admin', 'password': 'brand new pass'}).status_code, 200)

    def test_password_reset_link_and_limits(self):
        self.setup_admin()
        browser = self.new_client()
        browser.post('/api/auth/forgot', json={'email': 'admin@example.com'})
        token = re.search(r'reset=(\S+)', self.wait_for_mail(1)[2]).group(1)
        self.assertEqual(browser.post('/api/auth/reset/verify', json={'token': 'made-up'}).status_code, 400)
        self.assertEqual(browser.post('/api/auth/reset/verify', json={'token': token}).status_code, 200)

        # A new request replaces the old code; five wrong codes cancel it
        browser.post('/api/auth/forgot', json={'email': 'admin@example.com'})
        code = re.search(r'code is: (\d{6})', self.wait_for_mail(2)[2]).group(1)
        self.assertEqual(browser.post('/api/auth/reset/verify', json={'token': token}).status_code, 400)
        wrong = '000000' if code != '000000' else '111111'
        for _ in range(5):
            last = browser.post('/api/auth/reset/verify', json={'email': 'admin@example.com', 'code': wrong})
        self.assertIn('Too many', last.json()['detail'])
        self.assertEqual(browser.post('/api/auth/reset/verify', json={'email': 'admin@example.com', 'code': code}).status_code, 400)

        # Three requests per email in 15 minutes
        self.assertEqual(browser.post('/api/auth/forgot', json={'email': 'admin@example.com'}).status_code, 200)
        self.assertEqual(browser.post('/api/auth/forgot', json={'email': 'admin@example.com'}).status_code, 429)
        self.assertEqual(browser.post('/api/auth/forgot', json={'email': 'bad'}).status_code, 422)

    def test_failed_sign_ins_are_throttled(self):
        self.setup_admin()
        browser = self.new_client()
        for _ in range(5):
            browser.post('/api/auth/login', json={'username': 'admin', 'password': 'wrong one'})
        reply = browser.post('/api/auth/login', json={'username': 'admin', 'password': 'correct horse'})
        self.assertEqual(reply.status_code, 429)

    def test_other_sites_cannot_make_changes(self):
        self.setup_admin()
        reply = self.client.post('/api/auth/logout', headers={'origin': 'http://evil.example'})
        self.assertEqual(reply.status_code, 403)

    def test_password_change_signs_out_other_browsers(self):
        self.setup_admin()
        other = self.new_client()
        other.post('/api/auth/login', json={'username': 'admin', 'password': 'correct horse'})
        wrong = self.client.post('/api/auth/password', json={'current': 'not it at all', 'new': 'battery staple'})
        self.assertEqual(wrong.status_code, 403)
        self.assertEqual(self.client.post('/api/auth/password', json={'current': 'correct horse', 'new': 'battery staple'}).status_code, 200)
        self.assertEqual(self.client.get('/private').status_code, 200)
        self.assertEqual(other.get('/private').status_code, 401)

    def test_user_management_is_for_admins(self):
        self.setup_admin()
        made = self.client.post('/api/users', json={'username': 'op1', 'email': 'op1@example.com', 'password': 'operator pass', 'role': 'operator'})
        self.assertEqual(made.status_code, 201)
        self.assertEqual(self.client.post('/api/users', json={'username': 'op2', 'email': 'OP1@example.com', 'password': 'operator pass'}).status_code, 409)

        operator = self.new_client()
        operator.post('/api/auth/login', json={'username': 'op1', 'password': 'operator pass'})
        self.assertEqual(operator.get('/api/users').status_code, 403)
        self.assertEqual(operator.put('/api/settings', json={'plates': UK}).status_code, 403)
        self.assertEqual(operator.get('/api/settings').status_code, 200)

        admin_id = self.client.get('/api/auth/me').json()['user']['id']
        self.assertEqual(self.client.patch(f'/api/users/{admin_id}', json={'role': 'operator'}).status_code, 409)
        self.assertEqual(self.client.delete(f'/api/users/{admin_id}').status_code, 409)

        # A role change ends the user's current sessions
        op_id = made.json()['id']
        self.assertEqual(self.client.patch(f'/api/users/{op_id}', json={'role': 'admin'}).status_code, 200)
        self.assertEqual(operator.get('/api/users').status_code, 401)
        self.assertEqual(self.client.delete(f'/api/users/{op_id}').status_code, 200)
        self.assertEqual(len(self.client.get('/api/users').json()), 1)

    def test_settings_change_plate_formats(self):
        self.setup_admin()
        reply = self.client.put('/api/settings', json={'plates': {'templates': ['AA 99 AA 9999'], 'allow_any': True}})
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(plate_formats.match('MH12AB1234'), 'MH12AB1234')
        self.assertEqual(self.client.put('/api/settings', json={'plates': {'templates': [], 'allow_any': False}}).status_code, 422)


class PlateFormatTests(unittest.TestCase):
    def test_uk_fixes_by_position(self):
        self.assertEqual(plate_formats.match('AB12CDE', UK), 'AB12CDE')
        self.assertEqual(plate_formats.match('A812C0E', UK), 'AB12COE')
        self.assertEqual(plate_formats.match('AB1ZCDE', UK), 'AB12CDE')
        self.assertIsNone(plate_formats.match('AB12CD', UK))
        self.assertIsNone(plate_formats.match('AB12345', UK, strict=True))

    def test_several_formats_prefer_the_fewest_fixes(self):
        pk = {'templates': ['AAA-9999', 'AAA-999', 'AA-9999'], 'allow_any': False}
        self.assertEqual(plate_formats.match('LEA-1234', pk), 'LEA1234')
        self.assertEqual(plate_formats.match('LE1234', pk), 'LE1234')
        self.assertEqual(plate_formats.match('LEA123', pk), 'LEA123')
        self.assertEqual(plate_formats.display('LEA1234', pk), 'LEA-1234')
        self.assertEqual(plate_formats.display('AB12CDE', UK), 'AB12 CDE')

    def test_any_plate(self):
        anything = {'templates': [], 'allow_any': True}
        self.assertEqual(plate_formats.match('7abc123', anything), '7ABC123')
        self.assertIsNone(plate_formats.match('X', anything))

    def test_templates_are_checked(self):
        for bad in ['', 'AB', 'A', 'AA  99', 'AAAAAAAAAAAAA', 'AA_99']:
            self.assertIsNotNone(plate_formats.check_template(bad), bad)
        self.assertIsNone(plate_formats.check_template('AA99 AAA'))


if __name__ == '__main__':
    unittest.main()
