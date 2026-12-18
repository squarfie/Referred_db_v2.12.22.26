from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse

from .models import Batch_Table, Referred_Data
from .permissions import ROLE_ADMIN, ROLE_LAB_ENCODER, ROLE_LAB_STAFF


class BatchIsolatePermissionsTests(TestCase):
    def setUp(self):
        self.batch = Batch_Table.objects.create(bat_Batch_Code="TEST-BATCH", bat_Batch_Name="Test batch")
        self.isolate = Referred_Data.objects.create(
            Batch_id=self.batch, Batch_Code="TEST-BATCH", AccessionNo="TEST-1", bat_seq=1,
        )
        self.url = reverse("show_batches") + "?batch_code=TEST-BATCH"

    def login_as(self, role):
        user = User.objects.create_user(username=role)
        user.groups.add(Group.objects.get_or_create(name=role)[0])
        self.client.force_login(user)

    def test_laboratory_roles_have_read_only_batch_page(self):
        for role in (ROLE_LAB_ENCODER, ROLE_LAB_STAFF):
            with self.subTest(role=role):
                self.login_as(role)
                response = self.client.get(self.url)
                self.assertContains(response, "TEST-1")
                self.assertNotContains(response, "View Records")
                for name, args in (
                    ("batch_create_view", []), ("delete_batch", [self.batch.pk]),
                    ("raw_data", [self.isolate.pk]), ("delete_record_in_batch", [self.isolate.pk]),
                    ("batch_edit_view", [self.batch.pk]),
                ):
                    self.assertNotContains(response, f'href="{reverse(name, args=args)}"')
                self.assertNotContains(response, 'id="deleteModal"')
                self.assertEqual(self.client.post(reverse("raw_data", args=[self.isolate.pk])).status_code, 302)
                self.assertTrue(Referred_Data.objects.filter(pk=self.isolate.pk).exists())

    def test_admin_retains_batch_controls(self):
        self.login_as(ROLE_ADMIN)
        response = self.client.get(self.url)
        self.assertContains(response, "New Batch")
        self.assertContains(response, "View Records")
        self.assertContains(response, "Add Data")
        self.assertContains(response, "Delete Batch")
        self.assertContains(response, 'title="Edit Batch"')
