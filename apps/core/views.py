"""Server-rendered pages of the FitNexus web app.

Every page only renders a template; all data is loaded by the page's script
from the API. `ensure_csrf_cookie` makes sure the browser has the csrftoken
cookie that the cookie-based login needs for every POST/PATCH/DELETE.
"""

from django.shortcuts import render
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.generic import TemplateView


def app_page(template_name: str, page_title: str, nav: str = ""):
    """Build a view for one app page (keeps every page wired the same way)."""

    @ensure_csrf_cookie
    def view(request):
        return render(request, template_name, {"page_title": page_title, "nav_page": nav})

    view.__name__ = f"{nav or 'app'}_page"
    return view


app_shell = app_page("core/app_shell.html", "Dashboard", "dashboard")


@method_decorator(ensure_csrf_cookie, name="dispatch")
class CsrfTemplateView(TemplateView):
    pass


# Pages added 2026-11-28 (each has templates/<app>/<name>.html + static/js/<name>.js).
trainers_page = app_page("trainers/trainers.html", "Trainers", "trainers")
classes_page = app_page("classes/classes.html", "Classes", "classes")
bookings_page = app_page("bookings/bookings.html", "Bookings", "bookings")
attendance_page = app_page("attendance/attendance.html", "Attendance", "attendance")
memberships_page = app_page("memberships/plans.html", "Memberships", "memberships")
reports_page = app_page("reports/reports.html", "Reports", "reports")
notifications_page = app_page("notifications/notifications.html", "Notifications", "notifications")
team_page = app_page("tenants/team.html", "Team", "team")
settings_page = app_page("tenants/settings.html", "Settings", "settings")
workouts_page = app_page("workouts/workouts.html", "Workouts", "workouts")
