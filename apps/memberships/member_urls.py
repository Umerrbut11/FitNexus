from rest_framework.routers import DefaultRouter

from apps.memberships.member_views import MemberViewSet

router = DefaultRouter()
# The parent project URL already mounts this router at /members/.
# Registering another "members" prefix here would incorrectly produce
# /api/v1/members/members/. The empty prefix makes the intended endpoints:
#   /api/v1/members/
#   /api/v1/members/<id>/
router.register("", MemberViewSet, basename="managed-member")

urlpatterns = router.urls
