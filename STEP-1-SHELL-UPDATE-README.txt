FitNexus — Step 1 Application Shell Update

Purpose
-------
Finish the reusable application shell before implementing Login/JWT.

Included
--------
templates/base.html
  - Adds layout blocks so the app shell can use full-width content.
  - Keeps the existing generic Bootstrap layout for non-app pages.

templates/core/_sidebar.html
  - Reusable sidebar navigation.

templates/core/_topbar.html
  - Reusable application top bar.
  - Shows tenant/user context when available.

templates/core/_footer.html
  - App-shell footer.

templates/core/_messages.html
  - Existing Django messages partial retained.

templates/core/app_shell.html
  - Uses sidebar + topbar + content shell.
static/css/base.css
  - Desktop sidebar layout and responsive mobile drawer.
static/js/base.js
  - Sidebar open/close behavior and mobile backdrop.

API safety
----------
No API endpoint, serializer, model, authentication setting, or API URL was changed.
The existing /api/v1/... layer remains untouched.

Route
-----
/app/ remains the server-rendered application shell.
/ remains the existing API verification JSON endpoint.

Installation
------------
Copy the files/folders in this ZIP into the FitNexus project root and overwrite
same-named files when prompted.

Then run:
    python manage.py check
    python manage.py runserver

Open:
    http://127.0.0.1:8000/app/

Expected
--------
Desktop: persistent sidebar + topbar.
Mobile/tablet: sidebar becomes a slide-out drawer using the menu button.

Important
---------
Logout is intentionally NOT made functional in this step. Real JWT logout
will be connected during Step 2 so the frontend does not pretend to invalidate
tokens before token storage/authentication is implemented.

Navigation links currently point to shell anchors (#members, #trainers, etc.).
They are placeholders for the actual server-rendered module routes that will be
implemented in Steps 4 onward. This avoids inventing routes that do not exist yet.
