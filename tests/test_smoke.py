import os
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

os.environ["DISABLE_BACKGROUND_SYNC"] = "1"
os.environ["ADMIN_PASSWORD"] = "test-password-only"
import app as site


class SiteTests(unittest.TestCase):
    def setUp(self):
        self.client = site.app.test_client()
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name) / "config.json")
        self.config_patch = patch.object(site, "CONFIG_FILE", self.path)
        self.config_patch.start()
        self.addCleanup(self.config_patch.stop)
        self.addCleanup(self.tmp.cleanup)
        site.save_config({"gallery": [], "team": [], "service_images": {},
                          "services_prices": {"services": []}})
        site._prices_publish_pending = False
        site._reviews_publish_pending = False

    def login(self):
        with self.client.session_transaction() as session:
            session["admin_logged_in"] = True

    def test_public_routes(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/api/config").status_code, 200)
        self.assertEqual(self.client.get("/app.py").status_code, 404)
        self.assertEqual(self.client.get("/config.json").status_code, 404)

    def test_admin_requires_auth(self):
        r = self.client.get("/admin/api/config")
        self.assertEqual(r.status_code, 401)
        self.assertFalse(r.json["ok"])

    def test_save_failure_not_reported_as_success(self):
        self.login()
        with patch.object(site, "push_to_github", return_value=False):
            r = self.client.post("/admin/api/save", json={"gallery": []})
        self.assertEqual(r.status_code, 503)
        self.assertFalse(r.json["ok"])
        self.assertTrue(r.json["saved_locally"])

    def test_price_publication_retries_unchanged_data(self):
        services = [{"name": "Стрижка", "price": 1500}]
        with patch.object(site, "push_to_github", side_effect=[False, True]) as push:
            self.assertEqual(site._persist_yclients_services(services, "test"), (True, True))
            self.assertEqual(site._persist_yclients_services(services, "test"), (False, False))
            self.assertEqual(push.call_count, 2)

    def test_review_publication_pending_after_failed_retry(self):
        with patch("update_reviews.sync", side_effect=[
                {"ok": True, "changed": True}, {"ok": True, "changed": False}]), \
                patch.object(site, "push_to_github", return_value=False):
            self.assertTrue(site._sync_reviews()["publish_pending"])
            self.assertTrue(site._sync_reviews()["publish_pending"])

    def test_invalid_github_token_stops_before_put(self):
        conn = MagicMock()
        conn.getresponse.return_value.status = 401
        conn.getresponse.return_value.read.return_value = b'{}'
        with patch.dict(os.environ, {"GITHUB_TOKEN": "test-only"}), \
                patch.object(site.http.client, "HTTPSConnection", return_value=conn):
            self.assertFalse(site.push_to_github(self.path))
        self.assertEqual(conn.request.call_count, 1)
        self.assertEqual(conn.request.call_args.args[0], "GET")

    def test_config_cache_refresh_and_isolation(self):
        first=site.load_config()
        first['gallery'].append('not persisted')
        self.assertEqual(site.load_config()['gallery'],[])
        site.save_config({'gallery':['new'],'team':[]})
        self.assertEqual(site.load_config()['gallery'],['new'])

    def test_manual_sync_uses_isolated_fetcher(self):
        self.login()
        with patch('isolated_fetch.run_fetch',return_value=[{'name':'Стрижка','price':1500}]) as fetch, patch.object(site,'push_to_github',return_value=True):
            result=self.client.post('/admin/api/sync-yclients')
            self.assertTrue(result.json['ok'])
            self.assertEqual(result.json['count'],1)
            fetch.assert_called_once_with('yclients')

    def test_review_fetch_uses_isolated_fetcher(self):
        import update_reviews
        with patch('isolated_fetch.run_fetch',return_value=['html',[],'text']) as fetch:
            self.assertEqual(update_reviews.fetch_playwright(update_reviews.ORG_URLS[0]),['html',[],'text'])
            fetch.assert_called_once_with('reviews')

    def test_health(self):
        self.assertEqual(self.client.get('/health').json,{'status':'ok'})

    def test_config_password_not_saved(self):
        site.save_config({"admin_password": "not-public", "gallery": []})
        self.assertNotIn("admin_password", json.loads(Path(self.path).read_text()))


if __name__ == "__main__":
    unittest.main()
