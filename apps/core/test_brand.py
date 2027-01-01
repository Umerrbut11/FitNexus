"""Brand (2027-01-02): logo everywhere, self-hosted assets, readable colours, the welcome page."""

import base64
import hashlib
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase, TestCase, override_settings

from apps.core.csp import policy

ROOT = Path(settings.BASE_DIR)
PLAIN_STATIC = override_settings(
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
)


def luminance(hex_colour: str) -> float:
    c = [int(hex_colour.lstrip("#")[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    c = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


class BrandAssetsTests(SimpleTestCase):
    def test_no_page_loads_a_file_from_another_site(self):
        for path in (ROOT / "templates").rglob("*.html"):
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(re.search(r'(?:src|href)="https?://', text), path)

    def test_vendored_files_are_the_pinned_versions(self):
        pins = {
            "static/vendor/bootstrap/bootstrap.min.css": "QWTKZyjpPEjISv5WaRU9OFeRpok6YctnYmDr5pNlyT2bRjXh0JMhjY6hW+ALEwIH",
            "static/vendor/chartjs/chart.umd.js": "dug+JxfBvklEQdJ4AYuBBAIScUz0bVN73xpy273gcAwHjb3qI0fXmuYNaNfdyYJG",
        }
        for rel, pin in pins.items():
            digest = base64.b64encode(hashlib.sha384((ROOT / rel).read_bytes()).digest()).decode()
            self.assertEqual(digest, pin, rel)

    def test_fonts_logo_and_licences_are_in_the_repo(self):
        for rel in ("static/img/favicon.svg", "static/img/apple-touch-icon.png", "static/vendor/fonts/OFL-Barlow.txt",
                    "static/vendor/bootstrap/LICENSE", "static/vendor/bootstrap-icons/LICENSE",
                    "static/vendor/chartjs/LICENSE.md", "templates/core/_logo.html"):
            self.assertTrue((ROOT / rel).is_file(), rel)
        css = (ROOT / "static/css/brand.css").read_text()
        for font in re.findall(r'url\("\.\./(vendor/fonts/[^"]+)"\)', css):
            self.assertTrue((ROOT / "static" / font).is_file(), font)

    def test_csp_allows_no_outside_site_except_swagger_on_the_docs_page(self):
        self.assertNotIn("http", policy("n").replace("https://payments", "").split("form-action")[0])
        self.assertIn("cdn.jsdelivr.net", policy("n", loose=True, docs=True))

    def test_brand_colours_are_readable(self):
        pairs = {
            ("#15171c", "#f3f4f1"): 4.5,  # text on the page
            ("#ffffff", "#15171c"): 4.5,  # button text on rubber
            ("#15171c", "#f2b705"): 4.5,  # text on the plate (buttons, dark-mode accent)
            ("#7a5c00", "#ffffff"): 4.5,  # plate-tone text / links on white
            ("#7a5c00", "#f3f4f1"): 4.5,  # on the page
            ("#5b6270", "#f3f4f1"): 4.5,  # secondary text
            ("#f2b705", "#15171c"): 4.5,  # "Nexus" and the active edge on the sidebar
            ("#9aa1ad", "#171a21"): 4.5,  # dark mode secondary text on cards
            ("#eceae4", "#171a21"): 4.5,  # dark mode text on cards
        }
        for (fg, bg), minimum in pairs.items():
            self.assertGreaterEqual(contrast(fg, bg), minimum, f"{fg} on {bg}")
        css = (ROOT / "static/css/brand.css").read_text()
        for token in ("--fn-rubber: #15171c", "--fn-chalk: #f3f4f1", "--fn-plate: #f2b705", "--fn-plate-text: #7a5c00"):
            self.assertIn(token, css)


@PLAIN_STATIC
class BrandPagesTests(TestCase):
    def test_every_public_page_shows_the_logo_and_the_favicon(self):
        for url in ("/", "/login/", "/signup/", "/password-reset/"):
            with self.subTest(url=url):
                page = self.client.get(url)
                self.assertEqual(page.status_code, 200)
                html = page.content.decode()
                self.assertIn('class="fn-logo', html)
                self.assertIn("img/favicon.svg", html)
                self.assertIn('<meta name="theme-color" content="#15171c">', html)

    def test_the_sidebar_of_the_app_pages_shows_the_logo(self):
        html = self.client.get("/app/settings/").content.decode()
        self.assertIn('class="fn-logo on-dark"', html)
        self.assertNotIn('class="brand-mark">F<', html)

    def test_welcome_page_replaces_the_json_and_health_stays(self):
        page = self.client.get("/")
        self.assertContains(page, "Run your gym from one screen.")
        self.assertContains(page, "Create your gym")
        self.assertEqual(self.client.get("/health/").status_code, 200)
        with override_settings(FEATURE_GYM_SIGNUP=False):
            self.assertNotContains(self.client.get("/"), "Create your gym")


class ProductionStaticBuildTests(SimpleTestCase):
    """collectstatic with the manifest storage production uses: a vendored file that points at a missing
    source map or font makes the deploy fail, so build it here."""

    def test_collectstatic_with_the_manifest_storage_succeeds(self):
        import tempfile

        from django.core.management import call_command

        with tempfile.TemporaryDirectory() as tmp:
            storages = {
                **settings.STORAGES,
                "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.ManifestStaticFilesStorage"},
            }
            with override_settings(STATIC_ROOT=tmp, STORAGES=storages):
                call_command("collectstatic", interactive=False, verbosity=0)
            self.assertTrue(list(Path(tmp, "vendor", "fonts").glob("barlow-latin-400-normal.*.woff2")))
