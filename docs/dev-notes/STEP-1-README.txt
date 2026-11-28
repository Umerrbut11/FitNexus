FITNEXUS — STEP 1: APPLICATION LAYOUT / SHELL

Copy the contents of this ZIP into the FitNexus project root, preserving
the directory structure.

Included:
- templates/base.html
- templates/core/_navbar.html
- templates/core/_sidebar.html
- templates/core/_footer.html
- templates/core/_messages.html
- static/css/base.css
- static/js/base.js

The shell provides:
- Responsive Bootstrap layout
- Desktop sidebar
- Mobile sidebar drawer
- Top bar
- Tenant display using request.tenant when available
- Authenticated user display using request.user when available
- Logout button placeholder
- Footer
- Navigation placeholders for the planned modules

JWT token handling and real logout are intentionally NOT implemented here.
They belong to Step 2: Login + JWT.

Navigation URLs are placeholders because the actual server-rendered pages
will be implemented in later roadmap stages.
