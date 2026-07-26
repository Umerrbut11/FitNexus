from rest_framework.routers import DefaultRouter

from apps.memberships.views import MembershipPlanViewSet, MembershipViewSet

router = DefaultRouter()
router.register("plans", MembershipPlanViewSet, basename="membershipplan")
router.register("members", MembershipViewSet, basename="membership")
urlpatterns = router.urls
