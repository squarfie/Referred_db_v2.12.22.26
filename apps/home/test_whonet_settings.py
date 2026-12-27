import io
import zipfile
from unittest.mock import patch

from django.contrib.auth.models import Group, User
from django.test import RequestFactory, TestCase, override_settings

from .models import WhonetSyncHistory
from .whonet_settings import whonet_settings


class WhonetSettingsTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.user = User.objects.create_user(username='whonet-admin', is_staff=True)
        self.digest = 'a' * 64

    def request(self, method='get', data=None):
        request = getattr(self.factory, method)('/settings/whonet/', data or {})
        request.user = self.user
        return request

    @override_settings(WHONET_WEB_SYNC_ENABLED=False)
    @patch('apps.home.whonet_settings.synchronize')
    def test_disabled_import(self, sync):
        response = whonet_settings(self.request('post', {'confirm': 'yes', 'digest': self.digest}))
        self.assertEqual(response.status_code, 403)
        sync.assert_not_called()

    @override_settings(WHONET_WEB_SYNC_ENABLED=True)
    @patch('apps.home.whonet_settings.synchronize')
    def test_checker_cannot_import(self, sync):
        self.user.is_staff = False
        self.user.save(update_fields=['is_staff'])
        self.user.groups.add(Group.objects.get_or_create(name='Checker')[0])
        response = whonet_settings(self.request('post', {'confirm': 'yes', 'digest': self.digest}))
        self.assertEqual(response.status_code, 403)
        sync.assert_not_called()

    @override_settings(WHONET_WEB_SYNC_ENABLED=True)
    @patch('apps.home.whonet_settings.render')
    @patch('apps.home.whonet_settings.synchronize')
    def test_confirmation_required(self, sync, render):
        whonet_settings(self.request('post', {'digest': self.digest}))
        sync.assert_not_called()
        self.assertIn('confirmation', render.call_args.args[2]['error'])
        self.assertFalse(WhonetSyncHistory.objects.exists())

    @patch('apps.home.whonet_settings.synchronize')
    def test_review_download_is_read_only(self, sync):
        def preview(**kwargs):
            self.assertFalse(kwargs['apply'])
            kwargs['review']['new_antibiotics'].append({'test': 'ABC_NM'})
            return self.digest, {}
        sync.side_effect = preview
        response = whonet_settings(self.request(data={'download': 'review'}))
        self.assertEqual(response.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            self.assertEqual(len(archive.namelist()), 8)
            self.assertIn('ABC_NM', archive.read('whonet_new_antibiotics.csv').decode('utf-8-sig'))
        self.assertFalse(WhonetSyncHistory.objects.exists())

    @override_settings(WHONET_WEB_SYNC_ENABLED=True)
    @patch('apps.home.whonet_settings.render')
    @patch('apps.home.whonet_settings.synchronize')
    def test_successful_import_records_history(self, sync, render):
        counts = {'New breakpoints': 3}
        sync.return_value = self.digest, counts
        whonet_settings(self.request('post', {'confirm': 'yes', 'digest': self.digest}))
        sync.assert_called_once_with(apply=True, expected_digest=self.digest, review=None)
        entry = WhonetSyncHistory.objects.get()
        self.assertEqual(entry.performed_by, self.user)
        self.assertEqual(entry.username, self.user.username)
        self.assertEqual(entry.digest, self.digest)
        self.assertEqual(entry.counts, counts)

    @override_settings(WHONET_WEB_SYNC_ENABLED=True)
    @patch('apps.home.whonet_settings.render')
    @patch('apps.home.whonet_settings.synchronize', side_effect=ValueError('Resource changed'))
    def test_failed_import_has_no_success_history(self, sync, render):
        whonet_settings(self.request('post', {'confirm': 'yes', 'digest': self.digest}))
        self.assertFalse(WhonetSyncHistory.objects.exists())
        self.assertEqual(render.call_args.args[2]['error'], 'Resource changed')

    @override_settings(WHONET_WEB_SYNC_ENABLED=True)
    @patch('apps.home.whonet_settings.render')
    @patch('apps.home.whonet_settings.synchronize')
    def test_checker_can_preview_without_importing(self, sync, render):
        self.user.is_staff = False
        self.user.save(update_fields=['is_staff'])
        self.user.groups.add(Group.objects.get_or_create(name='Checker')[0])
        sync.return_value = self.digest, {}
        whonet_settings(self.request())
        sync.assert_called_once_with(apply=False, expected_digest=None, review=None)
        self.assertFalse(render.call_args.args[2]['can_apply'])
        self.assertFalse(WhonetSyncHistory.objects.exists())
