from types import SimpleNamespace
from unittest.mock import patch, Mock
from django.contrib.auth.models import User
from django.test import RequestFactory, TestCase, SimpleTestCase
from .print_panel_settings import print_panel_settings
from .print_panels import PrintPanels


class PanelPreviewTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.user = User.objects.create_user(username='panel-admin', is_staff=True)

    @patch('apps.home.print_panel_settings.synchronize')
    def test_invalid_scope_does_not_preview(self, sync):
        request = self.factory.get('/settings/antibiotic-panels/', {'coverage_scope': 'invalid'})
        request.user = self.user
        response = print_panel_settings(request)
        self.assertEqual(response.status_code, 400)
        sync.assert_not_called()

    @patch('apps.home.print_panel_settings.synchronize')
    def test_valid_arsp_scope_is_read_only(self, sync):
        request = self.factory.get('/settings/antibiotic-panels/', {'coverage_scope': 'ARSP_Group|EBC'})
        request.user = self.user
        response = print_panel_settings(request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(sync.call_args.kwargs['apply'], False)

    @patch('apps.home.print_panel_settings.synchronize', side_effect=ValueError('Invalid reference'))
    def test_invalid_resources_return_warning(self, sync):
        request = self.factory.get('/settings/antibiotic-panels/', {'coverage_scope': 'ARSP_Group|EBC'})
        request.user = self.user
        self.assertEqual(print_panel_settings(request).status_code, 503)


class PrintPanelPreservationTests(SimpleTestCase):
    def test_no_panel_uses_existing_fallback(self):
        panels = object.__new__(PrintPanels)
        panels.codes = Mock(return_value=None)
        fallback = Mock(return_value=['AMP'])
        self.assertEqual(panels.align('eco', 'eco', ['AMP'], [], ['AMP'],
                                      ['AMP'], [], fallback), ['AMP'])
        fallback.assert_called_once_with(['AMP'], [], ['AMP'], [])

    def test_encoded_visible_columns_survive_panel_change(self):
        panels = object.__new__(PrintPanels)
        panels.codes = Mock(side_effect=[['CIP'], ['MEM']])
        result = panels.align('eco', 'eco', [], [], ['AMP', 'GEN'],
                              ['AMP', 'CIP'], ['GEN', 'MEM'], Mock(), capacity=2)
        self.assertEqual(result, ['AMP', 'GEN'])
