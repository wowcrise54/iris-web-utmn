from unittest import TestCase

from app import app
from app.blueprints.rest.endpoints import revalidate_list, response_api_error, response_api_success


class TestRevalidateList(TestCase):
    def test_only_the_same_authorised_response_is_bodyless(self):
        data = {'total': 1, 'data': [{'alert_id': 3}]}
        with app.test_request_context('/api/v2/alerts'):
            first = revalidate_list(response_api_success(data))
            self.assertEqual(200, first.status_code)
            self.assertEqual('private, no-store', first.headers['Cache-Control'])
            tag = first.headers['ETag']
        with app.test_request_context('/api/v2/alerts', headers={'If-None-Match': tag}):
            same = revalidate_list(response_api_success(data))
            self.assertEqual(304, same.status_code)
            self.assertEqual(b'', same.data)
            self.assertEqual(tag, same.headers['ETag'])
            different = revalidate_list(response_api_success({'total': 0, 'data': []}))
            self.assertEqual(200, different.status_code)
            self.assertNotEqual(tag, different.headers['ETag'])
            denied = revalidate_list(response_api_error('Forbidden', status=403))
            self.assertEqual(403, denied.status_code)
            self.assertNotIn('ETag', denied.headers)
