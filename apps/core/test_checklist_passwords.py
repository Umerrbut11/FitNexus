"""Checklist 2027-01-02: passwords are hashed with Argon2id; old PBKDF2 hashes upgrade at login."""

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import identify_hasher, make_password
from django.test import TestCase


class Argon2idTests(TestCase):
    def test_new_passwords_use_argon2id(self):
        user = get_user_model().objects.create_user(username="a2", email="a2@example.com", password="Corr3ct-horse-battery")
        self.assertTrue(user.password.startswith("argon2$argon2id$"))
        self.assertEqual(identify_hasher(user.password).algorithm, "argon2")

    def test_an_old_pbkdf2_hash_still_logs_in_and_is_upgraded(self):
        user = get_user_model().objects.create_user(username="old", email="old@example.com", password="x")
        user.password = make_password("Corr3ct-horse-battery", hasher="pbkdf2_sha256")
        user.save(update_fields=["password"])
        self.assertTrue(user.check_password("Corr3ct-horse-battery"))
        user.refresh_from_db()
        self.assertTrue(user.password.startswith("argon2$argon2id$"))

    def test_a_wrong_password_is_refused_and_nothing_changes(self):
        user = get_user_model().objects.create_user(username="w", email="w@example.com", password="Corr3ct-horse-battery")
        before = user.password
        self.assertFalse(user.check_password("wrong-password-here"))
        user.refresh_from_db()
        self.assertEqual(user.password, before)
