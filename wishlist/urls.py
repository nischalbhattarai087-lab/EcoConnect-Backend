from rest_framework.routers import DefaultRouter

from .views import WishViewSet

router = DefaultRouter()
router.register('wishlist', WishViewSet, basename='wish')
urlpatterns = router.urls
