from rest_framework.routers import SimpleRouter

from .views import Clinics, Doctors, Schedules, Visits

router = SimpleRouter()
router.register("clinics", Clinics)
router.register("doctors", Doctors)
router.register("schedules", Schedules)
router.register("appointments", Visits)
urlpatterns = router.urls
